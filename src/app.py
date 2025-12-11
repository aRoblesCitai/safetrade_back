import re
import os
import json
import boto3
import base64
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from utils import parse_body, resp, validate_body, validate_query_params
from db import fetch_all, fetch_one, execute, execute_returning
from schemas import (
    UserCreate, UserUpdate,
    FollowerParams, CursorPaginationParams,
    TradeCreate, TradeUpdate, TradeListQuery, TradeMessageChannelQuery, TraderListQuery, TakeProfit,
    MessageCreate,
    MarkReadRequest, UnreadCountsQuery,
    AppleNotificationPayload,
    GoogleNotificationPayload, GoogleDeveloperNotification
)

# ---------- Notificación asíncrona via Lambda ----------
def _queue_trade_notification(channel_id, payload):
    """
    Invoca WsNotifierFunction de forma asíncrona para procesar notificaciones WebSocket.
    Esta función consulta los connection IDs de la DB (estamos en VPC) y los pasa directamente,
    para que WsNotifierFunction pueda estar FUERA del VPC y llamar a API Gateway sin problemas.
    
    Args:
        channel_id: El ID del canal
        payload: El objeto a enviar (será procesado por WsNotifierFunction)
    """
    try:
        notifier_function_arn = os.environ.get("WS_NOTIFIER_FUNCTION_ARN")
        if not notifier_function_arn:
            # print("WS_NOTIFIER_FUNCTION_ARN no configurado")
            return
        
        # Obtener conexiones activas del canal (estamos en VPC, tenemos acceso a la DB)
        connection_ids = _get_active_websocket_connections(channel_id)
        if not connection_ids:
            # print(f"No hay conexiones activas para channel_id={channel_id}")
            return
        
        # print(f"Encontradas {len(connection_ids)} conexiones activas para channel_id={channel_id}")
        
        # Serializar payload (manejar Decimal y datetime)
        def _default_serializer(obj):
            if isinstance(obj, Decimal):
                return float(obj)
            if hasattr(obj, 'isoformat'):
                return obj.isoformat()
            raise TypeError(f"Object of type {type(obj)} is not JSON serializable")
        
        # Payload para WsNotifierFunction con connection_ids ya resueltos
        event_payload = {
            "connection_ids": connection_ids,
            "payload": payload
        }
        
        # Invocar Lambda asíncronamente con timeout muy corto
        import botocore.config
        lambda_client = boto3.client(
            'lambda',
            config=botocore.config.Config(
                connect_timeout=1,
                read_timeout=1,
                retries={'max_attempts': 0}
            )
        )
        
        # print(f"Invocando {notifier_function_arn} para {len(connection_ids)} conexiones")
        
        response = lambda_client.invoke(
            FunctionName=notifier_function_arn,
            InvocationType='Event',  # Asíncrono - no espera respuesta
            Payload=json.dumps(event_payload, default=_default_serializer).encode('utf-8')
        )
        
        # print(f"Notificación encolada, StatusCode={response.get('StatusCode')}")
    except Exception as e:
        # No fallar la creación del trade si la notificación falla
        print(f"Error encolando notificación (no crítico): {e}")
        import traceback
        traceback.print_exc()

def _get_active_websocket_connections(channel_id):
    """Obtiene conexiones WebSocket activas del canal desde la base de datos."""
    try:
        rows = fetch_all(
            """
            SELECT connection_id 
            FROM ws_connections 
            WHERE channel_id = %s 
            AND last_ping > NOW() - INTERVAL '2 hours'
            """,
            (channel_id,)
        )
        return [row['connection_id'] for row in rows]
    except Exception as e:
        print(f"Error consultando conexiones WebSocket: {e}")
        return []

def _get_user_id_from_token(event):
    """
    Extrae el user_id del JWT token de Cognito.
    
    Args:
        event: Lambda event con requestContext de API Gateway
    
    Returns:
        user_id (int) si se encuentra, None si no
    """
    try:
        # Cognito JWT claims están en requestContext.authorizer.jwt.claims
        authorizer = event.get('requestContext', {}).get('authorizer', {})
        claims = authorizer.get('jwt', {}).get('claims', {})
        
        cognito_sub = claims.get('sub')
        
        if not cognito_sub:
            print("No se encontró cognito_sub en el token")
            return None
        
        # Buscar user_id por cognito_sub
        row = fetch_one(
            'SELECT user_id FROM public."user" WHERE cognito_sub = %s',
            (cognito_sub,)
        )
        
        if not row:
            print(f"Usuario no encontrado para cognito_sub: {cognito_sub}")
            return None
        
        return row['user_id']
    except Exception as e:
        print(f"Error extrayendo user_id del token: {e}")
        import traceback
        traceback.print_exc()
        return None

def _verify_channel_ownership(channel_id, user_id):
    """
    Verifica que el usuario sea el dueño del canal.
    
    Args:
        channel_id: ID del canal
        user_id: ID del usuario (no trader_id)
    
    Returns:
        True si el usuario es dueño del canal, False en caso contrario
    """
    try:
        row = fetch_one(
            """
            SELECT c.channel_id
            FROM public.channel c
            JOIN public.trader t ON c.trader_id = t.trader_id
            WHERE c.channel_id = %s AND t.user_id = %s
            """,
            (channel_id, user_id)
        )
        return row is not None
    except Exception as e:
        print(f"Error verificando propiedad del canal: {e}")
        return False

def _get_enriched_trade(trade_id):
    """
    Obtiene un trade enriquecido con datos de status, asset, trade_type y sus trade_details.
    Cada trade_detail también incluye su status enriquecido.
    """
    # Obtener trade principal con JOINs
    trade_sql = """
        SELECT 
            t.trade_id, t.channel_id, t.action, t.confidence, t.stake, 
            t.description, t.entry_price, t.stop_loss, t.created_at, t.updated_at,
            s.status_id, s.status_name,
            a.asset_id, a.asset_name, a.asset_type_id,
            at.type_name as asset_type_name,
            tt.trade_type_id, tt.name as trade_type_name
        FROM public."trade" t
        LEFT JOIN public."status" s ON t.status_id = s.status_id
        LEFT JOIN public."asset" a ON t.asset_id = a.asset_id
        LEFT JOIN public."asset_type" at ON a.asset_type_id = at.asset_type_id
        LEFT JOIN public."trade_type" tt ON t.trade_type_id = tt.trade_type_id
        WHERE t.trade_id = %s;
    """
    trade = fetch_one(trade_sql, (trade_id,))
    
    if not trade:
        return None
    
    # Obtener trade_details enriquecidos con status
    details_sql = """
        SELECT 
            td.trade_details_id, td.trade_id, td.take_profit, 
            td.created_at, td.updated_at,
            s.status_id, s.status_name
        FROM public."trade_details" td
        LEFT JOIN public."status" s ON td.status_id = s.status_id
        WHERE td.trade_id = %s
        ORDER BY td.trade_details_id;
    """
    details_rows = fetch_all(details_sql, (trade_id,))
    
    # Convertir todo a dicts serializables
    result = dict(trade)
    result['details'] = [dict(d) for d in details_rows] if details_rows else []
    
    # print(f"[DEBUG] Trade {trade_id} enriched with {len(result['details'])} details")
    
    return result

# ---------- Tabla de rutas (método + regex) ----------
ROUTES = []

def route(method, pattern):
    """
    Decorator to register HTTP routes for the application.
    
    This decorator function registers HTTP routes by storing them in a global ROUTES list.
    Each route consists of an HTTP method, a compiled regex pattern, and a handler function.
    
    Args:
        method (str): The HTTP method for the route (GET, POST, PUT, DELETE, etc.).
                     Will be converted to uppercase internally.
        pattern (str): The URL pattern for the route. Will be compiled as a regex
                      with anchors (^pattern$) to match the entire URL path.
    
    Returns:
        function: A decorator function that registers the decorated function as a route handler.
    
    Example:
        @route('GET', '/users/(\\d+)')
        def get_user(user_id):
            return f"User {user_id}"
        
        @route('POST', '/users')
        def create_user():
            return "User created"
    """
    """Decorator para registrar rutas."""
    def _inner(func):
        ROUTES.append((method.upper(), re.compile(f"^{pattern}$"), func))
        return func
    return _inner

# ---------- Handlers de USERS ----------
@route("GET", r"/users")
def list_users(event, qs, params):
    """
    Retrieve a paginated list of users from the database.

    This function fetches user records from the public.user table, ordered by 
    user_id in descending order (newest first), with an optional limit parameter.

    Args:
        event: The event object (typically from AWS Lambda or similar framework)
        qs (dict): Query string parameters containing optional 'limit' parameter
        params: Additional parameters (not used in current implementation)

    Returns:
        dict: HTTP response with status code 200 and a JSON body containing:
            - items (list): List of user dictionaries with the following fields:
                - user_id: Unique identifier for the user
                - cognito_sub: Cognito subject identifier
                - nickname: User's display name
                - name: User's first name
                - last_name: User's last name
                - avatar_url: URL to user's profile picture
                - sex: User's gender
                - phone: User's phone number
                - email: User's email address
                - created_at: Timestamp when user was created
                - updated_at: Timestamp when user was last updated

    Query Parameters:
        limit (str, optional): Maximum number of users to return. Defaults to "50".
                              Must be convertible to integer.

    Example:
        # Get default 50 users
        response = list_users(event, {}, {})
        
        # Get 10 users
        response = list_users(event, {"limit": "10"}, {})
    """
    limit = int(qs.get("limit", "50"))
    rows = fetch_all(
        """
        SELECT user_id, name_es AS country_name, flag_url, cognito_sub, nickname, name, last_name, phone, email, avatar_url, sex, A.created_at, A.updated_at
        FROM public."user" A
        LEFT JOIN public."country" B
        ON B.country_id = A.country_id
        ORDER BY user_id DESC
        LIMIT %s;
        """,
        (limit,),
    )
    return resp(200, {"items": rows})

@route("POST", r"/users")
def create_user(event, qs, params):
    """
    Create a new user with Pydantic validation.
    
    Validates request body against UserCreate schema.
    Returns 400 with validation errors if invalid.
    Returns 201 with created user if successful.
    """
    # Validate request body
    validated_data, error = validate_body(event, UserCreate)
    if error:
        return resp(400, error)
    
    # Insert user
    row = execute_returning(
        """
        INSERT INTO public."user" (cognito_sub, nickname, name, last_name, phone, email, avatar_url, sex)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING user_id, cognito_sub, nickname, name, last_name, phone, email, avatar_url, sex, created_at, updated_at;
        """,
        (
            validated_data.cognito_sub,
            validated_data.nickname,
            validated_data.name,
            validated_data.last_name,
            validated_data.phone,
            validated_data.email,
            validated_data.avatar_url,
            validated_data.sex,
        ),
    )
    return resp(201, row)

@route("GET", r"/users/(?P<id>[^/]+)")
def get_user(event, qs, params):
    row = fetch_one(
        """
        SELECT user_id, name_es AS country_name, flag_url, cognito_sub, nickname, name, last_name, phone, email, avatar_url, sex, A.created_at, A.updated_at
        FROM public."user" A
        LEFT JOIN public."country" B
        ON B.country_id = A.country_id WHERE cognito_sub = %s;
        """,
        (str(params["id"]),),
    )
    if not row:
        return resp(404, {"message": "User no encontrado"})
    user_id = row.get("user_id")
    row_t = fetch_one(
        """SELECT trader_id FROM public."trader" WHERE user_id = %s;""",
        (int(user_id),),
    )
    row["is_trader"] = True if row_t else False
    row["trader_id"] = row_t["trader_id"] if row_t else None
    return resp(200, row)

@route("PUT", r"/users/(?P<id>[^/]+)")
def update_user(event, qs, params):
    """
    Update user with Pydantic validation.
    
    Validates request body against UserUpdate schema.
    Only updates fields that are provided (not None).
    Returns 400 with validation errors if invalid.
    Returns 400 if no fields to update.
    Returns 404 if user not found.
    Returns 200 with updated user if successful.
    """
    # Validate request body
    validated_data, error = validate_body(event, UserUpdate)
    if error:
        return resp(400, error)
    
    # Check if there are any fields to update
    if not validated_data.has_updates():
        return resp(400, {"message": "Nada que actualizar"})
    
    # Get fields to update
    fields = validated_data.get_update_fields()
    
    # Build dynamic SQL
    sets, params_list = [], []
    for k, v in fields.items():
        sets.append(f'"{k}" = %s')
        params_list.append(v)
    params_list.append(str(params["id"]))
    
    sql = f'''UPDATE public."user" SET {", ".join(sets)} WHERE cognito_sub = %s
              RETURNING user_id, cognito_sub, nickname, name, last_name, phone, email, avatar_url, sex, country_id, created_at, updated_at;'''
    
    row = execute_returning(sql, params_list)
    if not row:
        return resp(404, {"message": "User no encontrado"})
    
    return resp(200, row)

@route("DELETE", r"/users/(?P<id>[^/]+)")
def delete_user(event, qs, params):
    row = execute_returning(
        'DELETE FROM public."user" WHERE cognito_sub = %s RETURNING cognito_sub;',
        (str(params["id"]),),
    )
    if not row:
        return resp(404, {"message": "User no encontrado"})
    return resp(204, {"message": "User eliminado"})

# ---------- Handlers TRADE UPDATES ----------
@route("GET", r"/trade-updates")
def list_trade_updates(event, qs, params):
    limit = int(qs.get("limit", "50"))
    trade_id = qs.get("trade_id")
    if trade_id:
        rows = fetch_all(
            """
            SELECT trade_update_id, trade_id, message, created_at
            FROM public.trade_update
            WHERE trade_id = %s
            ORDER BY trade_update_id DESC
            LIMIT %s;
            """,
            (int(trade_id), limit),
        )
    else:
        rows = fetch_all(
            """
            SELECT trade_update_id, trade_id, message, created_at
            FROM public.trade_update
            ORDER BY trade_update_id DESC
            LIMIT %s;
            """,
            (limit,),
        )
    return resp(200, {"items": rows})

