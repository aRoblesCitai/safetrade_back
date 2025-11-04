import re
from utils import parse_body, resp
from db import fetch_all, fetch_one, execute, execute_returning, _get_conn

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
        """SELECT 1 FROM public."trader" WHERE user_id = %s;""",
        (int(user_id),),
    )
    row["is_trader"] = bool(row_t)
    return resp(200, row)

@route("PUT", r"/users/(?P<id>[^/]+)")
def update_user(event, qs, params):
    data = parse_body(event)
    fields = {k: data.get(k) for k in ["nickname", "name", "last_name", "phone", "sex"] if k in data and data.get(k) is not None}
    if "email" in data:
        fields["email"] = data["email"]
    if "avatar_url" in data:
        fields["avatar_url"] = data["avatar_url"]
    if not fields:
        return resp(400, {"message": "Nada que actualizar"})
    sets, p = [], []
    for k, v in fields.items():
        sets.append(f'"{k}" = %s')
        p.append(v)
    p.append(str(params["id"]))
    sql = f'''UPDATE public."user" SET {", ".join(sets)} WHERE cognito_sub = %s
              RETURNING user_id, cognito_sub, nickname, name, last_name, phone, email, created_at, updated_at;'''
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
