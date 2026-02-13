"""Trade endpoints for SafeTrade API."""
from db import fetch_one, fetch_all, execute_returning, execute, _get_conn
from utils import resp, parse_body, validate_query_params, validate_body, compute_portfolio_impact
from schemas import TradeCreate, TradeUpdate, TradeListQuery, TakeProfit
from services.auth_service import get_user_id_from_token, verify_channel_ownership
from services.trade_service import get_enriched_trade
from services.notification_service import queue_trade_notification
import psycopg2.extras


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
        200: Paginated list of trades with details
        400: Validation error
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
    
    # Track if channel_id is specified
    channel_id_specified = False
    
    for key in ("channel_id", "trade_type_id", "product_id", "asset_id"):
        value = getattr(validated_params, key, None)
        if value is not None:
            trade_filters.append(f"t.{key} = %s")
            trade_params.append(value)
            if key == "channel_id":
                channel_id_specified = True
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
    else:
        # If no trader details needed but we need to filter by is_premium, join channel anyway
        if not channel_id_specified:
            trader_join = """
        LEFT JOIN public.channel ch ON t.channel_id = ch.channel_id"""

    # Add is_premium filter when channel_id is not specified
    if not channel_id_specified:
        trade_filters.append("(ch.is_premium = FALSE OR ch.is_premium IS NULL)")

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

    # Build items and pagination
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
                'trader_type': it.get('trader_type_name'),
                'followers_count': it.get('followers_count')
            }
            # Remove trader fields from root level
            for key in ['trader_id', 'trader_fullname', 'trader_nickname', 'trader_avatar_url', 'trader_type_name', 'followers_count']:
                it.pop(key, None)
        
        items.append(it)

    has_more = len(trades) > limit
    next_cursor = None
    if has_more and items:
        last = items[-1]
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


def create_trade(event, qs, params):
    """
    Create a new trade with optional take profit targets.
    Only the channel owner (trader) can create trades in their channel.
    
    Returns:
        201: Trade created successfully
        400: Validation error
        401: User not authenticated
        403: User does not own the channel
        409: Foreign key constraint violation
        500: Database error
    """
    # Extract user_id from Cognito token
    user_id = get_user_id_from_token(event)
    if not user_id:
        return resp(401, {"message": "Usuario no autenticado o no encontrado"})
    
    # Validate request body with Pydantic
    validated_data, error = validate_body(event, TradeCreate)
    if error:
        return resp(400, error)
    
    # Verify channel ownership
    if not verify_channel_ownership(validated_data.channel_id, user_id):
        return resp(403, {"message": "No tienes permiso para publicar en este canal"})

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

    # Notify subscribers via WebSocket
    channel_id = trade_row.get("channel_id")
    if channel_id:
        enriched_trade = get_enriched_trade(trade_id)
        
        queue_trade_notification(channel_id, {
            "type": "new_trade",
            "trade": enriched_trade if enriched_trade else {"trade": trade_row, "details": created_details}
        })

    return resp(201, {"trade": trade_row, "details": created_details})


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
    
    # Notify update via WebSocket with enriched data
    channel_id = row.get("channel_id")
    trade_id = row.get("trade_id")
    if channel_id and trade_id:
        enriched_trade = get_enriched_trade(trade_id)
        
        queue_trade_notification(channel_id, {
            "type": "trade_update",
            "trade": enriched_trade if enriched_trade else row
        })
    
    return resp(200, row)


def delete_trade(event, qs, params):
    """Delete a trade by ID."""
    row = execute_returning(
        "DELETE FROM public.trade WHERE trade_id = %s RETURNING trade_id;",
        (int(params["id"]),),
    )
    if not row:
        return resp(404, {"message": "Trade no encontrado"})
    return resp(204, {})