@route("POST", r"/trade-updates")
def create_trade_update(event, qs, params):
    data = parse_body(event)
    if not data.get("trade_id"):
        return resp(400, {"message": "trade_id es obligatorio"})
    row = execute_returning(
        """
        INSERT INTO public.trade_update (trade_id, message)
        VALUES (%s, %s)
        RETURNING trade_update_id, trade_id, message, created_at;
        """,
        (int(data["trade_id"]), data.get("message")),
    )
    return resp(201, row)

@route("GET", r"/trade-updates/(?P<id>\d+)")
def get_trade_update(event, qs, params):
    row = fetch_one(
        """
        SELECT trade_update_id, trade_id, message, created_at
        FROM public.trade_update WHERE trade_update_id = %s;
        """,
        (int(params["id"]),),
    )
    if not row:
        return resp(404, {"message": "Trade update no encontrado"})
    return resp(200, row)

@route("PUT", r"/trade-updates/(?P<id>\d+)")
def update_trade_update(event, qs, params):
    data = parse_body(event)
    fields = {k: data.get(k) for k in ["message", "trade_id"] if k in data}
    if not fields:
        return resp(400, {"message": "Nada que actualizar"})
    sets, p = [], []
    for k, v in fields.items():
        sets.append(f'"{k}" = %s')
        p.append(int(v) if k == "trade_id" else v)
    p.append(int(params["id"]))
    sql = f'''UPDATE public.trade_update
              SET {", ".join(sets)}
              WHERE trade_update_id = %s
              RETURNING trade_update_id, trade_id, message, created_at;'''
    row = execute_returning(sql, p)
    if not row:
        return resp(404, {"message": "Trade update no encontrado"})
    return resp(200, row)

@route("DELETE", r"/trade-updates/(?P<id>\d+)")
def delete_trade_update(event, qs, params):
    row = execute_returning(
        "DELETE FROM public.trade_update WHERE trade_update_id = %s RETURNING trade_update_id;",
        (int(params["id"]),),
    )
    if not row:
        return resp(404, {"message": "Trade update no encontrado"})
    return resp(204, {})

# ---------- Handlers TRADE ----------
@route("GET", r"/trade")
def list_trades(event, qs, params):
    """
    Retrieve a paginated list of enriched trades with optional filtering and unified cursor-based pagination.

    Query Parameters:
        limit (int): Maximum number of trades to return. Default: 50, Max: 100
        after_timestamp (str): ISO 8601 timestamp for cursor pagination (returns trades before this)
        after_id (str): Use format "trade:123" with after_timestamp for tie-breaking
        trade_id (int): Filter by specific trade ID
        channel_id (int): Filter trades by channel ID
        trade_type_id (int): Filter trades by trade type ID  
        product_id (int): Filter trades by product ID
        asset_id (int): Filter trades by asset ID
        status_id (int): Filter trades by single status ID (mutually exclusive with status_ids)
        status_ids (str): Comma-separated list of status IDs (e.g. "1,2,3")
        action (str): Filter trades by action (BUY, SELL)
        include_trader_details (bool): Include trader details in each trade (default: false)

    Returns:
        200: {
            "items": [
                {
                    "type": "trade",
                    "id": "trade:123",
                    "timestamp": "ISO timestamp",
                    "trade_id": 123,
                    "status_id": int,
                    "status_name": str,
                    "trade_type_id": int,
                    "trade_type_name": str,
                    "asset_id": int,
                    "asset_name": str,
                    "asset_type_name": str,
                    "action": "BUY" | "SELL",
                    "entry_price": str,
                    "stop_loss": str,
                    "trader": {  // Only if include_trader_details=true
                        "trader_id": int,
                        "fullname": str,
                        "nickname": str,
                        "avatar_url": str,
                        "trader_type": str
                    },
                    "details": [
                        {
                            "trade_details_id": int,
                            "take_profit": str,
                            "status_id": int,
                            "status_name": str,
                            "created_at": "ISO timestamp",
                            "updated_at": "ISO timestamp"
                        }
                    ],
                    ... other trade fields ...
                }
            ],
            "has_more": bool,
            "next_cursor": {
                "after_timestamp": "ISO timestamp",
                "after_id": "trade:123"
            } | null
        }

    Pagination:
        - First request: GET /trade?limit=50
        - Next page: GET /trade?limit=50&after_timestamp=2025-11-27T19:00:00Z&after_id=trade:123
        - Continue until has_more is false
    """
    # Validate query parameters
    validated_params, error = validate_query_params(qs, TradeListQuery)
    if error:
        return resp(400, error)

    # Cursor params
    limit = min(validated_params.limit or 50, 100)
    after_timestamp = qs.get("after_timestamp")
    after_id = qs.get("after_id")  # Format: "trade:123"
    include_trader_details = validated_params.include_trader_details
    
    after_numeric_id = None
    if after_id:
        parts = after_id.split(":", 1)
        if len(parts) == 2 and parts[0] == "trade":
            try:
                after_numeric_id = int(parts[1])
            except ValueError:
                after_numeric_id = None

    # Filters
    trade_filters = []
    trade_params = []
    
    # Single trade_id filter (takes precedence - returns 1 or 0 results)
    if qs.get("trade_id") is not None:
        trade_filters.append("t.trade_id = %s")
        trade_params.append(int(qs["trade_id"]))
    
    for key in ("channel_id", "trade_type_id", "product_id", "asset_id"):
        value = getattr(validated_params, key, None)
        if value is not None:
            trade_filters.append(f"t.{key} = %s")
            trade_params.append(value)
    if getattr(validated_params, "action", None):
        trade_filters.append("t.action = %s")
        trade_params.append(validated_params.action.upper())

    # Multiple status_ids filter (overrides single status_id if provided)
    status_ids_raw = qs.get("status_ids")
    if status_ids_raw:
        try:
            status_id_list = [int(x) for x in status_ids_raw.split(",") if x.strip()]
        except ValueError:
            return resp(400, {"message": "status_ids debe ser una lista de enteros separados por comas"})
        if status_id_list:
            placeholders = ",".join(["%s"] * len(status_id_list))
            trade_filters.append(f"t.status_id IN ({placeholders})")
            trade_params.extend(status_id_list)
    else:
        # Fallback single status_id
        value = getattr(validated_params, "status_id", None)
        if value is not None:
            trade_filters.append("t.status_id = %s")
            trade_params.append(value)

    # Aplica el filtro de paginación al final para evitar mezclarlo con otros filtros
    pagination_filter = None
    pagination_params = []
    if after_timestamp:
        if after_numeric_id:
            pagination_filter = "(t.created_at < %s OR (t.created_at = %s AND t.trade_id < %s))"
            pagination_params = [after_timestamp, after_timestamp, after_numeric_id]
        else:
            pagination_filter = "t.created_at < %s"
            pagination_params = [after_timestamp]

    if pagination_filter:
        trade_filters.append(pagination_filter)
        trade_params.extend(pagination_params)

    trade_where = (" WHERE " + " AND ".join(trade_filters)) if trade_filters else ""

    # Include trader details in query if requested
    trader_select = ""
    trader_join = ""
    if include_trader_details:
        trader_select = """,
            tr.trader_id,
            u.name || ' ' || u.last_name AS trader_fullname,
            u.nickname AS trader_nickname,
            u.avatar_url AS trader_avatar_url,
            tt_trader.name AS trader_type_name"""
        trader_join = """
        LEFT JOIN public.channel ch ON t.channel_id = ch.channel_id
        LEFT JOIN public.trader tr ON ch.trader_id = tr.trader_id
        LEFT JOIN public."user" u ON tr.user_id = u.user_id
        LEFT JOIN public.trader_type tt_trader ON tr.trader_type_id = tt_trader.trader_type_id"""

    fetch_limit = limit + 1
    trades_sql = f"""
        SELECT 
            t.trade_id, t.channel_id, t.trade_type_id, t.product_id, t.status_id,
            t.action, t.confidence, t.stake, t.description,
            t.entry_price, t.stop_loss, t.created_at, t.updated_at, t.asset_id,
            s.status_name, TT.name as trade_type_name,
            a.asset_display_name as asset_name,
            at.type_name AS asset_type_name{trader_select}
        FROM public.trade t
        LEFT JOIN public.status s ON t.status_id = s.status_id
        LEFT JOIN public.asset a ON t.asset_id = a.asset_id
        LEFT JOIN public.asset_type at ON a.asset_type_id = at.asset_type_id
        LEFT JOIN public.trade_type TT ON t.trade_type_id = TT.trade_type_id{trader_join}
        {trade_where}
        ORDER BY t.created_at DESC, t.trade_id DESC
        LIMIT %s;
    """
    trade_params.append(fetch_limit)
    trades = fetch_all(trades_sql, tuple(trade_params))

    # Load details for returned trades
    trade_ids = [t['trade_id'] for t in trades[:limit]]
    details_map = {}
    if trade_ids:
        details_sql = """
            SELECT 
                td.trade_id,
                td.trade_details_id,
                td.take_profit,
                td.created_at,
                td.updated_at,
                s.status_id,
                s.status_name
            FROM public.trade_details td
            LEFT JOIN public.status s ON td.status_id = s.status_id
            WHERE td.trade_id = ANY(%s)
            ORDER BY td.trade_id, td.trade_details_id;
        """
        details_rows = fetch_all(details_sql, (trade_ids,))
        for d in details_rows:
            tid = d['trade_id']
            details_map.setdefault(tid, []).append(dict(d))

    # Build items and pagination (no sort, no redundant slicing)
    items = []
    for t in trades[:limit]:
        it = dict(t)
        it['type'] = 'trade'
        it['timestamp'] = it['created_at']
        it['id'] = f"trade:{it['trade_id']}"
        it['details'] = details_map.get(it['trade_id'], [])
        
        # Add trader details if requested
        if include_trader_details:
            it['trader'] = {
                'trader_id': it.get('trader_id'),
                'fullname': it.get('trader_fullname'),
                'nickname': it.get('trader_nickname'),
                'avatar_url': it.get('trader_avatar_url'),
                'trader_type': it.get('trader_type_name')
            }
            # Remove trader fields from root level
            for key in ['trader_id', 'trader_fullname', 'trader_nickname', 'trader_avatar_url']:
                it.pop(key, None)
        
        items.append(it)

    has_more = len(trades) > limit
    next_cursor = None
    if has_more and items:
        last = items[-1]
        # Forzar el tipo de timestamp a string ISO
        ts = last['timestamp']
        if hasattr(ts, 'isoformat'):
            ts_str = ts.isoformat()
        elif isinstance(ts, str):
            ts_str = ts
        else:
            ts_str = str(ts)
        next_cursor = {
            'after_timestamp': ts_str,
            'after_id': last['id']
        }

    return resp(200, {
        'items': items,
        'has_more': has_more,
        'next_cursor': next_cursor
    })

@route("POST", r"/trade")
def create_trade(event, qs, params):
    """
    Create a new trade with optional take profit targets.
    Only the channel owner (trader) can create trades in their channel.
    User is authenticated via Cognito JWT token.
    
    Returns:
        201: Trade created successfully
        400: Validation error
        401: User not authenticated
        403: User does not own the channel
        409: Foreign key constraint violation
        500: Database error
    """
    from db import _get_conn
    import psycopg2.extras
    
    # Extract user_id from Cognito token
    user_id = _get_user_id_from_token(event)
    if not user_id:
        return resp(401, {"message": "Usuario no autenticado o no encontrado"})
    
    # Validate request body with Pydantic
    validated_data, error = validate_body(event, TradeCreate)
    if error:
        return resp(400, error)
    
    # Verify channel ownership
    if not _verify_channel_ownership(validated_data.channel_id, user_id):
        return resp(403, {"message": "No tienes permiso para publicar en este canal"})
    
    # Debug: Log validated details
    # print(f"DEBUG - validated_data.details: {validated_data.details}")
    # print(f"DEBUG - type: {type(validated_data.details)}")
    # if validated_data.details:
    #     print(f"DEBUG - details length: {len(validated_data.details)}")
    #     for idx, d in enumerate(validated_data.details):
    #         print(f"DEBUG - detail {idx}: status_id={d.status_id}, take_profit={d.take_profit}")

    trade_sql = """
        INSERT INTO public.trade (
            channel_id, trade_type_id, product_id,
            action, confidence, stake, description,
            entry_price, stop_loss, asset_id, status_id
        ) VALUES (
            %s, %s, %s,
            %s, %s, %s, %s,
            %s, %s, %s, %s
        )
        RETURNING trade_id, channel_id, trade_type_id, product_id,
                  action, confidence, stake, description,
                  entry_price, stop_loss, created_at, updated_at, asset_id, status_id;
    """
    trade_params = (
        validated_data.channel_id,
        validated_data.trade_type_id,
        validated_data.product_id,
        validated_data.action,
        validated_data.confidence,
        validated_data.stake,
        validated_data.description,
        str(validated_data.entry_price),
        str(validated_data.stop_loss),
        validated_data.asset_id,
        validated_data.status_id,
    )
    details = validated_data.details or []

    conn = _get_conn()
    prev_autocommit = conn.autocommit
    conn.autocommit = False
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(trade_sql, trade_params)
            trade_row = cur.fetchone()
            trade_id = trade_row["trade_id"]

            created_details = []
            if details:
                det_sql = """
                    INSERT INTO public.trade_details (trade_id, status_id, take_profit)
                    VALUES (%s, %s, %s)
                    RETURNING trade_details_id, trade_id, status_id, take_profit, created_at, updated_at;
                """
                for d in details:
                    # d is already a validated TakeProfit model
                    cur.execute(det_sql, (trade_id, d.status_id, str(d.take_profit)))
                    created_details.append(dict(cur.fetchone()))
        conn.commit()
    except Exception as e:
        conn.rollback()
        msg = str(e)
        if "foreign key" in msg.lower():
            return resp(409, {"message": "Violación de llave foránea al crear trade o trade_details", "detail": msg})
        return resp(500, {"message": "Error al crear trade", "detail": msg})
    finally:
        conn.autocommit = prev_autocommit

    # Notificar a usuarios suscritos via Lambda asíncrona (usando VPC Endpoint)
    channel_id = trade_row.get("channel_id")
    if channel_id:
        # Obtener datos enriquecidos con JOINs para WebSocket (incluyendo details enriquecidos)
        enriched_trade = _get_enriched_trade(trade_id)
        
        _queue_trade_notification(channel_id, {
            "type": "new_trade",
            "trade": enriched_trade if enriched_trade else {"trade": trade_row, "details": created_details}
        })

    return resp(201, {"trade": trade_row, "details": created_details})

