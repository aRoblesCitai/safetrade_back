"""Combined trade-message endpoints for SafeTrade API."""
from db import fetch_all, fetch_one
from utils import resp, validate_query_params
from schemas import TradeMessageChannelQuery


def get_trade_message_by_channel(event, qs, params):
    """
    Get trades (with details/TPs) and messages for a specific channel with unified pagination.
    
    Returns combined and sorted list of trades and messages from a channel.
    """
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
    
    # Filtros opcionales para trades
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
            trade_filters.append("(t.created_at < %s OR (t.created_at = %s AND t.trade_id < %s))")
            trade_params.extend([after_timestamp, after_timestamp, after_numeric_id])
        else:
            trade_filters.append("t.created_at < %s")
            trade_params.append(after_timestamp)
    
    trade_where = " WHERE " + " AND ".join(trade_filters)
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
            tt_trader.name AS trader_type_name,
            (
                SELECT COUNT(*)
                FROM public."follower" f
                WHERE f.trader_id = tr.trader_id AND f.is_active = true
            ) AS followers_count"""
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
    
    # Obtener trade_details para cada trade
    trade_ids = [t['trade_id'] for t in trades[:limit]]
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
        
        for detail in details_rows:
            tid = detail['trade_id']
            if tid not in trade_details_map:
                trade_details_map[tid] = []
            trade_details_map[tid].append(dict(detail))
    
    # === OBTENER MENSAJES ===
    message_filters = ["channel_id = %s"]
    message_params = [channel_id]
    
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
    
    for idx, trade in enumerate(trades):
        if idx >= limit:
            break
        trade_item = dict(trade)
        trade_item['type'] = 'trade'
        trade_item['timestamp'] = trade_item['created_at']
        trade_item['id'] = f"trade:{trade_item['trade_id']}"
        trade_item['details'] = trade_details_map.get(trade_item['trade_id'], [])
        
        if include_trader_details:
            trade_item['trader'] = {
                'trader_id': trade_item.get('trader_id'),
                'fullname': trade_item.get('trader_fullname'),
                'nickname': trade_item.get('trader_nickname'),
                'avatar_url': trade_item.get('trader_avatar_url'),
                'trader_type': trade_item.get('trader_type_name'),
                'followers_count': trade_item.get('followers_count')
            }
            for key in ['trader_id', 'trader_fullname', 'trader_nickname', 'trader_avatar_url', 'followers_count']:
                trade_item.pop(key, None)
        
        combined_items.append(trade_item)
    
    for idx, message in enumerate(messages):
        if idx >= limit:
            break
        message_item = dict(message)
        message_item['type'] = 'message'
        message_item['timestamp'] = message_item['created_at']
        message_item['id'] = f"message:{message_item['message_id']}"
        combined_items.append(message_item)
    
    combined_items.sort(key=lambda x: (x['timestamp'], x['id']), reverse=True)
    
    has_more = len(combined_items) > limit
    final_items = combined_items[:limit]
    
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
