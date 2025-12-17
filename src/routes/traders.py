"""Trader endpoints for SafeTrade API."""
from db import fetch_all, execute_returning
from utils import resp, parse_body, validate_query_params
from schemas import TraderListQuery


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
        200: Paginated list of traders with pagination cursor
        400: Validation error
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
            (
                SELECT COUNT(*)
                FROM public."follower" f
                WHERE f.trader_id = T.trader_id AND f.is_active = true
            ) AS followers_count,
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


def update_trader(event, qs, params):
    """
    Update trader information.
    
    Path Parameters:
        id (int): The trader ID to update
    
    Body:
        user_id (int, optional): New user ID
        trader_type_id (int, optional): New trader type ID
    
    Returns:
        200: Trader updated successfully
        404: Trader not found
        400: No fields to update
    """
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