@route("PUT", r"/trade/(?P<id>\d+)")
def update_trade(event, qs, params):
    """
    Update an existing trade.
    
    Returns:
        200: Trade updated successfully
        400: Validation error or nothing to update
        404: Trade not found
    """
    # Validate request body with Pydantic
    validated_data, error = validate_body(event, TradeUpdate)
    if error:
        return resp(400, error)
    
    if not validated_data.has_updates():
        return resp(400, {"message": "Nada que actualizar"})
    
    fields = validated_data.get_update_fields()
    sets, p = [], []
    
    for k, v in fields.items():
        sets.append(f"{k} = %s")
        if k in ("entry_price", "stop_loss"):
            p.append(str(v))
        else:
            p.append(v)
    
    p.append(int(params["id"]))
    sql = f"""
        UPDATE public.trade
           SET {", ".join(sets)}
         WHERE trade_id = %s
        RETURNING trade_id, channel_id, trade_type_id, product_id,
                  action, confidence, stake, description,
                  entry_price, stop_loss, created_at, updated_at, asset_id, status_id;
    """
    row = execute_returning(sql, tuple(p))
    if not row:
        return resp(404, {"message": "Trade no encontrado"})
    
    # Notificar actualización via WebSocket con datos enriquecidos
    channel_id = row.get("channel_id")
    trade_id = row.get("trade_id")
    if channel_id and trade_id:
        enriched_trade = _get_enriched_trade(trade_id)
        
        _queue_trade_notification(channel_id, {
            "type": "trade_update",
            "trade": enriched_trade if enriched_trade else row
        })
    
    return resp(200, row)

@route("DELETE", r"/trade/(?P<id>\d+)")
def delete_trade(event, qs, params):
    row = execute_returning(
        "DELETE FROM public.trade WHERE trade_id = %s RETURNING trade_id;",
        (int(params["id"]),),
    )
    if not row:
        return resp(404, {"message": "Trade no encontrado"})
    return resp(204, {})

@route("PATCH", r"/trade/(?P<id>\d+)/close")
def close_trade(event, qs, params):
    """
    Close a trade manually by the trader.
    
    This endpoint allows a trader to close their trade without hitting take profits or stop loss.
    Only the channel owner (trader who created the trade) can close it.
    
    Path Parameters:
        id (int): The trade ID to close
    
    Body (optional):
        close_price (decimal): The price at which the trade was closed
        notes (str): Optional notes about why the trade was closed
    
    Returns:
        200: Trade closed successfully with enriched data
        404: Trade not found
        401: User not authenticated
        403: User does not own this trade
        400: Trade already closed or invalid status
    """
    print(f"🔍 PATCH /trade/{{id}}/close - Iniciando cierre de trade")
    
    try:
        trade_id = int(params["id"])
        print(f"   Trade ID: {trade_id}")
    except (KeyError, ValueError) as e:
        print(f"❌ Error parseando trade_id: {e}")
        return resp(400, {"message": "Invalid trade_id"})
    
    # Extract user_id from Cognito token
    print(f"   Extrayendo user_id del token...")
    user_id = _get_user_id_from_token(event)
    if not user_id:
        print(f"❌ No se encontró user_id en el token")
        return resp(401, {"message": "Usuario no autenticado o no encontrado"})
    
    print(f"   User ID: {user_id}")
    
    # Parse optional body data
    try:
        body = parse_body(event)
        close_price = body.get("close_price") if body else None
        notes = body.get("notes", "Manually closed by trader") if body else "Manually closed by trader"
        print(f"   Close price: {close_price}, Notes: {notes}")
    except Exception as e:
        print(f"⚠️ Error parseando body: {e}")
        close_price = None
        notes = "Manually closed by trader"
    
    print(f"   🔍 Verificando existencia del trade {trade_id}...")
    # Check if trade exists and verify ownership
    trade = fetch_one(
        """
        SELECT t.trade_id, t.channel_id, t.status_id, s.status_name, t.entry_price,
               tr.user_id as owner_user_id
        FROM trade t
        LEFT JOIN status s ON t.status_id = s.status_id
        LEFT JOIN channel c ON t.channel_id = c.channel_id
        LEFT JOIN trader tr ON c.trader_id = tr.trader_id
        WHERE t.trade_id = %s;
        """,
        (trade_id,)
    )
    
    print(f"   Trade encontrado: {trade is not None}")
    if trade:
        print(f"   Owner: {trade.get('owner_user_id')}, Status: {trade.get('status_id')} ({trade.get('status_name')})")
    
    if not trade:
        print(f"❌ Trade {trade_id} no encontrado en BD")
        return resp(404, {"message": "Trade no encontrado"})
    
    # Verify that the authenticated user owns this trade's channel
    print(f"   🔍 Verificando ownership: user_id={user_id}, owner_user_id={trade['owner_user_id']}")
    if trade['owner_user_id'] != user_id:
        print(f"❌ User {user_id} no es owner del trade {trade_id}")
        return resp(403, {"message": "No tienes permiso para cerrar este trade"})
    
    print(f"   ✅ Ownership verificado")
    

    
    # Get or create "Closed" status (status_id = 5)
    closed_status = 5
    
    print(f"   🔄 Cerrando trade {trade_id} - status actual: {trade['status_id']}, nuevo status: {closed_status}")
    
    # Update trade status to "Closed"
    updated_trade = execute_returning(
        """
        UPDATE trade
        SET status_id = %s
        WHERE trade_id = %s
        RETURNING trade_id, channel_id, trade_type_id, product_id,
                  action, confidence, stake, description,
                  entry_price, stop_loss, created_at, updated_at, asset_id, status_id;
        """,
        (closed_status, trade_id)
    )
    
    if not updated_trade:
        print(f"❌ Error: No se pudo actualizar el trade {trade_id}")
        return resp(500, {"message": "Failed to close trade"})
    
    print(f"✅ Trade {trade_id} actualizado a status {closed_status}")
    

    # Get enriched trade data
    enriched_trade = _get_enriched_trade(trade_id)
    
    # Notify via WebSocket
    channel_id = updated_trade.get("channel_id")
    if channel_id:
        _queue_trade_notification(channel_id, {
            "type": "trade_closed",
            "trade": enriched_trade if enriched_trade else updated_trade,
            "close_reason": "manual",
            "close_price": close_price,
            "notes": notes
        })
    
    response_data = enriched_trade if enriched_trade else updated_trade
    response_data['close_info'] = {
        "closed_manually": True,
        "close_price": close_price,
        "notes": notes,
        "closed_at": updated_trade.get('updated_at').isoformat() if updated_trade.get('updated_at') else None
    }
    
    return resp(200, response_data)

@route("GET", r"/trade-message-channel/(?P<id>\d+)")
def get_trade_message_by_channel(event, qs, params):
    """
    Get trades (with details/TPs) and messages for a specific channel with unified pagination.
    
    Query Parameters:
        limit (int): Maximum number of combined items to return (default: 50, max: 100)
        after_timestamp (str): ISO 8601 timestamp for cursor pagination (returns items before this)
        after_id (str): Format "trade:123" or "message:456" - used with after_timestamp for tie-breaking
        trade_type_id (int): Filter trades by trade type
        product_id (int): Filter trades by product
        asset_id (int): Filter trades by asset
        status_id (int): Filter trades by single status (exclusive with status_ids)
        status_ids (str): Comma-separated list of status IDs (e.g. "1,2,3")
        action (str): Filter trades by action (BUY, SELL)
        include_trader_details (bool): Include trader details in each trade (default: false)
    
    Returns:
        200: {
            "channel_id": int,
            "items": [
                {
                    "type": "trade",
                    "id": "trade:123",
                    "timestamp": "ISO timestamp",
                    "trade_id": 123,
                    "status_id": 1,
                    "status_name": "WIN",
                    "trade_type_id": 2,
                    "trade_type_name": "Swing Trade",
                    "asset_id": 3,
                    "asset_name": "BTC_USD",
                    "asset_type_name": "Cryptocurrency",
                    "action": "BUY",
                    "entry_price": "45000.00",
                    "stop_loss": "43000.00",
                    "trader": {  // Only if include_trader_details=true
                        "trader_id": 5,
                        "fullname": "John Doe",
                        "nickname": "johndoe",
                        "avatar_url": "https://...",
                        "trader_type": "Pro Trader"
                    },
                    "details": [
                        {
                            "trade_details_id": 263,
                            "take_profit": "50000.00",
                            "status_id": 6,
                            "status_name": "REACHED",
                            "created_at": "ISO timestamp",
                            "updated_at": "ISO timestamp"
                        }
                    ],
                    ... other trade fields ...
                },
                {
                    "type": "message",
                    "id": "message:456",
                    "timestamp": "ISO timestamp",
                    "message_id": 456,
                    "content": "Great trade!",
                    ... other message fields ...
                }
            ],
            "has_more": bool,
            "next_cursor": {
                "after_timestamp": "ISO timestamp",
                "after_id": "trade:123" | "message:456"
            } | null
        }
        
    Pagination:
        - First request: GET /trade-message-channel/6?limit=50
        - Next page: GET /trade-message-channel/6?limit=50&after_timestamp=2025-11-27T19:00:00Z&after_id=message:456
        - Continue until has_more is false
    """
    # Validate query parameters
    validated_params, error = validate_query_params(qs, TradeMessageChannelQuery)
    if error:
        return resp(400, error)
    
    channel_id = int(params["id"])
    limit = validated_params.limit
    after_timestamp = validated_params.after_timestamp
    after_id = validated_params.after_id
    include_trader_details = validated_params.include_trader_details
    
    # Parse cursor for tie-breaking
    after_type = None
    after_numeric_id = None
    if after_id:
        parts = after_id.split(":", 1)
        if len(parts) == 2 and parts[0] in ("trade", "message"):
            after_type = parts[0]
            try:
                after_numeric_id = int(parts[1])
            except ValueError:
                pass
    
    # === OBTENER TRADES CON DETAILS ===
    trade_filters = ["t.channel_id = %s"]
    trade_params = [channel_id]
    
    # Filtros opcionales para trades (usar validated_params)
    if validated_params.trade_type_id is not None:
        trade_filters.append("t.trade_type_id = %s")
        trade_params.append(validated_params.trade_type_id)
    
    if validated_params.product_id is not None:
        trade_filters.append("t.product_id = %s")
        trade_params.append(validated_params.product_id)
    
    if validated_params.asset_id is not None:
        trade_filters.append("t.asset_id = %s")
        trade_params.append(validated_params.asset_id)
    
    if validated_params.action:
        trade_filters.append("t.action = %s")
        trade_params.append(validated_params.action)

    # Multi-status filter overrides single
    status_ids_raw = qs.get("status_ids")
    if status_ids_raw:
        try:
            status_id_list = [int(x) for x in status_ids_raw.split(",") if x.strip()]
        except ValueError:
            return resp(400, {"message": "status_ids debe ser una lista de enteros separados por comas"})
        if status_id_list:
            placeholders = ",".join(["%s"] * len(status_id_list))
            trade_filters.append(f"t.status_id IN ({placeholders})")
            trade_params.extend(status_id_list)
    else:
        if validated_params.status_id is not None:
            trade_filters.append("t.status_id = %s")
            trade_params.append(validated_params.status_id)
    
    # Cursor-based pagination
    if after_timestamp:
        if after_type == "trade" and after_numeric_id:
            # Timestamp match: use ID for tie-breaking
            trade_filters.append("(t.created_at < %s OR (t.created_at = %s AND t.trade_id < %s))")
            trade_params.extend([after_timestamp, after_timestamp, after_numeric_id])
        else:
            # Simple timestamp filter
            trade_filters.append("t.created_at < %s")
            trade_params.append(after_timestamp)
    
    trade_where = " WHERE " + " AND ".join(trade_filters)
    
    # Fetch extra to detect has_more
    fetch_limit = limit + 1
    
    # Include trader details in query if requested
    trader_select = ""
    trader_join = ""
    if include_trader_details:
        trader_select = """,
            tr.trader_id,
            u.name || ' ' || u.last_name AS trader_fullname,
            u.nickname AS trader_nickname,
            u.avatar_url AS trader_avatar_url,
            tt_trader.name AS trader_type_name"""
        trader_join = """
        LEFT JOIN public.channel ch ON t.channel_id = ch.channel_id
        LEFT JOIN public.trader tr ON ch.trader_id = tr.trader_id
        LEFT JOIN public."user" u ON tr.user_id = u.user_id
        LEFT JOIN public.trader_type tt_trader ON tr.trader_type_id = tt_trader.trader_type_id"""
    
    trades_sql = f"""
        SELECT 
            t.trade_id, t.channel_id, t.trade_type_id, t.product_id, t.status_id,
            t.action, t.confidence, t.stake, t.description,
            t.entry_price, t.stop_loss, t.created_at, t.updated_at, t.asset_id,
            s.status_name, TT.name as trade_type_name,
            a.asset_display_name as asset_name,
            at.type_name AS asset_type_name{trader_select}
        FROM public.trade t
        LEFT JOIN public.status s ON t.status_id = s.status_id
        LEFT JOIN public.asset a ON t.asset_id = a.asset_id
        LEFT JOIN public.asset_type at ON a.asset_type_id = at.asset_type_id
		LEFT JOIN public.trade_type TT ON t.trade_type_id = TT.trade_type_id{trader_join}
        {trade_where}
        ORDER BY t.created_at DESC, t.trade_id DESC
        LIMIT %s;
    """
    trade_params.append(fetch_limit)
    
    trades = fetch_all(trades_sql, tuple(trade_params))
    
    # Obtener trade_details para cada trade (con status enriquecido)
    trade_ids = [t['trade_id'] for t in trades[:limit]]  # Solo para los que vamos a retornar
    trade_details_map = {}
    
    if trade_ids:
        details_sql = """
            SELECT 
                td.trade_id,
                td.trade_details_id,
                td.take_profit,
                td.created_at,
                td.updated_at,
                s.status_id,
                s.status_name
            FROM public.trade_details td
            LEFT JOIN public.status s ON td.status_id = s.status_id
            WHERE td.trade_id = ANY(%s)
            ORDER BY td.trade_id, td.trade_details_id;
        """
        details_rows = fetch_all(details_sql, (trade_ids,))
        
        # Agrupar por trade_id
        for detail in details_rows:
            tid = detail['trade_id']
            if tid not in trade_details_map:
                trade_details_map[tid] = []
            trade_details_map[tid].append(dict(detail))
    
    # === OBTENER MENSAJES ===
    message_filters = ["channel_id = %s"]
    message_params = [channel_id]
    
    # Cursor-based pagination
    if after_timestamp:
        if after_type == "message" and after_numeric_id:
            message_filters.append("(created_at < %s OR (created_at = %s AND message_id < %s))")
            message_params.extend([after_timestamp, after_timestamp, after_numeric_id])
        else:
            message_filters.append("created_at < %s")
            message_params.append(after_timestamp)
    
    message_where = " WHERE " + " AND ".join(message_filters)
    
    messages_sql = f"""
        SELECT message_id, channel_id, trade_id, content, image_url, created_at
        FROM public.message
        {message_where}
        ORDER BY created_at DESC, message_id DESC
        LIMIT %s;
    """
    message_params.append(fetch_limit)
    
    messages = fetch_all(messages_sql, tuple(message_params))
    
    # === COMBINAR Y ORDENAR ===
    combined_items = []
    
    # Agregar trades con details
    for idx, trade in enumerate(trades):
        if idx >= limit:  # Skip extra item used for has_more detection
            break
        trade_item = dict(trade)
        trade_item['type'] = 'trade'
        trade_item['timestamp'] = trade_item['created_at']
        trade_item['id'] = f"trade:{trade_item['trade_id']}"
        trade_item['details'] = trade_details_map.get(trade_item['trade_id'], [])
        
        # Add trader details if requested
        if include_trader_details:
            trade_item['trader'] = {
                'trader_id': trade_item.get('trader_id'),
                'fullname': trade_item.get('trader_fullname'),
                'nickname': trade_item.get('trader_nickname'),
                'avatar_url': trade_item.get('trader_avatar_url'),
                'trader_type': trade_item.get('trader_type_name')
            }
            # Remove trader fields from root level
            for key in ['trader_id', 'trader_fullname', 'trader_nickname', 'trader_avatar_url']:
                trade_item.pop(key, None)
        
        combined_items.append(trade_item)
    
    # Agregar messages
    for idx, message in enumerate(messages):
        if idx >= limit:
            break
        message_item = dict(message)
        message_item['type'] = 'message'
        message_item['timestamp'] = message_item['created_at']
        message_item['id'] = f"message:{message_item['message_id']}"
        combined_items.append(message_item)
    
    # Ordenar por timestamp descendente, luego por ID descendente para consistencia
    combined_items.sort(key=lambda x: (x['timestamp'], x['id']), reverse=True)
    
    # Aplicar limit y detectar has_more
    has_more = len(combined_items) > limit
    final_items = combined_items[:limit]
    
    # Construir next_cursor
    next_cursor = None
    if has_more and final_items:
        last_item = final_items[-1]
        next_cursor = {
            "after_timestamp": last_item['timestamp'].isoformat() if hasattr(last_item['timestamp'], 'isoformat') else str(last_item['timestamp']),
            "after_id": last_item['id']
        }
    
    return resp(200, {
        "channel_id": channel_id,
        "items": final_items,
        "has_more": has_more,
        "next_cursor": next_cursor
    })