def close_trade(event, qs, params):
    """
    Close a trade manually by the trader.
    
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
    
    try:
        trade_id = int(params["id"])
    except (KeyError, ValueError) as e:
        return resp(400, {"message": "Invalid trade_id"})
    
    # Extract user_id from Cognito token
    user_id = get_user_id_from_token(event)
    if not user_id:
        return resp(401, {"message": "Usuario no autenticado o no encontrado"})
    
    
    # Parse optional body data
    try:
        body = parse_body(event)
        close_price = body.get("close_price") if body else None
        notes = body.get("notes", "Manually closed by trader") if body else "Manually closed by trader"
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
    
    # Fetch data needed for PnL calculation
    trade_state = fetch_one(
        """
        SELECT action, entry_price, reached_tp_count, last_evaluated_price, stake
        FROM trade
        WHERE trade_id = %s
        """,
        (trade_id,)
    )

    # Compute pnl_percent: if no TP reached, mark 0; else compute if close_price provided
    from decimal import Decimal
    pnl_percent = None
    try:
        reached_count = trade_state.get('reached_tp_count') if trade_state else 0
        action = str(trade_state.get('action')).upper() if trade_state and trade_state.get('action') else None
        entry = Decimal(str(trade_state.get('entry_price'))) if trade_state and trade_state.get('entry_price') is not None else None
        close = Decimal(str(close_price)) if close_price is not None else None
        
        # If close_price is provided, calculate PnL regardless of reached_tp_count
        if close is not None and action and entry and entry != 0:
            if action == 'BUY':
                pnl_percent = (close - entry) / entry * Decimal('100')
            elif action == 'SELL':
                pnl_percent = (entry - close) / entry * Decimal('100')
        elif reached_count == 0:
            # No TPs reached and no close_price provided
            pnl_percent = Decimal('0')
        else:
            # Prefer provided close_price; fall back to last_evaluated_price
            if close is None:
                lev = trade_state.get('last_evaluated_price')
                close = Decimal(str(lev)) if lev is not None else None
            if action and entry and close and entry != 0:
                if action == 'BUY':
                    pnl_percent = (close - entry) / entry * Decimal('100')
                elif action == 'SELL':
                    pnl_percent = (entry - close) / entry * Decimal('100')
    except Exception:
        pnl_percent = None

    # Fetch stake to compute portfolio_impact
    stake_percent = trade_state.get('stake') if trade_state else None
    
    # Compute portfolio impact (closed manually = status 5)
    portfolio_impact = compute_portfolio_impact(
        stake_percent=stake_percent,
        pnl_percent=pnl_percent,
        status_id=closed_status,  # 5 = CLOSED
        stop_loss_hit=False  # Manual close, not SL
    )
    print(f"   💼 Portfolio impact calculado: {portfolio_impact}%")

    # Update trade status to "Closed" and persist pnl_percent + portfolio_impact
    updated_trade = execute_returning(
        """
        UPDATE trade
        SET status_id = %s,
            pnl_percent = %s,
            portfolio_impact = %s
        WHERE trade_id = %s
        RETURNING trade_id, channel_id, trade_type_id, product_id,
                  action, confidence, stake, description,
                  entry_price, stop_loss, created_at, updated_at, asset_id, status_id,
                  pnl_percent, portfolio_impact;
        """,
        (
            closed_status,
            str(pnl_percent) if pnl_percent is not None else None,
            str(portfolio_impact) if portfolio_impact is not None else None,
            trade_id
        )
    )
    
    if not updated_trade:
        print(f"❌ Error: No se pudo actualizar el trade {trade_id}")
        return resp(500, {"message": "Failed to close trade"})
    
    print(f"✅ Trade {trade_id} actualizado a status {closed_status}")
    
    # Get enriched trade data
    enriched_trade = get_enriched_trade(trade_id)
    
    # Notify via WebSocket
    channel_id = updated_trade.get("channel_id")
    if channel_id:
        queue_trade_notification(channel_id, {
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
        "closed_at": updated_trade.get('updated_at').isoformat() if updated_trade.get('updated_at') else None,
        "portfolio_impact": str(portfolio_impact) if portfolio_impact is not None else None
    }
    
    return resp(200, response_data)

