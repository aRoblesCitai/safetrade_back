"""Follower endpoints for SafeTrade API."""
from db import fetch_all, fetch_one, execute, execute_returning
from utils import resp, parse_body, validate_query_params
from schemas import FollowerParams, CursorPaginationParams


def follow_trader(event, qs, params):
    """Follow a trader."""
    body = parse_body(event)
    user_id = body.get("user_id")
    trader_id = body.get("trader_id")
    
    if not user_id or not trader_id:
        return resp(400, {"message": "user_id y trader_id son requeridos"})
    
    existing = fetch_one(
        "SELECT follower_id, is_active FROM follower WHERE user_id = %s AND trader_id = %s",
        (user_id, trader_id)
    )
    
    if existing:
        if existing['is_active']:
            return resp(409, {"message": "Ya estás siguiendo a este trader"})
        
        execute(
            "UPDATE follower SET is_active = true WHERE follower_id = %s",
            (existing['follower_id'],)
        )
        
        execute(
            "INSERT INTO follower_history (user_id, trader_id, action) VALUES (%s, %s, 'follow')",
            (user_id, trader_id)
        )
        
        return resp(200, {
            "message": "Ahora sigues a este trader nuevamente",
            "follower_id": existing['follower_id'],
            "action": "reactivated"
        })
    
    follower_id = execute_returning(
        "INSERT INTO follower (user_id, trader_id, is_active) VALUES (%s, %s, true) RETURNING follower_id",
        (user_id, trader_id)
    )
    
    if not follower_id:
        return resp(500, {"message": "Error al crear seguimiento"})
    
    execute(
        "INSERT INTO follower_history (user_id, trader_id, action) VALUES (%s, %s, 'follow')",
        (user_id, trader_id)
    )
    
    return resp(201, {
        "message": "Ahora sigues a este trader",
        "follower_id": follower_id['follower_id'],
        "action": "created"
    })


def unfollow_trader(event, qs, params):
    """Unfollow a trader."""
    body = parse_body(event)
    user_id = body.get("user_id")
    trader_id = body.get("trader_id")
    
    if not user_id or not trader_id:
        return resp(400, {"message": "user_id y trader_id son requeridos"})
    
    existing = fetch_one(
        "SELECT follower_id, is_active FROM follower WHERE user_id = %s AND trader_id = %s",
        (user_id, trader_id)
    )
    
    if not existing or not existing['is_active']:
        return resp(404, {"message": "No estás siguiendo a este trader"})
    
    execute(
        "UPDATE follower SET is_active = false WHERE follower_id = %s",
        (existing['follower_id'],)
    )
    
    execute(
        "INSERT INTO follower_history (user_id, trader_id, action) VALUES (%s, %s, 'unfollow')",
        (user_id, trader_id)
    )
    
    return resp(200, {
        "message": "Has dejado de seguir a este trader",
        "follower_id": existing['follower_id']
    })


def get_trader_followers(event, qs, params):
    """Get list of followers for a trader with cursor pagination."""
    trader_id = int(params["traderId"])
    
    validated_params, error = validate_query_params(qs, CursorPaginationParams)
    if error:
        return resp(400, error)
    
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
    
    filters = ["f.trader_id = %s", "f.is_active = true"]
    params_list = [trader_id]
    
    if after_timestamp:
        if after_numeric_id:
            filters.append("(f.created_at < %s OR (f.created_at = %s AND f.follower_id < %s))")
            params_list.extend([after_timestamp, after_timestamp, after_numeric_id])
        else:
            filters.append("f.created_at < %s")
            params_list.append(after_timestamp)
    
    where_clause = " WHERE " + " AND ".join(filters)
    fetch_limit = limit + 1
    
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


def get_user_following(event, qs, params):
    """Get list of traders that a user follows with cursor pagination."""
    user_id = int(params["userId"])
    
    validated_params, error = validate_query_params(qs, CursorPaginationParams)
    if error:
        return resp(400, error)
    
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
    
    filters = ["f.user_id = %s", "f.is_active = true"]
    params_list = [user_id]
    
    if after_timestamp:
        if after_numeric_id:
            filters.append("(f.created_at < %s OR (f.created_at = %s AND f.follower_id < %s))")
            params_list.extend([after_timestamp, after_timestamp, after_numeric_id])
        else:
            filters.append("f.created_at < %s")
            params_list.append(after_timestamp)
    
    where_clause = " WHERE " + " AND ".join(filters)
    fetch_limit = limit + 1
    
    sql = f"""
        SELECT
            f.follower_id,
            f.user_id,
            f.trader_id,
            f.created_at as followed_at,
            concat(u.name, ' ', u.last_name) AS trader_name,
            u.nickname as trader_nickname,
            tt.name as trader_type,
            t.description as trader_bio,
            (
                SELECT COUNT(*)
                FROM public."follower" f2
                WHERE f2.trader_id = f.trader_id AND f2.is_active = true
            ) AS followers_count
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


def check_follow_status(event, qs, params):
    """Check if a user is following a trader."""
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