# ---------- Read Tracking: mark items as read ----------
@route("POST", r"/read")
def mark_items_read(event, qs, params):
    """
    Mark trades or messages as read for a user.

    Body JSON:
        user_id (int): Required
        item_type (str): 'trade' | 'message'
        item_id (int, optional): Single item to mark as read
        item_ids (array[int] | str, optional): Comma-separated string or array of IDs for batch
        channel_id (int, optional): Channel context; if absent, will be derived per item when possible

    Returns:
        200: { updated: int, skipped: [ids], invalid_ids: [ids] }
        400: Validation error
    """
    validated, error = validate_body(event, MarkReadRequest)
    if error:
        return resp(400, error)

    user_id = validated.user_id
    item_type = validated.item_type
    channel_id = validated.channel_id
    ids = validated.get_ids()

    # Derivar channel_id por item si no se proporcionó uno global
    channel_map = {}
    invalid_ids = []
    if channel_id is None:
        if item_type == "trade":
            rows = fetch_all(
                """
                SELECT trade_id AS item_id, channel_id
                FROM public.trade
                WHERE trade_id = ANY(%s)
                """,
                (ids,)
            )
            channel_map = {r["item_id"]: r["channel_id"] for r in rows}
        else:
            rows = fetch_all(
                """
                SELECT message_id AS item_id, channel_id
                FROM public.message
                WHERE message_id = ANY(%s)
                """,
                (ids,)
            )
            channel_map = {r["item_id"]: r["channel_id"] for r in rows}
        # Identificar IDs inexistentes
        found_ids = set(channel_map.keys())
        invalid_ids = [i for i in ids if i not in found_ids]

    updated = 0
    skipped = []
    for iid in ids:
        ch = channel_id if channel_id is not None else channel_map.get(iid)
        if channel_id is None and ch is None:
            # No se pudo derivar canal para este item
            skipped.append(iid)
            continue
        try:
            execute(
                """
                INSERT INTO user_read_item (user_id, item_id, item_type, channel_id)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (user_id, item_type, item_id)
                DO UPDATE SET read_at = NOW(), channel_id = EXCLUDED.channel_id
                """,
                (int(user_id), int(iid), item_type, int(ch) if ch is not None else None)
            )
            updated += 1
        except Exception as e:
            # No detener el batch por un error individual
            print(f"Error marcando como leído {item_type}:{iid} -> {e}")
            skipped.append(iid)

    return resp(200, {"updated": updated, "skipped": skipped, "invalid_ids": invalid_ids})


# ---------- Unread counts per channel ----------
@route("GET", r"/unread-counts/(?P<channelId>\d+)")
def get_unread_counts(event, qs, params):
    """
    Get unread counts and IDs for trades and messages for a user within a channel.

    Query:
        user_id (int): Required

    Returns:
        200: { channel_id, user_id, unread: { trades: { count, ids }, messages: { count, ids } } }
        400: Missing parameters
    """
    channel_id = int(params["channelId"])
    validated_qs, error = validate_query_params(qs, UnreadCountsQuery)
    if error:
        return resp(400, error)
    user_id_int = validated_qs.user_id

    # Mensajes no leídos: IDs de mensajes en el canal que NO están en user_read_item
    unread_msgs_rows = fetch_all(
        """
        SELECT m.message_id
        FROM public.message m
        WHERE m.channel_id = %s
          AND NOT EXISTS (
              SELECT 1 FROM user_read_item uri
              WHERE uri.user_id = %s
                AND uri.item_type = 'message'
                AND uri.item_id = m.message_id
          )
        ORDER BY m.message_id
        """,
        (channel_id, user_id_int)
    )
    unread_message_ids = [r["message_id"] for r in unread_msgs_rows] if unread_msgs_rows else []

    # Trades no leídos: IDs de trades en el canal que NO están en user_read_item
    unread_trades_rows = fetch_all(
        """
        SELECT t.trade_id
        FROM public.trade t
        WHERE t.channel_id = %s
          AND NOT EXISTS (
              SELECT 1 FROM user_read_item uri
              WHERE uri.user_id = %s
                AND uri.item_type = 'trade'
                AND uri.item_id = t.trade_id
          )
        ORDER BY t.trade_id
        """,
        (channel_id, user_id_int)
    )
    unread_trade_ids = [r["trade_id"] for r in unread_trades_rows] if unread_trades_rows else []

    return resp(200, {
        "channel_id": channel_id,
        "user_id": user_id_int,
        "unread": {
            "messages": {
                "count": len(unread_message_ids),
                "ids": unread_message_ids
            },
            "trades": {
                "count": len(unread_trade_ids),
                "ids": unread_trade_ids
            }
        }
    })

# ---------- Handlers ASSETS ----------
@route("GET", r"/assets")
def list_assets(event, qs, params):
    rows = fetch_all(
        """
        SELECT a.*, b.type_name
        FROM public."asset" a
        INNER JOIN public."asset_type" b ON a.asset_type_id = b.asset_type_id;
        """
    )
    return resp(200, {"items": rows})

# ---------- Handlers COUNTRIES ----------
@route("GET", r"/countries")
def list_countries(event, qs, params):
    """
    Retrieve all countries from the database.
    
    Returns:
        dict: HTTP response with status 200 and a JSON body containing:
            - items (list): List of country dictionaries with fields:
                country_id, name_en, name_es, alpha2, alpha3, flag_url
    """
    rows = fetch_all(
        """
        SELECT country_id, name_en, name_es, alpha2, alpha3, flag_url
        FROM public."country"
        ORDER BY name_en ASC;
        """
    )
    return resp(200, {"items": rows})

# ---------- Handlers TRADER ----------
@route("GET", r"/traders")
def list_traders(event, qs, params):
    """
    Retrieve a paginated list of traders with cursor-based pagination.
    
    Query Parameters:
        limit (int): Maximum number of traders to return. Default: 50, Max: 100
        after_timestamp (str): ISO 8601 timestamp for cursor pagination (returns traders before this)
        after_id (str): Use format "trader:123" with after_timestamp for tie-breaking
        user_id (int): Filter by user_id
        trader_type_id (int): Filter by trader_type_id
        trader_id (int): Filter by single trader_id (mutually exclusive with trader_ids)
        trader_ids (str): Comma-separated list of trader IDs (e.g., "1,2,3")
        search (str): Search by trader name (name + last_name) or nickname (case-insensitive)
        include_trader_details (bool): Include detailed trader information (default: false)
    
    Returns:
        200: {
            "items": [
                {
                    "type": "trader",
                    "id": "trader:123",
                    "timestamp": "ISO timestamp",
                    "trader_id": 123,
                    "user_id": int,
                    "trader_type_id": int,
                    "created_at": "ISO timestamp",
                    "updated_at": "ISO timestamp"
                }
            ],
            "has_more": bool,
            "next_cursor": {
                "after_timestamp": "ISO timestamp",
                "after_id": "trader:123"
            } | null
        }
    
    Pagination:
        - First request: GET /traders?limit=50
        - Next page: GET /traders?limit=50&after_timestamp=2025-11-27T19:00:00Z&after_id=trader:123
        - Continue until has_more is false
    """
    # Validate cursor pagination params with filters
    validated_params, error = validate_query_params(qs, TraderListQuery)
    if error:
        return resp(400, error)
    
    # Cursor params
    limit = validated_params.limit
    after_timestamp = validated_params.after_timestamp
    after_id = validated_params.after_id
    after_numeric_id = None
    if after_id:
        parts = after_id.split(":", 1)
        if len(parts) == 2 and parts[0] == "trader":
            try:
                after_numeric_id = int(parts[1])
            except ValueError:
                after_numeric_id = None
    
    # Filters
    filters, p = [], []
    
    # Use validated params for filters
    if validated_params.user_id is not None:
        filters.append("T.user_id = %s")
        p.append(validated_params.user_id)
    if validated_params.trader_type_id is not None:
        filters.append("T.trader_type_id = %s")
        p.append(validated_params.trader_type_id)
    
    # Search filter (name, last_name, or nickname)
    if validated_params.search:
        search_term = f"%{validated_params.search}%"
        filters.append(
            "(LOWER(U.name || ' ' || U.last_name) LIKE LOWER(%s) OR LOWER(U.nickname) LIKE LOWER(%s))"
        )
        p.extend([search_term, search_term])
    
    # Multiple trader_ids filter (overrides single trader_id if provided)
    trader_ids_raw = qs.get("trader_ids")
    if trader_ids_raw:
        try:
            trader_id_list = [int(x) for x in trader_ids_raw.split(",") if x.strip()]
        except ValueError:
            return resp(400, {"message": "trader_ids debe ser una lista de enteros separados por comas"})
        if trader_id_list:
            placeholders = ",".join(["%s"] * len(trader_id_list))
            filters.append(f"T.trader_id IN ({placeholders})")
            p.extend(trader_id_list)
    else:
        # Fallback single trader_id
        if validated_params.trader_id is not None:
            filters.append("T.trader_id = %s")
            p.append(validated_params.trader_id)
    
    # Cursor filter
    if after_timestamp:
        if after_numeric_id:
            filters.append("(T.created_at < %s OR (T.created_at = %s AND T.trader_id < %s))")
            p.extend([after_timestamp, after_timestamp, after_numeric_id])
        else:
            filters.append("T.created_at < %s")
            p.append(after_timestamp)
    
    where = (" WHERE " + " AND ".join(filters)) if filters else ""
    
    fetch_limit = limit + 1
    sql = f"""
        SELECT 
            T.trader_id,
            T.created_at,
            T.updated_at,
            U.name || ' ' || U.last_name AS fullname,
            U.nickname,
            U.avatar_url,
            C.flag_url,
            C.name_es,
            TT.name as trader_type,
            10 as followers,
            0.10 as ROI 
        FROM public."trader" T
        LEFT JOIN public."user" U on U.user_id = T.user_id
        LEFT JOIN public."country" C on C.country_id = U.country_id
        LEFT JOIN public."trader_type" TT ON TT.trader_type_id = T.trader_type_id
        {where}
        ORDER BY T.created_at DESC, T.trader_id DESC
        LIMIT %s;
    """
    p.append(fetch_limit)
    traders = fetch_all(sql, tuple(p))
    
    # Build items with metadata
    items = []
    for idx, t in enumerate(traders):
        if idx >= limit:
            break
        it = dict(t)
        it['type'] = 'trader'
        it['timestamp'] = it['created_at']
        it['id'] = f"trader:{it['trader_id']}"
        items.append(it)
    
    # Detect has_more and build cursor
    has_more = len(traders) > limit
    final_items = items[:limit]
    
    next_cursor = None
    if has_more and final_items:
        last = final_items[-1]
        next_cursor = {
            'after_timestamp': last['timestamp'].isoformat() if hasattr(last['timestamp'], 'isoformat') else str(last['timestamp']),
            'after_id': last['id']
        }
    
    return resp(200, {
        'items': final_items,
        'has_more': has_more,
        'next_cursor': next_cursor
    })


