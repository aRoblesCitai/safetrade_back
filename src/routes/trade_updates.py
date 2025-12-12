"""Trade updates endpoints for SafeTrade API."""
from db import fetch_all, fetch_one, execute_returning
from utils import resp, parse_body


def list_trade_updates(event, qs, params):
    """List trade updates with optional filtering by trade_id."""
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


def create_trade_update(event, qs, params):
    """Create a new trade update."""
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


def get_trade_update(event, qs, params):
    """Get a single trade update by ID."""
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


def update_trade_update(event, qs, params):
    """Update a trade update."""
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


def delete_trade_update(event, qs, params):
    """Delete a trade update."""
    row = execute_returning(
        "DELETE FROM public.trade_update WHERE trade_update_id = %s RETURNING trade_update_id;",
        (int(params["id"]),),
    )
    if not row:
        return resp(404, {"message": "Trade update no encontrado"})
    return resp(204, {})
