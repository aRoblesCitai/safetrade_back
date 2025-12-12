"""Read status endpoints for SafeTrade API."""
from db import fetch_all, fetch_one, execute
from utils import resp, validate_body, validate_query_params
from schemas import MarkReadRequest, UnreadCountsQuery


def mark_items_read(event, qs, params):
    """Mark trades or messages as read for a user."""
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
        found_ids = set(channel_map.keys())
        invalid_ids = [i for i in ids if i not in found_ids]

    updated = 0
    skipped = []
    for iid in ids:
        ch = channel_id if channel_id is not None else channel_map.get(iid)
        if channel_id is None and ch is None:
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
            print(f"Error marcando como leído {item_type}:{iid} -> {e}")
            skipped.append(iid)

    return resp(200, {"updated": updated, "skipped": skipped, "invalid_ids": invalid_ids})


def get_unread_counts(event, qs, params):
    """Get unread counts and IDs for trades and messages for a user within a channel."""
    channel_id = int(params["channelId"])
    validated_qs, error = validate_query_params(qs, UnreadCountsQuery)
    if error:
        return resp(400, error)
    user_id_int = validated_qs.user_id

    # Mensajes no leídos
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

    # Trades no leídos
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