@route("PUT", r"/traders/(?P<id>\d+)")
def update_trader(event, qs, params):
    """Update trader information."""
    data = parse_body(event)
    fields = {}
    
    if "user_id" in data:
        fields["user_id"] = int(data["user_id"])
    if "trader_type_id" in data:
        fields["trader_type_id"] = int(data["trader_type_id"])
    
    if not fields:
        return resp(400, {"message": "Nada que actualizar"})
    
    sets, p = [], []
    for k, v in fields.items():
        sets.append(f'"{k}" = %s')
        p.append(v)
    p.append(int(params["id"]))
    
    sql = f'''UPDATE public."trader" SET {", ".join(sets)} WHERE trader_id = %s
              RETURNING trader_id, user_id, trader_type_id, created_at, updated_at;'''
    row = execute_returning(sql, tuple(p))
    if not row:
        return resp(404, {"message": "Trader no encontrado"})
    return resp(200, row)

# ---------- Handlers channel ----------
@route("GET", r"/channels/(?P<id>\d+)")
def get_channel(event, qs, params):
    row = fetch_all(
        """
        SELECT channel_id, trader_id, is_premium, description, created_at, updated_at
        FROM public."channel" WHERE trader_id = %s;
        """,
        (int(params["id"]),),
    )
    if not row:
        return resp(404, {"message": "Channel no encontrado"})
    return resp(200, row)

# ---------- Handlers channel messages ----------
@route("POST", r"/messages")
def create_channel_message(event, qs, params):
    """
    Crear un nuevo mensaje en un canal y notificar vía WebSocket.
    Only the channel owner (trader) can create messages in their channel.
    User is authenticated via Cognito JWT token.
    
    Body:
        channel_id (int): Channel ID
        trade_id (int, optional): Related trade ID
        content (str, optional): Message text content
        image (str, optional): Base64 encoded image (data:image/jpeg;base64,...)
        
    Returns:
        201: Message created successfully
        400: Validation error
        401: User not authenticated
        403: User does not own the channel
        500: Database error or S3 upload error
    """
    import boto3
    import base64
    import uuid
    from datetime import datetime
    
    # Extract user_id from Cognito token
    user_id = _get_user_id_from_token(event)
    if not user_id:
        return resp(401, {"message": "Usuario no autenticado o no encontrado"})
    
    # Validate request body with Pydantic
    validated_data, error = validate_body(event, MessageCreate)
    if error:
        return resp(400, error)
    
    # Verify channel ownership
    if not _verify_channel_ownership(validated_data.channel_id, user_id):
        return resp(403, {"message": "No tienes permiso para publicar en este canal"})
    
    # Upload image to S3 if provided
    image_url = None
    if validated_data.image:
        try:
            # Parse base64 image (format: "data:image/jpeg;base64,/9j/4AAQ...")
            if validated_data.image.startswith('data:'):
                # Extract mime type and base64 data
                header, base64_data = validated_data.image.split(',', 1)
                mime_type = header.split(':')[1].split(';')[0]  # e.g., "image/jpeg"
                extension = mime_type.split('/')[1]  # e.g., "jpeg"
            else:
                # Assume raw base64 without data URL prefix
                base64_data = validated_data.image
                extension = 'jpg'
                mime_type = 'image/jpeg'
            
            # Decode base64
            image_bytes = base64.b64decode(base64_data)
            
            # Generate unique filename
            timestamp = datetime.utcnow().strftime('%Y%m%d_%H%M%S')
            filename = f"messages/{validated_data.channel_id}/{timestamp}_{uuid.uuid4().hex[:8]}.{extension}"
            
            # Upload to S3
            s3_client = boto3.client('s3')
            bucket_name = os.environ.get('S3_BUCKET_NAME', 'safetrade-assets')  # Configure in template.yaml
            
            s3_client.put_object(
                Bucket=bucket_name,
                Key=filename,
                Body=image_bytes,
                ContentType=mime_type,
                CacheControl='max-age=31536000'  # Cache for 1 year
            )
            
            # Construct public URL
            region = os.environ.get('AWS_REGION', 'us-east-1')
            image_url = f"https://{bucket_name}.s3.{region}.amazonaws.com/{filename}"
            
        except Exception as e:
            print(f"Error uploading image to S3: {str(e)}")
            return resp(500, {"message": "Error al subir imagen", "detail": str(e)})
    
    # Insertar mensaje
    sql = """
        INSERT INTO public."message" (channel_id, trade_id, content, image_url)
        VALUES (%s, %s, %s, %s)
        RETURNING message_id, channel_id, trade_id, content, image_url, created_at;
    """
    row = execute_returning(sql, (
        validated_data.channel_id,
        validated_data.trade_id,
        validated_data.content,
        image_url
    ))
    
    if not row:
        return resp(500, {"message": "Error al crear mensaje"})
    
    # Notificar a través de WebSocket
    _queue_trade_notification(validated_data.channel_id, {
        "type": "new_message",
        "message": row
    })
    
    return resp(201, row)

@route("GET", r"/messages/(?P<channelId>\d+)")
def list_channel_messages(event, qs, params):
    """
    Obtener mensajes de un canal con paginación.
    
    Query Parameters:
        limit (str, optional): Número máximo de mensajes. Default: "50"
        offset (str, optional): Offset para paginación. Default: "0"
        order (str, optional): "asc" o "desc". Default: "desc"
    """
    channel_id = int(params["channelId"])
    limit = int(qs.get("limit", "50"))
    offset = int(qs.get("offset", "0"))
    order = qs.get("order", "desc").upper()
    
    if order not in ["ASC", "DESC"]:
        order = "DESC"
    
    sql = f"""
        SELECT message_id, channel_id, trader_id, trade_id, content, image_url, created_at
        FROM public."message"
        WHERE channel_id = %s
        ORDER BY created_at {order}
        LIMIT %s OFFSET %s;
    """
    
    rows = fetch_all(sql, (channel_id, limit, offset))
    
    # Contar total de mensajes en el canal
    count_sql = 'SELECT COUNT(*) as total FROM public."message" WHERE channel_id = %s;'
    count_row = fetch_one(count_sql, (channel_id,))
    total = count_row["total"] if count_row else 0
    
    return resp(200, {
        "items": rows,
        "total": total,
        "limit": limit,
        "offset": offset
    })

# ---------- FOLLOWERS: Seguir/Dejar de seguir traders ----------
@route("POST", r"/follow")
def follow_trader(event, qs, params):
    """
    Seguir a un trader.
    
    Body:
        user_id (int): ID del usuario que sigue
        trader_id (int): ID del trader a seguir
    
    Returns:
        201: Follower creado o reactivado
        400: Parámetros faltantes o inválidos
        409: Ya está siguiendo activamente
    """
    body = parse_body(event)
    user_id = body.get("user_id")
    trader_id = body.get("trader_id")
    
    if not user_id or not trader_id:
        return resp(400, {"message": "user_id y trader_id son requeridos"})
    
    # Verificar si ya existe relación
    existing = fetch_one(
        "SELECT follower_id, is_active FROM follower WHERE user_id = %s AND trader_id = %s",
        (user_id, trader_id)
    )
    
    if existing:
        if existing['is_active']:
            return resp(409, {"message": "Ya estás siguiendo a este trader"})
        
        # Reactivar follow inactivo
        execute(
            "UPDATE follower SET is_active = true WHERE follower_id = %s",
            (existing['follower_id'],)
        )
        
        # Registrar en historial
        execute(
            "INSERT INTO follower_history (user_id, trader_id, action) VALUES (%s, %s, 'follow')",
            (user_id, trader_id)
        )
        
        return resp(200, {
            "message": "Ahora sigues a este trader nuevamente",
            "follower_id": existing['follower_id'],
            "action": "reactivated"
        })
    
    # Crear nueva relación
    follower_id = execute_returning(
        "INSERT INTO follower (user_id, trader_id, is_active) VALUES (%s, %s, true) RETURNING follower_id",
        (user_id, trader_id)
    )
    
    if not follower_id:
        return resp(500, {"message": "Error al crear seguimiento"})
    
    # Registrar en historial
    execute(
        "INSERT INTO follower_history (user_id, trader_id, action) VALUES (%s, %s, 'follow')",
        (user_id, trader_id)
    )
    
    return resp(201, {
        "message": "Ahora sigues a este trader",
        "follower_id": follower_id['follower_id'],
        "action": "created"
    })

@route("POST", r"/unfollow")
def unfollow_trader(event, qs, params):
    """
    Dejar de seguir a un trader.
    
    Body:
        user_id (int): ID del usuario que deja de seguir
        trader_id (int): ID del trader a dejar de seguir
    
    Returns:
        200: Successfully unfollowed
        400: Parámetros faltantes
        404: No existe relación activa
    """
    body = parse_body(event)
    user_id = body.get("user_id")
    trader_id = body.get("trader_id")
    
    if not user_id or not trader_id:
        return resp(400, {"message": "user_id y trader_id son requeridos"})
    
    # Verificar si existe relación activa
    existing = fetch_one(
        "SELECT follower_id, is_active FROM follower WHERE user_id = %s AND trader_id = %s",
        (user_id, trader_id)
    )
    
    if not existing or not existing['is_active']:
        return resp(404, {"message": "No estás siguiendo a este trader"})
    
    # Desactivar follow (soft delete)
    execute(
        "UPDATE follower SET is_active = false WHERE follower_id = %s",
        (existing['follower_id'],)
    )
    
    # Registrar en historial
    execute(
        "INSERT INTO follower_history (user_id, trader_id, action) VALUES (%s, %s, 'unfollow')",
        (user_id, trader_id)
    )
    
    return resp(200, {
        "message": "Has dejado de seguir a este trader",
        "follower_id": existing['follower_id']
    })

@route("GET", r"/followers/(?P<traderId>\d+)")
def get_trader_followers(event, qs, params):
    """
    Obtener lista de seguidores activos de un trader con cursor-based pagination.
    
    Path Parameters:
        traderId (int): ID del trader
    
    Query Parameters:
        limit (int): Número máximo de resultados. Default: 50, Max: 100
        after_timestamp (str): ISO 8601 timestamp for cursor pagination (returns followers before this)
        after_id (str): Use format "follower:123" with after_timestamp for tie-breaking
    
    Returns:
        200: Lista de seguidores con información de usuario y metadata de paginación
        400: Parámetros inválidos
    
    Response:
        {
            "items": [...],
            "has_more": boolean,
            "next_cursor": {"after_timestamp": "ISO", "after_id": "follower:123"} | null
        }
    """
    trader_id = int(params["traderId"])
    
    # Validate cursor pagination params
    validated_params, error = validate_query_params(qs, CursorPaginationParams)
    if error:
        return resp(400, error)
    
    # Cursor params
    limit = validated_params.limit
    after_timestamp = validated_params.after_timestamp
    after_id = validated_params.after_id
    after_numeric_id = None
    if after_id:
        parts = after_id.split(":", 1)
        if len(parts) == 2 and parts[0] == "follower":
            try:
                after_numeric_id = int(parts[1])
            except ValueError:
                after_numeric_id = None
    
    # Filters
    filters = ["f.trader_id = %s", "f.is_active = true"]
    params_list = [trader_id]
    
    # Cursor filter
    if after_timestamp:
        if after_numeric_id:
            filters.append("(f.created_at < %s OR (f.created_at = %s AND f.follower_id < %s))")
            params_list.extend([after_timestamp, after_timestamp, after_numeric_id])
        else:
            filters.append("f.created_at < %s")
            params_list.append(after_timestamp)
    
    where_clause = " WHERE " + " AND ".join(filters)
    fetch_limit = limit + 1
    
    # Obtener seguidores activos con información de usuario
    sql = f"""
        SELECT 
            f.follower_id,
            f.user_id,
            f.trader_id,
            f.created_at as followed_at,
            u.nickname,
            u.email,
            concat(u.name, ' ', u.last_name) AS user_name
        FROM follower f
        JOIN "user" u ON f.user_id = u.user_id
        {where_clause}
        ORDER BY f.created_at DESC, f.follower_id DESC
        LIMIT %s
    """
    params_list.append(fetch_limit)
    
    rows = fetch_all(sql, tuple(params_list))
    
    # Build items and pagination
    items = []
    for r in rows[:limit]:
        it = dict(r)
        it['id'] = f"follower:{it['follower_id']}"
        it['timestamp'] = it['followed_at']
        items.append(it)
    
    has_more = len(rows) > limit
    next_cursor = None
    if has_more and items:
        last = items[-1]
        ts = last['timestamp']
        ts_str = ts.isoformat() if hasattr(ts, 'isoformat') else str(ts)
        next_cursor = {
            'after_timestamp': ts_str,
            'after_id': last['id']
        }
    
    return resp(200, {
        "items": items,
        "has_more": has_more,
        "next_cursor": next_cursor
    })

