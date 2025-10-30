
from utils import parse_body, resp
from db import fetch_all, fetch_one, execute, execute_returning, _get_conn

def handler(event, context):
    http = event.get("requestContext", {}).get("http", {})
    method = http.get("method", "GET")
    #method = "GET"
    path = event.get("rawPath", "")
    path_params = event.get("pathParameters") or {}
    qs = event.get("queryStringParameters") or {}
    if path.startswith("/dev"):
        path = path.replace("/dev", "")
    print(path)
    try:
        # -------- USERS --------
        if path == "/users" and method == "GET":
            limit = int(qs.get("limit", "50"))
            rows = fetch_all(
"""
                SELECT user_id, cognito_sub, nickname, name, last_name, avatar_url, sex, phone, email, created_at, updated_at
                FROM public."user"
                ORDER BY user_id DESC
                LIMIT %s;
            """
, (limit,))
            return resp(200, {"items": rows})

        if path == "/users" and method == "POST":
            data = parse_body(event)
            required = ["cognito_sub", "email"]
            if any(not data.get(k) for k in required):
                return resp(400, {"message": "cognito_sub y email son obligatorios"})
            row = execute_returning(
"""
                INSERT INTO public."user" (cognito_sub, nickname, name, last_name, phone, email, avatar_url, sex)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING user_id, cognito_sub, nickname, name, last_name, phone, email, avatar_url, sex, created_at, updated_at;
            """
, (
                data["cognito_sub"].strip(),
                data.get("nickname"),
                data.get("name"),
                data.get("last_name"),
                data.get("phone"),
                data["email"].strip(),
                data.get("avatar_url"),
                data.get("sex"),
            ))
            return resp(201, row)

        if path_params.get("id") and path.startswith("/users/") and method == "GET":
            row = fetch_one(
"""
                SELECT user_id, cognito_sub, nickname, name, last_name, phone, email, avatar_url, sex, created_at, updated_at
                FROM public."user" WHERE cognito_sub = %s;
            """
, (str(path_params["id"]),))


            if not row:
                return resp(404, {"message": "User no encontrado"})
            user_id = row.get("user_id")
            row_t = fetch_one(
"""
                SELECT 1
                FROM public."trader" WHERE user_id = %s;
            """
, (int(user_id),))
            if row_t:
                row["is_trader"] = True
            else:
                row["is_trader"] = False
            return resp(200, row)

        if path_params.get("id") and path.startswith("/users/") and method == "PUT":
            data = parse_body(event)
            # Campos actualizables
            fields = {k: data.get(k) for k in ["nickname", "name", "last_name", "phone", "sex"] if k in data}
            if "email" in data:  # si permites cambiar email
                fields["email"] = data["email"]
            if "avatar_url" in data:  # si permites cambiar avatar_url
                fields["avatar_url"] = data["avatar_url"]
            if not fields:
                return resp(400, {"message": "Nada que actualizar"})
            # Build dinámico
            sets, params = [], []
            for i, (k, v) in enumerate(fields.items(), start=1):
                sets.append(f'"{k}" = %s')
                params.append(v)
            params.append(str(path_params["id"]))
            sql = f'UPDATE public."user" SET {", ".join(sets)} WHERE cognito_sub = %s RETURNING user_id, cognito_sub, nickname, name, last_name, phone, email, created_at, updated_at;'
            row = execute_returning(sql, params)
            if not row:
                return resp(404, {"message": "User no encontrado"})
            return resp(200, row)

        if path_params.get("id") and path.startswith("/users/") and method == "DELETE":
            row = execute_returning(
                'DELETE FROM public."user" WHERE cognito_sub = %s RETURNING cognito_sub;',
                (str(path_params["id"]),)
            )
            if not row:
                return resp(404, {"message": "User no encontrado"})
            return resp(204, {"message": "User eliminado"})

        # -------- TRADE UPDATES --------
        if path == "/trade-updates" and method == "GET":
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
                """
, (int(trade_id), limit))
            else:
                rows = fetch_all(
"""
                    SELECT trade_update_id, trade_id, message, created_at
                    FROM public.trade_update
                    ORDER BY trade_update_id DESC
                    LIMIT %s;
                """
, (limit,))
            return resp(200, {"items": rows})

        if path == "/trade-updates" and method == "POST":
            data = parse_body(event)
            if not data.get("trade_id"):
                return resp(400, {"message": "trade_id es obligatorio"})
            row = execute_returning(
"""
                INSERT INTO public.trade_update (trade_id, message)
                VALUES (%s, %s)
                RETURNING trade_update_id, trade_id, message, created_at;
            """
, (int(data["trade_id"]), data.get("message")))
            return resp(201, row)

        if path_params.get("id") and path.startswith("/trade-updates/") and method == "GET":
            row = fetch_one(
"""
                SELECT trade_update_id, trade_id, message, created_at
                FROM public.trade_update WHERE trade_update_id = %s;
            """
, (int(path_params["id"]),))
            if not row:
                return resp(404, {"message": "Trade update no encontrado"})
            return resp(200, row)

        if path_params.get("id") and path.startswith("/trade-updates/") and method == "PUT":
            data = parse_body(event)
            fields = {k: data.get(k) for k in ["message", "trade_id"] if k in data}
            if not fields:
                return resp(400, {"message": "Nada que actualizar"})
            sets, params = [], []
            for i, (k, v) in enumerate(fields.items(), start=1):
                sets.append(f'{k} = %s')
                params.append(int(v) if k == "trade_id" else v)
            params.append(int(path_params["id"]))
            sql = f'UPDATE public.trade_update SET {", ".join(sets)} WHERE trade_update_id = %s RETURNING trade_update_id, trade_id, message, created_at;'
            row = execute_returning(sql, params)
            if not row:
                return resp(404, {"message": "Trade update no encontrado"})
            return resp(200, row)

        if path_params.get("id") and path.startswith("/trade-updates/") and method == "DELETE":
            row = execute_returning(
                "DELETE FROM public.trade_update WHERE trade_update_id = %s RETURNING trade_update_id;",
                (int(path_params["id"]),)
            )
            if not row:
                return resp(404, {"message": "Trade update no encontrado"})
            return resp(204, {})
        # -------- TRADE --------
        if path == "/trade" and method == "GET":
            # Filtros opcionales + paginita básica
            limit = int(qs.get("limit", "50"))
            after_id = qs.get("after_id")  # paginación simple
            filters = []
            params = []

            for key in ("channel_id", "trade_type_id", "product_id", "asset_id"):
                if qs.get(key) is not None:
                    filters.append(f"{key} = %s")
                    params.append(int(qs[key]))

            if after_id:
                filters.append("trade_id > %s")
                params.append(int(after_id))

            where = (" WHERE " + " AND ".join(filters)) if filters else ""
            sql = f"""
                SELECT
                    trade_id, channel_id, trade_type_id, product_id,
                    action, confidence, stake, description,
                    entry_price, stop_loss, created_at, updated_at, asset_id
                FROM public.trade
                {where}
                ORDER BY trade_id DESC
                LIMIT %s;
            """
            params.append(limit)
            rows = fetch_all(sql, tuple(params))
            return resp(200, {"items": rows})

        if path == "/trade" and method == "POST":
            # Crea el trade y N trade_details en una sola transacción
            from db import _get_conn
            import psycopg2.extras

            data = parse_body(event)

            trade_sql = """
                INSERT INTO public.trade (
                    channel_id, trade_type_id, product_id,
                    action, confidence, stake, description,
                    entry_price, stop_loss, asset_id
                ) VALUES (
                    %s, %s, %s,
                    %s, %s, %s, %s,
                    %s, %s, %s
                )
                RETURNING
                    trade_id, channel_id, trade_type_id, product_id,
                    action, confidence, stake, description,
                    entry_price, stop_loss, created_at, updated_at, asset_id;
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
            )

            details = data.get("details") or []

            conn = _get_conn()
            prev_autocommit = conn.autocommit
            conn.autocommit = False
            try:
                with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                    # 1) Insert del trade
                    cur.execute(trade_sql, trade_params)
                    trade_row = cur.fetchone()  # <- ahora es dict
                    trade_id = trade_row["trade_id"]

                    # 2) Insert de los trade_details (si vienen)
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
                            created_details.append(cur.fetchone())  # dict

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

        if path_params.get("id") and path.startswith("/trade/") and method == "GET":
            row = fetch_one(
                """
                SELECT
                    trade_id, channel_id, trade_type_id, product_id,
                    action, confidence, stake, description,
                    entry_price, stop_loss, created_at, updated_at, asset_id
                FROM public.trade WHERE trade_id = %s;
                """,
                (int(path_params["id"]),)
            )
            if not row:
                return resp(404, {"message": "Trade no encontrado"})
            return resp(200, row)

        if path_params.get("id") and path.startswith("/trade/") and method == "PUT":
            data = parse_body(event)
            # Campos actualizables (no permitimos cambiar PK)
            updatable = [
                "channel_id", "trade_type_id", "product_id",
                "action", "confidence", "stake", "description",
                "entry_price", "stop_loss", "asset_id"
            ]
            fields = {k: data.get(k) for k in updatable if k in data}
            if not fields:
                return resp(400, {"message": "Nada que actualizar"})

            sets = []
            params = []
            for k, v in fields.items():
                sets.append(f"{k} = %s")
                if k in ("channel_id", "trade_type_id", "product_id", "confidence", "stake", "asset_id"):
                    params.append(int(v) if v is not None else None)
                elif k in ("entry_price", "stop_loss"):
                    params.append(str(v) if v is not None else None)
                else:
                    params.append(v)

            # actualiza updated_at con trigger; si quieres, aquí podrías setearlo manual también
            params.append(int(path_params["id"]))
            sql = f"""
                UPDATE public.trade
                   SET {", ".join(sets)}, updated_at = CURRENT_TIMESTAMP
                 WHERE trade_id = %s
                RETURNING
                    trade_id, channel_id, trade_type_id, product_id,
                    action, confidence, stake, description,
                    entry_price, stop_loss, created_at, updated_at, asset_id;
            """
            row = execute_returning(sql, tuple(params))
            if not row:
                return resp(404, {"message": "Trade no encontrado"})
            return resp(200, row)

        if path_params.get("id") and path.startswith("/trade/") and method == "DELETE":
            row = execute_returning(
                "DELETE FROM public.trade WHERE trade_id = %s RETURNING trade_id;",
                (int(path_params["id"]),)
            )
            if not row:
                return resp(404, {"message": "Trade no encontrado"})
            return resp(204, {})

        if path_params.get("id") and path.startswith("/channel-trades/") and method == "GET":
            row = fetch_all(
                """
                SELECT
                    trade_id, channel_id, trade_type_id, product_id,
                    action, confidence, stake, description,
                    entry_price, stop_loss, created_at, updated_at, asset_id
                FROM public.trade WHERE channel_id = %s;
                """,
                (int(path_params["id"]),)
            )
            if not row:
                return resp(404, {"message": "Trade no encontrado"})
            return resp(200, row)
        return resp(404, {"message": "Ruta no encontrada"})
    except Exception as e:
        return resp(500, {"message": "Error interno", "detail": str(e)})
