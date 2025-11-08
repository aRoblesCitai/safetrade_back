import re
import os
import json
import boto3
from decimal import Decimal
from utils import parse_body, resp
from db import fetch_all, fetch_one, execute, execute_returning, _get_conn

# ---------- WebSocket helper ----------
def _notify_websocket_subscribers(channel_id, payload):
    """
    Notifica a todos los usuarios suscritos a un canal via WebSocket.
    
    Args:
        channel_id: El ID del canal
        payload: El objeto a enviar (se serializará a JSON)
    """
    try:
        ws_endpoint = os.environ.get("WEBSOCKET_API_ENDPOINT")
        if not ws_endpoint:
            print("WEBSOCKET_API_ENDPOINT no configurado, saltando notificación WS")
            return
        
        # Obtener conexiones activas suscritas a este canal
        conn = _get_conn()
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT connection_id 
                FROM ws_connections 
                WHERE channel_id = %s 
                AND last_ping > NOW() - INTERVAL '2 hours'
                """,
                (channel_id,)
            )
            connections = [row[0] for row in cur.fetchall()]
        
        if not connections:
            print(f"No hay conexiones activas para channel_id={channel_id}")
            return
        
        # Serializar payload (manejar Decimal y datetime)
        def _default_serializer(obj):
            if isinstance(obj, Decimal):
                return float(obj)
            if hasattr(obj, 'isoformat'):
                return obj.isoformat()
            raise TypeError(f"Object of type {type(obj)} is not JSON serializable")
        
        message = json.dumps(payload, default=_default_serializer).encode('utf-8')
        
        # Construir endpoint correcto para API Gateway Management API
        # Formato: https://{api-id}.execute-api.{region}.amazonaws.com/{stage}
        ws_api_id = ws_endpoint.split('.')[0].replace('wss://', '').replace('https://', '')
        region = os.environ.get('AWS_REGION', 'us-east-1')
        mgmt_endpoint = f'https://{ws_api_id}.execute-api.{region}.amazonaws.com/$default'
        
        print(f"WebSocket Management API endpoint: {mgmt_endpoint}")
        
        # Enviar a cada conexión con timeout más largo para VPC
        import botocore.config
        apigw_mgmt = boto3.client(
            'apigatewaymanagementapi',
            endpoint_url=mgmt_endpoint,
            config=botocore.config.Config(
                connect_timeout=10,
                read_timeout=10,
                retries={'max_attempts': 2}
            )
        )
        
        stale_connections = []
        for conn_id in connections:
            try:
                apigw_mgmt.post_to_connection(ConnectionId=conn_id, Data=message)
                print(f"Mensaje enviado a connection_id={conn_id}")
            except apigw_mgmt.exceptions.GoneException:
                print(f"Conexión {conn_id} cerrada, marcando para limpieza")
                stale_connections.append(conn_id)
            except Exception as e:
                print(f"Error enviando a {conn_id}: {e}")
        
        # Limpiar conexiones cerradas
        if stale_connections:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM ws_connections WHERE connection_id = ANY(%s)",
                    (stale_connections,)
                )
            conn.commit()
    except Exception as e:
        # No fallar la petición si las notificaciones WebSocket fallan
        print(f"Error en notificación WebSocket (no crítico): {e}")
        import traceback
        traceback.print_exc()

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
        SELECT user_id, cognito_sub, nickname, name, last_name, avatar_url, sex, phone, email, created_at, updated_at
        FROM public."user"
        ORDER BY user_id DESC
        LIMIT %s;
        """,
        (limit,),
    )
    return resp(200, {"items": rows})

@route("POST", r"/users")
def create_user(event, qs, params):
    data = parse_body(event)
    required = ["cognito_sub", "email"]
    if any(not data.get(k) for k in required):
        return resp(400, {"message": "cognito_sub y email son obligatorios"})
    row = execute_returning(
        """
        INSERT INTO public."user" (cognito_sub, nickname, name, last_name, phone, email, avatar_url, sex)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING user_id, cognito_sub, nickname, name, last_name, phone, email, avatar_url, sex, created_at, updated_at;
        """,
        (
            data["cognito_sub"].strip(),
            data.get("nickname"),
            data.get("name"),
            data.get("last_name"),
            data.get("phone"),
            data["email"].strip(),
            data.get("avatar_url"),
            data.get("sex"),
        ),
    )
    return resp(201, row)