@route("GET", r"/following/(?P<userId>\d+)")
def get_user_following(event, qs, params):
    """
    Obtener lista de traders que sigue un usuario con cursor-based pagination.
    
    Path Parameters:
        userId (int): ID del usuario
    
    Query Parameters:
        limit (int): Número máximo de resultados. Default: 50, Max: 100
        after_timestamp (str): ISO 8601 timestamp for cursor pagination (returns following before this)
        after_id (str): Use format "follower:123" with after_timestamp for tie-breaking
    
    Returns:
        200: Lista de traders seguidos con metadata de paginación
        400: Parámetros inválidos
    
    Response:
        {
            "items": [...],
            "has_more": boolean,
            "next_cursor": {"after_timestamp": "ISO", "after_id": "follower:123"} | null
        }
    """
    user_id = int(params["userId"])
    
    # Validate cursor pagination params
    validated_params, error = validate_query_params(qs, CursorPaginationParams)
    if error:
        return resp(400, error)
    
    # Cursor params
    limit = validated_params.limit
    after_timestamp = validated_params.after_timestamp
    after_id = validated_params.after_id
    after_numeric_id = None
    if after_id:
        parts = after_id.split(":", 1)
        if len(parts) == 2 and parts[0] == "follower":
            try:
                after_numeric_id = int(parts[1])
            except ValueError:
                after_numeric_id = None
    
    # Filters
    filters = ["f.user_id = %s", "f.is_active = true"]
    params_list = [user_id]
    
    # Cursor filter
    if after_timestamp:
        if after_numeric_id:
            filters.append("(f.created_at < %s OR (f.created_at = %s AND f.follower_id < %s))")
            params_list.extend([after_timestamp, after_timestamp, after_numeric_id])
        else:
            filters.append("f.created_at < %s")
            params_list.append(after_timestamp)
    
    where_clause = " WHERE " + " AND ".join(filters)
    fetch_limit = limit + 1
    
    # Obtener traders seguidos con información del trader
    sql = f"""
        SELECT
            f.follower_id,
            f.user_id,
            f.trader_id,
            f.created_at as followed_at,
            concat(u.name, ' ', u.last_name) AS trader_name,
            u.nickname as trader_nickname,
            tt.name as trader_type,
            t.description as trader_bio
        FROM follower f
        JOIN trader t ON f.trader_id = t.trader_id
        JOIN trader_type tt ON t.trader_type_id = tt.trader_type_id
        JOIN "user" u ON t.user_id = u.user_id
        {where_clause}
        ORDER BY f.created_at DESC, f.follower_id DESC
        LIMIT %s
    """
    params_list.append(fetch_limit)
    
    rows = fetch_all(sql, tuple(params_list))
    
    # Build items and pagination
    items = []
    for r in rows[:limit]:
        it = dict(r)
        it['id'] = f"follower:{it['follower_id']}"
        it['timestamp'] = it['followed_at']
        items.append(it)
    
    has_more = len(rows) > limit
    next_cursor = None
    if has_more and items:
        last = items[-1]
        ts = last['timestamp']
        ts_str = ts.isoformat() if hasattr(ts, 'isoformat') else str(ts)
        next_cursor = {
            'after_timestamp': ts_str,
            'after_id': last['id']
        }
    
    return resp(200, {
        "items": items,
        "has_more": has_more,
        "next_cursor": next_cursor
    })

@route("GET", r"/follow/status")
def check_follow_status(event, qs, params):
    """
    Verificar si un usuario está siguiendo a un trader.
    
    Query Parameters:
        user_id (str): ID del usuario
        trader_id (str): ID del trader
    
    Returns:
        200: Estado del seguimiento
        400: Parámetros faltantes o inválidos
    """
    # Validate query parameters with Pydantic
    validated_params, error = validate_query_params(qs, FollowerParams)
    if error:
        return resp(400, error)
    
    existing = fetch_one(
        "SELECT follower_id, is_active, created_at FROM follower WHERE user_id = %s AND trader_id = %s",
        (validated_params.user_id, validated_params.trader_id)
    )
    
    if not existing:
        return resp(200, {
            "is_following": False,
            "follower_id": None
        })
    
    return resp(200, {
        "is_following": existing['is_active'],
        "follower_id": existing['follower_id'],
        "followed_at": existing['created_at']
    })

# ---------- DEBUG: Listar tablas y estructura ----------
@route("GET", r"/debug/tables")
def debug_tables(event, qs, params):
    """Lista todas las tablas de la DB con sus columnas"""
    tables = fetch_all("""
        SELECT table_name 
        FROM information_schema.tables 
        WHERE table_schema = 'public' 
        ORDER BY table_name;
    """)
    
    result = {}
    for t in tables:
        table_name = t['table_name']
        columns = fetch_all("""
            SELECT column_name, data_type, is_nullable
            FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = %s
            ORDER BY ordinal_position;
        """, (table_name,))
        result[table_name] = columns
    
    return resp(200, result)


# ============================================
# APPLE STOREKIT 2 NOTIFICATION HANDLERS
# ============================================

def _decode_jws_payload(jws_token):
    """
    Decodifica el payload JWS de Apple sin verificar la firma.
    
    Para producción, deberías verificar la firma usando las claves públicas de Apple.
    Esta implementación simplificada solo decodifica el payload para desarrollo/testing.
    
    Args:
        jws_token (str): Token JWS firmado de Apple (formato: header.payload.signature)
    
    Returns:
        dict: Payload decodificado como diccionario
    
    Raises:
        ValueError: Si el token no tiene el formato correcto
    """
    try:
        # JWS tiene formato: header.payload.signature
        parts = jws_token.split('.')
        if len(parts) != 3:
            raise ValueError(f"Invalid JWS format: expected 3 parts, got {len(parts)}")
        
        # Decodificar el payload (segunda parte)
        payload_b64 = parts[1]
        
        # Añadir padding si es necesario (base64 requiere múltiplos de 4)
        padding = len(payload_b64) % 4
        if padding:
            payload_b64 += '=' * (4 - padding)
        
        # Decodificar de base64
        payload_bytes = base64.urlsafe_b64decode(payload_b64)
        payload_json = payload_bytes.decode('utf-8')
        
        return json.loads(payload_json)
    
    except Exception as e:
        print(f"Error decoding JWS payload: {e}")
        raise ValueError(f"Failed to decode JWS: {str(e)}")


def _get_product_by_apple_id(apple_product_id):
    """
    Busca el producto interno y trader_id usando el apple_product_id.
    
    Args:
        apple_product_id (str): ID del producto de Apple (ej: "com.safetrade.trader123")
    
    Returns:
        dict: Diccionario con product_id, trader_id, product_name, price
        None: Si no se encuentra el producto
    """
    try:
        product = fetch_one(
            """
            SELECT 
                p.product_id,
                p.product_name,
                p.price,
                p.product_type,
                p.apple_product_id,
                c.trader_id
            FROM product p
            LEFT JOIN channel c ON c.channel_id::text = 
                REGEXP_REPLACE(p.apple_product_id, '^.*\\.trader(\\d+).*$', '\\1')
            WHERE p.apple_product_id = %s
            LIMIT 1;
            """,
            (apple_product_id,)
        )
        
        if not product:
            print(f"⚠️ Product not found for apple_product_id: {apple_product_id}")
            return None
        
        return product
    
    except Exception as e:
        print(f"Error fetching product by apple_product_id: {e}")
        return None


def _get_product_by_google_id(google_product_id):
    """
    Busca el producto interno y trader_id usando el google_product_id.
    
    Args:
        google_product_id (str): ID del producto de Google (ej: "trader5_monthly")
    
    Returns:
        dict: Diccionario con product_id, trader_id, product_name, price
        None: Si no se encuentra el producto
    """
    try:
        product = fetch_one(
            """
            SELECT 
                p.product_id,
                p.product_name,
                p.price,
                p.product_type,
                p.google_product_id,
                c.trader_id
            FROM product p
            LEFT JOIN channel c ON c.channel_id::text = 
                REGEXP_REPLACE(p.google_product_id, '^trader(\\d+)_.*$', '\\1')
            WHERE p.google_product_id = %s
            LIMIT 1;
            """,
            (google_product_id,)
        )
        
        if not product:
            print(f"⚠️ Product not found for google_product_id: {google_product_id}")
            return None
        
        return product
    
    except Exception as e:
        print(f"Error fetching product by google_product_id: {e}")
        return None


def _get_user_id_by_cognito_sub(cognito_sub):
    """
    Busca el user_id interno usando el cognito_sub.
    
    Args:
        cognito_sub (str): Cognito subject ID del usuario
    
    Returns:
        int: user_id si se encuentra
        None: Si no se encuentra el usuario
    """
    try:
        user = fetch_one(
            "SELECT user_id FROM public.\"user\" WHERE cognito_sub = %s LIMIT 1;",
            (cognito_sub,)
        )
        return user['user_id'] if user else None
    except Exception as e:
        print(f"Error fetching user by cognito_sub: {e}")
        return None


def _handle_apple_subscribed(transaction_info, renewal_info, product, user_id):
    """
    Maneja el evento SUBSCRIBED (compra inicial de suscripción).
    
    Crea un nuevo registro en la tabla access con el originalTransactionId.
    También registra la transacción en payment_transaction.
    
    Args:
        transaction_info (dict): Información decodificada de la transacción
        renewal_info (dict): Información decodificada de renovación (puede ser None)
        product (dict): Información del producto desde la DB
        user_id (int): ID del usuario que realizó la compra
    
    Returns:
        dict: Registro de access creado
    """
    try:
        original_transaction_id = transaction_info['originalTransactionId']
        expires_timestamp = transaction_info.get('expiresDate')
        
        # Convertir timestamp de milisegundos a datetime
        expiring_dt = None
        if expires_timestamp:
            expiring_dt = datetime.fromtimestamp(expires_timestamp / 1000, tz=timezone.utc)
        
        # Determinar auto_renew_status
        auto_renew_status = renewal_info.get('autoRenewStatus', 1) if renewal_info else 1
        
        # Determinar status_id (asumiendo 1=Active, ajusta según tu tabla status)
        status_id = 1  # Active
        
        # Crear registro en access
        access_record = execute_returning(
            """
            INSERT INTO access (
                user_id, 
                expiring_timestamp, 
                original_transaction_id, 
                platform, 
                auto_renew_status, 
                status_id,
                product_id,
                trader_id,
                created_at,
                updated_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, NOW(), NOW())
            RETURNING access_id, user_id, expiring_timestamp, original_transaction_id, 
                      platform, auto_renew_status, status_id, product_id, trader_id;
            """,
            (
                user_id,
                expiring_dt,
                original_transaction_id,
                'apple',
                auto_renew_status == 1,
                status_id,
                product['product_id'],
                product.get('trader_id'),
            )
        )
        
        # Registrar en payment_transaction
        amount = product.get('price', 0)
        _create_payment_transaction(
            user_id=user_id,
            product_id=product['product_id'],
            access_id=access_record['access_id'],
            transaction_id_gateway=transaction_info['transactionId'],
            amount=amount,
            status_id=1  # Completed/Active
        )
        
        print(f"✅ SUBSCRIBED: Created access_id={access_record['access_id']} for user_id={user_id}")
        return access_record
    
    except Exception as e:
        print(f"❌ Error handling SUBSCRIBED event: {e}")
        raise


def _handle_apple_did_renew(transaction_info, renewal_info, product, user_id):
    """
    Maneja el evento DID_RENEW (renovación de suscripción).
    
    Busca el registro en access usando originalTransactionId y actualiza 
    la fecha de expiración (expiring_timestamp).
    
    Args:
        transaction_info (dict): Información decodificada de la transacción
        renewal_info (dict): Información decodificada de renovación (puede ser None)
        product (dict): Información del producto desde la DB
        user_id (int): ID del usuario
    
    Returns:
        dict: Registro de access actualizado
    """
    try:
        original_transaction_id = transaction_info['originalTransactionId']
        expires_timestamp = transaction_info.get('expiresDate')
        
        # Convertir timestamp de milisegundos a datetime
        expiring_dt = None
        if expires_timestamp:
            expiring_dt = datetime.fromtimestamp(expires_timestamp / 1000, tz=timezone.utc)
        
        # Actualizar access
        execute(
            """
            UPDATE access
            SET expiring_timestamp = %s,
                auto_renew_status = %s,
                updated_at = NOW()
            WHERE original_transaction_id = %s;
            """,
            (
                expiring_dt,
                renewal_info.get('autoRenewStatus', 1) == 1 if renewal_info else True,
                original_transaction_id
            )
        )
        
        # Obtener el access_id para registrar la transacción
        access_record = fetch_one(
            "SELECT access_id, user_id FROM access WHERE original_transaction_id = %s LIMIT 1;",
            (original_transaction_id,)
        )
        
        if access_record:
            # Registrar renovación en payment_transaction
            amount = product.get('price', 0)
            _create_payment_transaction(
                user_id=access_record['user_id'],
                product_id=product['product_id'],
                access_id=access_record['access_id'],
                transaction_id_gateway=transaction_info['transactionId'],
                amount=amount,
                status_id=1  # Completed
            )
            
            print(f"✅ DID_RENEW: Updated access for original_tx={original_transaction_id}, new expiry={expiring_dt}")
            return access_record
        else:
            print(f"⚠️ DID_RENEW: Access not found for original_tx={original_transaction_id}")
            return None
    
    except Exception as e:
        print(f"❌ Error handling DID_RENEW event: {e}")
        raise


def _handle_apple_expired(transaction_info, product):
    """
    Maneja el evento EXPIRED (suscripción expirada).
    
    Actualiza el status_id en access a inactivo (asumiendo status_id=2 para inactivo).
    
    Args:
        transaction_info (dict): Información decodificada de la transacción
        product (dict): Información del producto desde la DB
    
    Returns:
        bool: True si se actualizó correctamente
    """
    try:
        original_transaction_id = transaction_info['originalTransactionId']
        
        # Actualizar status a inactivo (ajusta el status_id según tu tabla)
        execute(
            """
            UPDATE access
            SET status_id = 2,  -- Asumiendo 2 = Inactive/Expired
                updated_at = NOW()
            WHERE original_transaction_id = %s;
            """,
            (original_transaction_id,)
        )
        
        print(f"✅ EXPIRED: Deactivated subscription for original_tx={original_transaction_id}")
        return True
    
    except Exception as e:
        print(f"❌ Error handling EXPIRED event: {e}")
        raise


def _handle_apple_refund(transaction_info, product):
    """
    Maneja el evento REFUND (reembolso de compra).
    
    Actualiza el status_id en access a inactivo/reembolsado.
    Opcionalmente, registra una transacción de reembolso.
    
    Args:
        transaction_info (dict): Información decodificada de la transacción
        product (dict): Información del producto desde la DB
    
    Returns:
        bool: True si se procesó correctamente
    """
    try:
        original_transaction_id = transaction_info['originalTransactionId']
        
        # Actualizar status a refunded (ajusta según tu tabla status)
        execute(
            """
            UPDATE access
            SET status_id = 3,  -- Asumiendo 3 = Refunded
                updated_at = NOW()
            WHERE original_transaction_id = %s;
            """,
            (original_transaction_id,)
        )
        
        # Opcional: registrar transacción de reembolso en payment_transaction
        access_record = fetch_one(
            "SELECT access_id, user_id FROM access WHERE original_transaction_id = %s LIMIT 1;",
            (original_transaction_id,)
        )
        
        if access_record:
            _create_payment_transaction(
                user_id=access_record['user_id'],
                product_id=product['product_id'],
                access_id=access_record['access_id'],
                transaction_id_gateway=transaction_info['transactionId'],
                amount=-abs(product.get('price', 0)),  # Monto negativo para reembolso
                status_id=3  # Refunded
            )
        
        print(f"✅ REFUND: Processed refund for original_tx={original_transaction_id}")
        return True
    
    except Exception as e:
        print(f"❌ Error handling REFUND event: {e}")
        raise


