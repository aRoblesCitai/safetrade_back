import re
import os
import json
import boto3
from decimal import Decimal
from utils import parse_body, resp, validate_body, validate_query_params
from db import fetch_all, fetch_one, execute, execute_returning
from schemas import (
    UserCreate, UserUpdate,
    FollowerParams, CursorPaginationParams,
    TradeCreate, TradeUpdate, TradeListQuery, TraderListQuery, TakeProfit,
    MessageCreate,
    MarkReadRequest, UnreadCountsQuery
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

    fetch_limit = limit + 1
    trades_sql = f"""
        SELECT 
            t.trade_id, t.channel_id, t.trade_type_id, t.product_id, t.status_id,
            t.action, t.confidence, t.stake, t.description,
            t.entry_price, t.stop_loss, t.created_at, t.updated_at, t.asset_id,
            s.status_name, TT.name as trade_type_name,
            a.asset_display_name as asset_name,
            at.type_name AS asset_type_name
        FROM public.trade t
        LEFT JOIN public.status s ON t.status_id = s.status_id
        LEFT JOIN public.asset a ON t.asset_id = a.asset_id
        LEFT JOIN public.asset_type at ON a.asset_type_id = at.asset_type_id
        LEFT JOIN public.trade_type TT ON t.trade_type_id = TT.trade_type_id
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
    channel_id = int(params["id"])
    limit = min(int(qs.get("limit", "50")), 100)
    after_timestamp = qs.get("after_timestamp")
    after_id = qs.get("after_id")  # Format: "trade:123" or "message:456"
    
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
    
    # Filtros opcionales para trades
    for key in ("trade_type_id", "product_id", "asset_id"):
        if qs.get(key) is not None:
            trade_filters.append(f"t.{key} = %s")
            trade_params.append(int(qs[key]))
    
    if qs.get("action"):
        trade_filters.append("t.action = %s")
        trade_params.append(qs["action"].upper())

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
        if qs.get("status_id") is not None:
            trade_filters.append("t.status_id = %s")
            trade_params.append(int(qs["status_id"]))
    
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
    
    trades_sql = f"""
        SELECT 
            t.trade_id, t.channel_id, t.trade_type_id, t.product_id, t.status_id,
            t.action, t.confidence, t.stake, t.description,
            t.entry_price, t.stop_loss, t.created_at, t.updated_at, t.asset_id,
            s.status_name, TT.name as trade_type_name,
            a.asset_display_name as asset_name,
            at.type_name AS asset_type_name
        FROM public.trade t
        LEFT JOIN public.status s ON t.status_id = s.status_id
        LEFT JOIN public.asset a ON t.asset_id = a.asset_id
        LEFT JOIN public.asset_type at ON a.asset_type_id = at.asset_type_id
		LEFT JOIN public.trade_type TT ON t.trade_type_id = TT.trade_type_id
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