@route("GET", r"/users/(?P<id>[^/]+)")
def get_user(event, qs, params):
    row = fetch_one(
        """
        SELECT user_id, cognito_sub, nickname, name, last_name, phone, email, avatar_url, sex, created_at, updated_at
        FROM public."user" WHERE cognito_sub = %s;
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
    data = parse_body(event)
    fields = {k: data.get(k) for k in ["nickname", "name", "last_name", "phone", "sex"] if k in data and data.get(k) is not None}
    if "email" in data:
        fields["email"] = data["email"]
    if "avatar_url" in data:
        fields["avatar_url"] = data["avatar_url"]
    if "country_id" in data:
        fields["country_id"] = int(data["country_id"]) if data["country_id"] is not None else None
    if not fields:
        return resp(400, {"message": "Nada que actualizar"})
    sets, p = [], []
    for k, v in fields.items():
        sets.append(f'"{k}" = %s')
        p.append(v)
    p.append(str(params["id"]))
    sql = f'''UPDATE public."user" SET {", ".join(sets)} WHERE cognito_sub = %s
              RETURNING user_id, cognito_sub, nickname, name, last_name, phone, email, avatar_url, sex, country_id, created_at, updated_at;'''
    row = execute_returning(sql, p)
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
    Retrieve a paginated list of trades with optional filtering.

    Args:
        event: The event object containing request information
        qs (dict): Query string parameters containing filter criteria and pagination options
        params: Additional parameters (unused in this function)

    Query Parameters:
        limit (str, optional): Maximum number of trades to return. Defaults to "50"
        after_id (str, optional): Trade ID for cursor-based pagination. Returns trades with ID greater than this value
        channel_id (str, optional): Filter trades by channel ID
        trade_type_id (str, optional): Filter trades by trade type ID  
        product_id (str, optional): Filter trades by product ID
        asset_id (str, optional): Filter trades by asset ID

    Returns:
        dict: HTTP response with status 200 and body containing:
            - items (list): List of trade records with fields:
                trade_id, channel_id, trade_type_id, product_id, action,
                confidence, stake, description, entry_price, stop_loss,
                created_at, updated_at, asset_id

    Notes:
        - Results are ordered by trade_id in descending order (newest first)
        - Uses cursor-based pagination with after_id for efficient large dataset traversal
        - All filter parameters are cast to integers for SQL safety
    """
    limit = int(qs.get("limit", "50"))
    after_id = qs.get("after_id")
    filters, p = [], []
    for key in ("channel_id", "trade_type_id", "product_id", "asset_id", "status_id"):
        if qs.get(key) is not None:
            filters.append(f"{key} = %s")
            p.append(int(qs[key]))
    if after_id:
        filters.append("trade_id > %s")
        p.append(int(after_id))
    where = (" WHERE " + " AND ".join(filters)) if filters else ""
    sql = f"""
        SELECT trade_id, channel_id, trade_type_id, product_id,
               action, confidence, stake, description,
               entry_price, stop_loss, created_at, updated_at, asset_id, status_id
        FROM public.trade
        {where}
        ORDER BY trade_id DESC
        LIMIT %s;
    """
    p.append(limit)
    rows = fetch_all(sql, tuple(p))
    return resp(200, {"items": rows})

@route("POST", r"/trade")
def create_trade(event, qs, params):
    from db import _get_conn
    import psycopg2.extras
    data = parse_body(event)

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
        int(data["channel_id"]) if data.get("channel_id") is not None else None,
        int(data["trade_type_id"]) if data.get("trade_type_id") is not None else None,
        int(data["product_id"]) if data.get("product_id") is not None else None,
        data.get("action"),
        int(data["confidence"]) if data.get("confidence") is not None else None,
        int(data["stake"]) if data.get("stake") is not None else None,
        data.get("description"),
        str(data["entry_price"]) if data.get("entry_price") is not None else None,
        str(data["stop_loss"]) if data.get("stop_loss") is not None else None,
        int(data["asset_id"]) if data.get("asset_id") is not None else None,
        int(data["status_id"]) if data.get("status_id") is not None else 4,
    )
    details = data.get("details") or []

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
                    status_id = int(d["status_id"]) if d.get("status_id") is not None else None
                    tp = str(d["take_profit"]) if d.get("take_profit") is not None else None
                    cur.execute(det_sql, (trade_id, status_id, tp))
                    created_details.append(cur.fetchone())
        conn.commit()
    except Exception as e:
        conn.rollback()
        msg = str(e)
        if "foreign key" in msg.lower():
            return resp(409, {"message": "Violación de llave foránea al crear trade o trade_details", "detail": msg})
        return resp(500, {"message": "Error al crear trade", "detail": msg})
    finally:
        conn.autocommit = prev_autocommit

    # Notificar a usuarios suscritos via WebSocket
    # DESHABILITADO: Causa timeout en VPC - considerar usar SNS/SQS para notificaciones asíncronas
    # channel_id = trade_row.get("channel_id")
    # if channel_id:
    #     _notify_websocket_subscribers(channel_id, {
    #         "type": "new_trade",
    #         "trade": trade_row,
    #         "details": created_details
    #     })

    return resp(201, {"trade": trade_row, "details": created_details})