def _create_payment_transaction(user_id, product_id, access_id, transaction_id_gateway, amount, status_id):
    """
    Crea un registro en payment_transaction.
    
    Args:
        user_id (int): ID del usuario
        product_id (int): ID del producto
        access_id (int): ID del access relacionado
        transaction_id_gateway (str): ID de transacción de Apple
        amount (Decimal/float): Monto de la transacción
        status_id (int): Status de la transacción
    
    Returns:
        dict: Registro creado
    """
    try:
        return execute_returning(
            """
            INSERT INTO payment_transaction (
                user_id, 
                product_id, 
                access_id, 
                status_id, 
                amount, 
                payment_gateway_id,
                created_at,
                updated_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, NOW(), NOW())
            RETURNING transaction_id, user_id, product_id, access_id, status_id, amount, payment_gateway_id;
            """,
            (user_id, product_id, access_id, status_id, amount, transaction_id_gateway)
        )
    except Exception as e:
        print(f"Error creating payment_transaction: {e}")
        raise


@route("POST", r"/apple/notifications")
def handle_apple_notification(event, qs, params):
    """
    Endpoint para recibir notificaciones de Apple App Store Server Notifications V2.
    
    Este endpoint:
    1. Recibe el payload con signedPayload de Apple
    2. Decodifica el JWS (sin verificar firma en desarrollo)
    3. Mapea el productId de Apple a nuestro product_id interno
    4. Procesa el evento según notificationType:
       - SUBSCRIBED: Crea registro en access
       - DID_RENEW: Actualiza expiring_timestamp
       - EXPIRED: Marca como inactivo
       - REFUND: Procesa reembolso
    5. Registra cada transacción en payment_transaction
    
    Args:
        event: Lambda event con el body de la notificación
        qs: Query string parameters (no usado)
        params: Path parameters (no usado)
    
    Returns:
        HTTP response con status 200 si éxito, 400/500 si error
    """
    try:
        # Parsear y validar el body
        validated_data, error = validate_body(event, AppleNotificationPayload)
        if error:
            return resp(400, {"message": "Invalid payload", "errors": error})
        
        notification_type = validated_data.notificationType
        notification_uuid = validated_data.notificationUUID
        data = validated_data.data
        
        print(f"📬 Apple Notification received: type={notification_type}, uuid={notification_uuid}")
        
        # Decodificar signedTransactionInfo
        transaction_info = _decode_jws_payload(data.signedTransactionInfo)
        
        # Decodificar signedRenewalInfo si existe
        renewal_info = None
        if data.signedRenewalInfo:
            renewal_info = _decode_jws_payload(data.signedRenewalInfo)
        
        # Extraer datos clave
        product_id_apple = transaction_info.get('productId')
        original_transaction_id = transaction_info.get('originalTransactionId')
        
        if not product_id_apple or not original_transaction_id:
            return resp(400, {
                "message": "Missing required fields in transaction",
                "productId": product_id_apple,
                "originalTransactionId": original_transaction_id
            })
        
        # Mapear producto de Apple a producto interno
        product = _get_product_by_apple_id(product_id_apple)
        if not product:
            return resp(404, {
                "message": f"Product not found for apple_product_id: {product_id_apple}",
                "notification_type": notification_type
            })
        
        # TODO: Extraer user_id del payload de Apple o usar otro método
        # Por ahora, asumimos que necesitas implementar autenticación
        # Opción 1: Apple envía appAccountToken que mapeas a user_id
        # Opción 2: Buscas en access por original_transaction_id existente
        
        # Para este ejemplo, intentamos buscar el user existente si es renovación
        user_id = None
        if notification_type in ['DID_RENEW', 'EXPIRED', 'REFUND']:
            existing_access = fetch_one(
                "SELECT user_id FROM access WHERE original_transaction_id = %s LIMIT 1;",
                (original_transaction_id,)
            )
            user_id = existing_access['user_id'] if existing_access else None
        
        # Para SUBSCRIBED, necesitas el appAccountToken o cognito_sub del payload
        # Este es un campo que configuras en tu app iOS
        if notification_type == 'SUBSCRIBED':
            # Apple puede enviar appAccountToken en el payload
            app_account_token = transaction_info.get('appAccountToken')
            if app_account_token:
                # Asumiendo que usas cognito_sub como appAccountToken
                user_id = _get_user_id_by_cognito_sub(app_account_token)
            
            if not user_id:
                return resp(400, {
                    "message": "Cannot determine user_id for SUBSCRIBED event",
                    "hint": "Ensure appAccountToken is set when purchasing"
                })
        
        # Procesar según tipo de notificación
        result = None
        
        if notification_type == 'SUBSCRIBED':
            result = _handle_apple_subscribed(transaction_info, renewal_info, product, user_id)
        
        elif notification_type == 'DID_RENEW':
            result = _handle_apple_did_renew(transaction_info, renewal_info, product, user_id)
        
        elif notification_type == 'EXPIRED':
            result = _handle_apple_expired(transaction_info, product)
        
        elif notification_type == 'REFUND':
            result = _handle_apple_refund(transaction_info, product)
        
        else:
            # Tipos no manejados: DID_CHANGE_RENEWAL_STATUS, GRACE_PERIOD_EXPIRED, etc.
            print(f"⚠️ Unhandled notification type: {notification_type}")
            return resp(200, {
                "message": f"Notification type {notification_type} acknowledged but not processed",
                "notification_uuid": notification_uuid
            })
        
        return resp(200, {
            "message": f"Notification {notification_type} processed successfully",
            "notification_uuid": notification_uuid,
            "original_transaction_id": original_transaction_id,
            "product": product['product_name'],
            "result": result
        })
    
    except ValueError as ve:
        print(f"Validation error: {ve}")
        return resp(400, {"message": "Invalid request", "detail": str(ve)})
    
    except Exception as e:
        print(f"Error processing Apple notification: {e}")
        import traceback
        traceback.print_exc()
        return resp(500, {"message": "Internal server error", "detail": str(e)})


# ============================================
# GOOGLE PLAY BILLING NOTIFICATION HANDLERS
# ============================================

# Google Play Notification Types (subscriptionNotification.notificationType)
GOOGLE_SUBSCRIPTION_RECOVERED = 1
GOOGLE_SUBSCRIPTION_RENEWED = 2
GOOGLE_SUBSCRIPTION_CANCELED = 3
GOOGLE_SUBSCRIPTION_PURCHASED = 4
GOOGLE_SUBSCRIPTION_ON_HOLD = 5
GOOGLE_SUBSCRIPTION_IN_GRACE_PERIOD = 6
GOOGLE_SUBSCRIPTION_RESTARTED = 7
GOOGLE_SUBSCRIPTION_PRICE_CHANGE_CONFIRMED = 8
GOOGLE_SUBSCRIPTION_DEFERRED = 9
GOOGLE_SUBSCRIPTION_PAUSED = 10
GOOGLE_SUBSCRIPTION_PAUSE_SCHEDULE_CHANGED = 11
GOOGLE_SUBSCRIPTION_REVOKED = 12
GOOGLE_SUBSCRIPTION_EXPIRED = 13

# One-time product notification types
GOOGLE_ONE_TIME_PRODUCT_PURCHASED = 1
GOOGLE_ONE_TIME_PRODUCT_CANCELED = 2


def _verify_google_purchase_token(package_name, product_id, purchase_token):
    """
    Verifica un purchase token con la API de Google Play Developer.
    
    En producción, debes hacer una llamada a la API de Google Play para obtener
    los detalles de la compra y verificar su validez.
    
    API Endpoint:
    - Subscriptions: https://androidpublisher.googleapis.com/androidpublisher/v3/applications/{packageName}/purchases/subscriptions/{subscriptionId}/tokens/{token}
    - Products: https://androidpublisher.googleapis.com/androidpublisher/v3/applications/{packageName}/purchases/products/{productId}/tokens/{token}
    
    Args:
        package_name (str): Package name de la app (ej: "com.safetrade.app")
        product_id (str): ID del producto (ej: "trader5_monthly")
        purchase_token (str): Token de compra de Google
    
    Returns:
        dict: Datos de la compra desde Google API
        None: Si la verificación falla
    """
    # TODO: Implementar llamada real a Google Play Developer API
    # Por ahora, retornamos datos simulados para desarrollo
    
    print(f"⚠️ MOCK: Verifying Google purchase token: {purchase_token[:20]}...")
    
    # En producción, usar google-auth y google-api-python-client:
    # from google.oauth2 import service_account
    # from googleapiclient.discovery import build
    # 
    # credentials = service_account.Credentials.from_service_account_file(
    #     'path/to/service-account.json',
    #     scopes=['https://www.googleapis.com/auth/androidpublisher']
    # )
    # 
    # service = build('androidpublisher', 'v3', credentials=credentials)
    # result = service.purchases().subscriptions().get(
    #     packageName=package_name,
    #     subscriptionId=product_id,
    #     token=purchase_token
    # ).execute()
    
    # Mock data para desarrollo
    return {
        "kind": "androidpublisher#subscriptionPurchase",
        "startTimeMillis": str(int(datetime.now(timezone.utc).timestamp() * 1000)),
        "expiryTimeMillis": str(int((datetime.now(timezone.utc) + timedelta(days=30)).timestamp() * 1000)),
        "autoRenewing": True,
        "priceCurrencyCode": "USD",
        "priceAmountMicros": "9990000",  # $9.99
        "countryCode": "US",
        "paymentState": 1,  # 1 = paid
        "orderId": f"GPA.{purchase_token[:10]}..{purchase_token[-10:]}"
    }


def _handle_google_subscription_purchased(notification, purchase_data, product, user_id):
    """
    Maneja SUBSCRIPTION_PURCHASED (nueva suscripción).
    
    Args:
        notification (dict): Google subscription notification
        purchase_data (dict): Datos de la compra desde Google API
        product (dict): Información del producto desde DB
        user_id (int): ID del usuario
    
    Returns:
        dict: Registro de access creado
    """
    try:
        purchase_token = notification['purchaseToken']
        
        # Convertir timestamp de milisegundos a datetime
        expiry_millis = int(purchase_data.get('expiryTimeMillis', 0))
        expiring_dt = datetime.fromtimestamp(expiry_millis / 1000, tz=timezone.utc) if expiry_millis else None
        
        auto_renew = purchase_data.get('autoRenewing', False)
        order_id = purchase_data.get('orderId', purchase_token)
        
        # Crear registro en access
        access_record = execute_returning(
            """
            INSERT INTO access (
                user_id,
                expiring_timestamp,
                original_transaction_id,
                platform,
                auto_renew_status,
                status_id,
                product_id,
                trader_id,
                created_at,
                updated_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, NOW(), NOW())
            RETURNING access_id, user_id, expiring_timestamp, original_transaction_id,
                      platform, auto_renew_status, status_id, product_id, trader_id;
            """,
            (
                user_id,
                expiring_dt,
                purchase_token,  # Google usa purchase_token como identificador único
                'google',
                auto_renew,
                1,  # Active
                product['product_id'],
                product.get('trader_id'),
            )
        )
        
        # Registrar en payment_transaction
        price_micros = int(purchase_data.get('priceAmountMicros', 0))
        amount = price_micros / 1000000  # Convertir micros a dólares
        
        _create_payment_transaction(
            user_id=user_id,
            product_id=product['product_id'],
            access_id=access_record['access_id'],
            transaction_id_gateway=order_id,
            amount=amount or product.get('price', 0),
            status_id=1
        )
        
        print(f"✅ GOOGLE SUBSCRIPTION_PURCHASED: Created access_id={access_record['access_id']} for user_id={user_id}")
        return access_record
    
    except Exception as e:
        print(f"❌ Error handling Google SUBSCRIPTION_PURCHASED: {e}")
        raise


def _handle_google_subscription_renewed(notification, purchase_data, product):
    """
    Maneja SUBSCRIPTION_RENEWED (renovación automática).
    
    Args:
        notification (dict): Google subscription notification
        purchase_data (dict): Datos de la compra desde Google API
        product (dict): Información del producto desde DB
    
    Returns:
        dict: Registro de access actualizado
    """
    try:
        purchase_token = notification['purchaseToken']
        
        # Convertir timestamp
        expiry_millis = int(purchase_data.get('expiryTimeMillis', 0))
        expiring_dt = datetime.fromtimestamp(expiry_millis / 1000, tz=timezone.utc) if expiry_millis else None
        
        auto_renew = purchase_data.get('autoRenewing', False)
        
        # Actualizar access
        execute(
            """
            UPDATE access
            SET expiring_timestamp = %s,
                auto_renew_status = %s,
                updated_at = NOW()
            WHERE original_transaction_id = %s;
            """,
            (expiring_dt, auto_renew, purchase_token)
        )
        
        # Obtener access_id
        access_record = fetch_one(
            "SELECT access_id, user_id FROM access WHERE original_transaction_id = %s LIMIT 1;",
            (purchase_token,)
        )
        
        if access_record:
            # Registrar renovación
            price_micros = int(purchase_data.get('priceAmountMicros', 0))
            amount = price_micros / 1000000
            order_id = purchase_data.get('orderId', purchase_token)
            
            _create_payment_transaction(
                user_id=access_record['user_id'],
                product_id=product['product_id'],
                access_id=access_record['access_id'],
                transaction_id_gateway=order_id,
                amount=amount or product.get('price', 0),
                status_id=1
            )
            
            print(f"✅ GOOGLE SUBSCRIPTION_RENEWED: Updated access for token={purchase_token[:20]}..., new expiry={expiring_dt}")
            return access_record
        else:
            print(f"⚠️ GOOGLE SUBSCRIPTION_RENEWED: Access not found for token={purchase_token[:20]}...")
            return None
    
    except Exception as e:
        print(f"❌ Error handling Google SUBSCRIPTION_RENEWED: {e}")
        raise