@route("GET", r"/trade/(?P<id>\d+)")
def get_trade(event, qs, params):
    trade_id = int(params["id"])
    row = fetch_one(
        """
        SELECT trade_id, channel_id, trade_type_id, product_id,
               action, confidence, stake, description,
               entry_price, stop_loss, created_at, updated_at, asset_id, status_id
        FROM public.trade
        WHERE trade_id = %s;
        """,
        (trade_id,),
    )
    if not row:
        return resp(404, {"message": "Trade no encontrado"})
    details = fetch_all(
        """
        SELECT trade_details_id, trade_id, status_id, take_profit, created_at, updated_at
        FROM public.trade_details
        WHERE trade_id = %s
        ORDER BY trade_details_id ASC;
        """,
        (trade_id,),
    )
    row["details"] = details
    return resp(200, row)

@route("PUT", r"/trade/(?P<id>\d+)")
def update_trade(event, qs, params):
    data = parse_body(event)
    updatable = [
        "channel_id", "trade_type_id", "product_id",
        "action", "confidence", "stake", "description",
        "entry_price", "stop_loss", "asset_id"
    ]
    fields = {k: data.get(k) for k in updatable if k in data}
    if not fields:
        return resp(400, {"message": "Nada que actualizar"})
    sets, p = [], []
    for k, v in fields.items():
        sets.append(f"{k} = %s")
        if k in ("channel_id", "trade_type_id", "product_id", "confidence", "stake", "asset_id"):
            p.append(int(v) if v is not None else None)
        elif k in ("entry_price", "stop_loss"):
            p.append(str(v) if v is not None else None)
        else:
            p.append(v)
    p.append(int(params["id"]))
    sql = f"""
        UPDATE public.trade
           SET {", ".join(sets)}
         WHERE trade_id = %s
        RETURNING trade_id, channel_id, trade_type_id, product_id,
                  action, confidence, stake, description,
                  entry_price, stop_loss, created_at, updated_at, asset_id;
    """
    row = execute_returning(sql, tuple(p))
    if not row:
        return resp(404, {"message": "Trade no encontrado"})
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

@route("GET", r"/trade-channel/(?P<id>\d+)")
def get_trade_by_channel(event, qs, params):
    row = fetch_all(
        """
        SELECT trade_id, channel_id, trade_type_id, product_id,
               action, confidence, stake, description,
               entry_price, stop_loss, created_at, updated_at, asset_id
        FROM public.trade WHERE channel_id = %s;
        """,
        (int(params["id"]),),
    )
    if not row:
        return resp(404, {"message": "Trade no encontrado"})
    return resp(200, row)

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
    Retrieve a paginated list of traders.
    
    Query Parameters:
        limit (str, optional): Maximum number of traders to return. Defaults to "50"
        user_id (str, optional): Filter by user_id
        trader_type_id (str, optional): Filter by trader_type_id
    """
    limit = int(qs.get("limit", "50"))
    filters, p = [], []
    
    if qs.get("user_id"):
        filters.append("user_id = %s")
        p.append(int(qs["user_id"]))
    if qs.get("trader_type_id"):
        filters.append("trader_type_id = %s")
        p.append(int(qs["trader_type_id"]))
    
    where = (" WHERE " + " AND ".join(filters)) if filters else ""
    sql = f"""
        SELECT trader_id, user_id, trader_type_id, created_at, updated_at
        FROM public."trader"
        {where}
        ORDER BY trader_id DESC
        LIMIT %s;
    """
    p.append(limit)
    rows = fetch_all(sql, tuple(p))
    return resp(200, {"items": rows})

@route("GET", r"/traders/(?P<id>\d+)")
def get_trader(event, qs, params):
    """Get a single trader by ID."""
    row = fetch_one(
        """
        SELECT trader_id, user_id, trader_type_id, created_at, updated_at
        FROM public."trader" WHERE trader_id = %s;
        """,
        (int(params["id"]),),
    )
    if not row:
        return resp(404, {"message": "Trader no encontrado"})
    return resp(200, row)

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
        SELECT channel_id, trader_id, is_premium, created_at, updated_at
        FROM public."channel" WHERE trader_id = %s;
        """,
        (int(params["id"]),),
    )
    if not row:
        return resp(404, {"message": "Channel no encontrado"})
    return resp(200, row)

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