def _handle_google_subscription_expired(notification):
    """
    Maneja SUBSCRIPTION_EXPIRED (suscripción expirada).
    
    Args:
        notification (dict): Google subscription notification
    
    Returns:
        bool: True si se actualizó correctamente
    """
    try:
        purchase_token = notification['purchaseToken']
        
        execute(
            """
            UPDATE access
            SET status_id = 2,  -- Expired
                updated_at = NOW()
            WHERE original_transaction_id = %s;
            """,
            (purchase_token,)
        )
        
        print(f"✅ GOOGLE SUBSCRIPTION_EXPIRED: Deactivated subscription for token={purchase_token[:20]}...")
        return True
    
    except Exception as e:
        print(f"❌ Error handling Google SUBSCRIPTION_EXPIRED: {e}")
        raise


def _handle_google_subscription_revoked(notification):
    """
    Maneja SUBSCRIPTION_REVOKED (reembolso/revocación).
    
    Args:
        notification (dict): Google subscription notification
    
    Returns:
        bool: True si se procesó correctamente
    """
    try:
        purchase_token = notification['purchaseToken']
        
        execute(
            """
            UPDATE access
            SET status_id = 3,  -- Refunded
                updated_at = NOW()
            WHERE original_transaction_id = %s;
            """,
            (purchase_token,)
        )
        
        # Registrar reembolso en payment_transaction
        access_record = fetch_one(
            "SELECT access_id, user_id, product_id FROM access WHERE original_transaction_id = %s LIMIT 1;",
            (purchase_token,)
        )
        
        if access_record:
            product = fetch_one(
                "SELECT price FROM product WHERE product_id = %s;",
                (access_record['product_id'],)
            )
            
            _create_payment_transaction(
                user_id=access_record['user_id'],
                product_id=access_record['product_id'],
                access_id=access_record['access_id'],
                transaction_id_gateway=f"REFUND_{purchase_token[:20]}",
                amount=-abs(product.get('price', 0)),
                status_id=3
            )
        
        print(f"✅ GOOGLE SUBSCRIPTION_REVOKED: Processed refund for token={purchase_token[:20]}...")
        return True
    
    except Exception as e:
        print(f"❌ Error handling Google SUBSCRIPTION_REVOKED: {e}")
        raise


@route("POST", r"/google/notifications")
def handle_google_notification(event, qs, params):
    """
    Endpoint para recibir notificaciones de Google Play Billing (Real-Time Developer Notifications).
    
    Google envía notificaciones vía Cloud Pub/Sub en formato:
    {
      "message": {
        "data": "<base64-encoded DeveloperNotification>",
        "messageId": "123456789",
        "publishTime": "2024-01-10T14:30:00Z"
      },
      "subscription": "projects/PROJECT_ID/subscriptions/SUBSCRIPTION_ID"
    }
    
    Este endpoint:
    1. Decodifica el mensaje base64 de Pub/Sub
    2. Extrae la notificación de suscripción
    3. Verifica el purchase_token con Google Play API
    4. Procesa según notificationType:
       - SUBSCRIPTION_PURCHASED (4): Crear access
       - SUBSCRIPTION_RENEWED (2): Actualizar expiring_timestamp
       - SUBSCRIPTION_EXPIRED (13): Marcar como inactivo
       - SUBSCRIPTION_REVOKED (12): Procesar reembolso
    
    Args:
        event: Lambda event con el body de Pub/Sub
        qs: Query string parameters
        params: Path parameters
    
    Returns:
        HTTP response con status 200
    """
    try:
        # Parsear body
        body = parse_body(event)
        
        # Extraer mensaje de Pub/Sub
        if 'message' not in body:
            return resp(400, {"message": "Invalid Pub/Sub message: missing 'message' field"})
        
        pubsub_message = body['message']
        message_id = pubsub_message.get('messageId', 'unknown')
        
        # Decodificar data (base64)
        if 'data' not in pubsub_message:
            # Puede ser notificación de test
            if 'attributes' in pubsub_message:
                print(f"📬 Google Test Notification received: {message_id}")
                return resp(200, {"message": "Test notification acknowledged"})
            return resp(400, {"message": "Invalid Pub/Sub message: missing 'data' field"})
        
        data_b64 = pubsub_message['data']
        data_json = base64.b64decode(data_b64).decode('utf-8')
        developer_notification = json.loads(data_json)
        
        print(f"📬 Google Notification received: messageId={message_id}")
        
        # Validar con Pydantic
        try:
            validated_notification = GoogleDeveloperNotification(**developer_notification)
        except Exception as validation_error:
            print(f"Validation error: {validation_error}")
            return resp(400, {"message": "Invalid DeveloperNotification format", "detail": str(validation_error)})
        
        # Procesar según tipo de notificación
        if validated_notification.testNotification:
            print(f"✅ Google Test Notification: version={validated_notification.testNotification.get('version')}")
            return resp(200, {"message": "Test notification acknowledged", "messageId": message_id})
        
        # Notificación de suscripción
        if validated_notification.subscriptionNotification:
            sub_notif = validated_notification.subscriptionNotification
            notification_type = sub_notif.notificationType
            purchase_token = sub_notif.purchaseToken
            product_id_google = sub_notif.subscriptionId
            package_name = validated_notification.packageName
            
            print(f"Subscription notification: type={notification_type}, product={product_id_google}")
            
            # Mapear producto
            product = _get_product_by_google_id(product_id_google)
            if not product:
                return resp(404, {
                    "message": f"Product not found for google_product_id: {product_id_google}",
                    "notification_type": notification_type
                })
            
            # Verificar purchase token con Google API
            purchase_data = _verify_google_purchase_token(package_name, product_id_google, purchase_token)
            if not purchase_data:
                return resp(400, {"message": "Failed to verify purchase token with Google Play API"})
            
            # Obtener user_id (Google no provee identificador directo en notificaciones)
            # Opción 1: Buscar en access existente por purchase_token
            # Opción 2: Tu app debe enviar el user_id/cognito_sub cuando hace la compra inicial
            #           y guardarlo en una tabla de mapeo purchase_token → user_id
            
            user_id = None
            
            # Para PURCHASED, necesitas identificar al usuario
            if notification_type == GOOGLE_SUBSCRIPTION_PURCHASED:
                # TODO: Implementar lógica para obtener user_id
                # Opción: Tabla purchase_tokens (purchase_token, user_id, created_at)
                # Tu app Android debe llamar a tu API después de comprar para registrar el token
                
                # Por ahora, devolvemos error indicando que falta implementar
                return resp(400, {
                    "message": "Cannot determine user_id for SUBSCRIPTION_PURCHASED",
                    "hint": "Implement purchase_token → user_id mapping. App should call your API after purchase."
                })
            
            # Para renovaciones/expiración, buscar user existente
            if notification_type in [GOOGLE_SUBSCRIPTION_RENEWED, GOOGLE_SUBSCRIPTION_EXPIRED, 
                                     GOOGLE_SUBSCRIPTION_REVOKED, GOOGLE_SUBSCRIPTION_RECOVERED]:
                existing_access = fetch_one(
                    "SELECT user_id FROM access WHERE original_transaction_id = %s LIMIT 1;",
                    (purchase_token,)
                )
                user_id = existing_access['user_id'] if existing_access else None
            
            # Procesar según tipo
            result = None
            
            if notification_type == GOOGLE_SUBSCRIPTION_PURCHASED:
                result = _handle_google_subscription_purchased(
                    sub_notif.dict(), purchase_data, product, user_id
                )
            
            elif notification_type in [GOOGLE_SUBSCRIPTION_RENEWED, GOOGLE_SUBSCRIPTION_RECOVERED]:
                result = _handle_google_subscription_renewed(
                    sub_notif.dict(), purchase_data, product
                )
            
            elif notification_type == GOOGLE_SUBSCRIPTION_EXPIRED:
                result = _handle_google_subscription_expired(sub_notif.dict())
            
            elif notification_type in [GOOGLE_SUBSCRIPTION_REVOKED, GOOGLE_SUBSCRIPTION_CANCELED]:
                result = _handle_google_subscription_revoked(sub_notif.dict())
            
            else:
                print(f"⚠️ Unhandled Google notification type: {notification_type}")
                return resp(200, {
                    "message": f"Notification type {notification_type} acknowledged but not processed",
                    "messageId": message_id
                })
            
            return resp(200, {
                "message": f"Google notification type {notification_type} processed successfully",
                "messageId": message_id,
                "purchaseToken": purchase_token[:20] + "...",
                "product": product['product_name'],
                "result": result
            })
        
        # Notificación de producto único (no implementado aún)
        if validated_notification.oneTimeProductNotification:
            print("⚠️ One-time product notifications not implemented yet")
            return resp(200, {"message": "One-time product notification acknowledged", "messageId": message_id})
        
        return resp(400, {"message": "Unknown notification type"})
    
    except Exception as e:
        print(f"Error processing Google notification: {e}")
        import traceback
        traceback.print_exc()
        return resp(500, {"message": "Internal server error", "detail": str(e)})


# ---------- PURCHASE TOKEN MAPPING (Google Play) ----------
@route("POST", r"/purchase-tokens")
def register_purchase_token(event, qs, params):
    """
    Registra un purchase_token de Google Play con el user_id.
    
    La app Android debe llamar este endpoint INMEDIATAMENTE después
    de una compra exitosa para mapear el token con el usuario.
    
    Esto es necesario porque las notificaciones de Google Play solo
    incluyen el purchase_token, no el user_id.
    
    Body:
        purchase_token (str): Token único de la compra de Google Play
        cognito_sub (str): Cognito user sub del comprador
        platform (str, optional): "google" (default)
        product_id (str, optional): google_product_id para referencia
    
    Returns:
        201: Purchase token registrado exitosamente
        400: Parámetros faltantes
        404: Usuario no encontrado
        500: Error de base de datos
    """
    try:
        body = parse_body(event)
        
        purchase_token = body.get('purchase_token')
        cognito_sub = body.get('cognito_sub')
        platform = body.get('platform', 'google')
        product_id_google = body.get('product_id')
        
        if not all([purchase_token, cognito_sub]):
            return resp(400, {"message": "purchase_token and cognito_sub are required"})
        
        # Obtener user_id desde cognito_sub
        user = fetch_one(
            'SELECT user_id, username FROM public."user" WHERE cognito_sub = %s;',
            (cognito_sub,)
        )
        
        if not user:
            return resp(404, {"message": f"User not found with cognito_sub: {cognito_sub}"})
        
        user_id = user['user_id']
        
        # Insertar o actualizar mapeo
        execute(
            """
            INSERT INTO purchase_token_mapping 
                (purchase_token, user_id, platform, product_id_google, created_at, updated_at)
            VALUES (%s, %s, %s, %s, NOW(), NOW())
            ON CONFLICT (purchase_token) 
            DO UPDATE SET 
                user_id = EXCLUDED.user_id,
                platform = EXCLUDED.platform,
                product_id_google = EXCLUDED.product_id_google,
                updated_at = NOW();
            """,
            (purchase_token, user_id, platform, product_id_google)
        )
        
        print(f"✅ Registered purchase_token mapping: {purchase_token[:30]}... → user_id={user_id} ({user['username']})")
        
        return resp(201, {
            "message": "Purchase token registered successfully",
            "purchase_token": purchase_token[:20] + "..." if len(purchase_token) > 20 else purchase_token,
            "user_id": user_id,
            "username": user['username'],
            "platform": platform,
            "product_id": product_id_google
        })
    
    except Exception as e:
        print(f"❌ Error registering purchase token: {e}")
        import traceback
        traceback.print_exc()
        return resp(500, {"message": "Internal server error", "detail": str(e)})


@route("GET", r"/purchase-tokens/(?P<purchase_token>[^/]+)")
def get_purchase_token_mapping(event, qs, params):
    """
    Consulta el mapeo de un purchase_token específico.
    
    Path:
        purchase_token (str): Token de compra de Google Play
    
    Returns:
        200: Mapeo encontrado
        404: Token no encontrado
    """
    try:
        purchase_token = params.get('purchase_token')
        
        if not purchase_token:
            return resp(400, {"message": "purchase_token is required"})
        
        mapping = fetch_one(
            """
            SELECT 
                ptm.purchase_token,
                ptm.user_id,
                ptm.platform,
                ptm.product_id_google,
                ptm.created_at,
                ptm.updated_at,
                u.username,
                u.email
            FROM purchase_token_mapping ptm
            LEFT JOIN "user" u ON ptm.user_id = u.user_id
            WHERE ptm.purchase_token = %s;
            """,
            (purchase_token,)
        )
        
        if not mapping:
            return resp(404, {"message": f"Purchase token not found: {purchase_token[:20]}..."})
        
        return resp(200, {
            "purchase_token": mapping['purchase_token'][:20] + "..." if len(mapping['purchase_token']) > 20 else mapping['purchase_token'],
            "user_id": mapping['user_id'],
            "username": mapping['username'],
            "email": mapping['email'],
            "platform": mapping['platform'],
            "product_id": mapping['product_id_google'],
            "created_at": mapping['created_at'].isoformat() if mapping['created_at'] else None,
            "updated_at": mapping['updated_at'].isoformat() if mapping['updated_at'] else None
        })
    
    except Exception as e:
        print(f"❌ Error retrieving purchase token mapping: {e}")
        return resp(500, {"message": "Internal server error", "detail": str(e)})


# ---------- Despachador ----------
def dispatch(method, path):
    for m, pattern, func in ROUTES:
        if m == method:
            mobj = pattern.match(path)
            if mobj:
                return func, mobj.groupdict()
    return None, {}

import logging

def handler(event, context):
    http = event.get("requestContext", {}).get("http", {})
    method = http.get("method", "GET").upper()
    path = event.get("rawPath", "") or ""
    qs = event.get("queryStringParameters") or {}
    if path.startswith("/dev"):
        path = path.replace("/dev", "", 1)

    try:
        func, params = dispatch(method, path)
        if func:
            return func(event, qs, params)
        return resp(404, {"message": "Ruta no encontrada"})
    except Exception as e:
        logging.exception("Unhandled exception in handler")
        return resp(500, {"message": "Error interno", "detail": str(e)})
