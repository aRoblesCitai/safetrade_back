"""
Trade Qualification Event Consumer Lambda

Processes SQS events from trade evaluator:
- TP_REACHED: Updates trade_details and trade status
- SL_HIT: Closes trade and marks unreached TPs
- ENTRY_HIT: Transitions from NOT_STARTED to IN_PROGRESS

Ensures idempotency and invokes WebSocket notifications.
"""

import json
import os
import sys
from decimal import Decimal
from datetime import datetime
from typing import Dict, List, Any, Optional

from db import get_connection
from utils import compute_portfolio_impact

import boto3

# Initialize clients
lambda_client = boto3.client('lambda')
cloudwatch = boto3.client('cloudwatch')

# Feature flag
FEATURE_ENABLED = os.environ.get('FEATURE_TRADE_QUALIFICATION', 'false').lower() == 'true'
SAMPLE_RATE = float(os.environ.get('QUALIFICATION_SAMPLE_RATE', '1.0'))
WS_NOTIFIER_ARN = os.environ.get('WS_NOTIFIER_FUNCTION_ARN')

# Status constants
STATUS_WIN = 1
STATUS_LOSS = 2
STATUS_IN_PROGRESS = 3
STATUS_NOT_STARTED = 4
STATUS_CLOSED = 5
STATUS_TP_REACHED = 6
STATUS_TP_NOT_REACHED = 7


def handler(event, context):
    """
    Process batch of SQS messages containing trade qualification events.
    """
    if not FEATURE_ENABLED:
        # print("Trade qualification feature disabled")
        return {'statusCode': 200, 'body': 'Feature disabled'}
    
    records = event.get('Records', [])
    if not records:
        return {'statusCode': 200, 'body': 'No records'}
    
    print(f"Processing {len(records)} qualification events")
    
    stats = {
        'processed': 0,
        'tp_reached': 0,
        'sl_hit': 0,
        'entry_hit': 0,
        'errors': 0
    }
    
    conn = get_connection()
    
    try:
        for record in records:
            try:
                # print(f"DEBUG - Raw record body: {record['body']}")
                # print(f"DEBUG - Body type: {type(record['body'])}")
                message_body = json.loads(record['body'])
                # print(f"DEBUG - Parsed message_body: {message_body}")
                process_event(message_body, conn, stats)
                stats['processed'] += 1
            except Exception as e:
                print(f"Error processing event: {e}")
                import traceback
                traceback.print_exc()
                stats['errors'] += 1
                # Don't raise - process other messages
        
        # Publish metrics
        publish_metrics(stats)
        
        print(f"Batch complete: {stats}")
        return {'statusCode': 200, 'body': json.dumps(stats)}
        
    except Exception as e:
        print(f"Fatal error in handler: {e}")
        import traceback
        traceback.print_exc()
        raise


def process_event(event: Dict[str, Any], conn, stats: Dict):
    """
    Route event to appropriate handler based on event_type.
    """
    event_type = event.get('event_type')
    
    if event_type == 'tp_reached':
        handle_tp_reached(event, conn, stats)
    elif event_type == 'sl_hit':
        handle_sl_hit(event, conn, stats)
    elif event_type == 'entry_hit':
        handle_entry_hit(event, conn, stats)
    else:
        print(f"WARNING: Unknown event type: {event_type}")


def handle_tp_reached(event: Dict[str, Any], conn, stats: Dict):
    """
    Handle take profit reached event.
    
    Updates:
    - trade_details: status_id=6, reached_at, reached_price
    - trade: reached_tp_count++, last_evaluated_price
    - If all TPs reached: trade.status_id=1 (WIN)
    """
    trade_id = event['trade_id']
    tp_id = event['tp_id']
    price = Decimal(str(event['observed_price']))
    timestamp = event.get('timestamp')
    
    # print(f"TP reached: trade={trade_id}, tp={tp_id}, price={price}")
    
    # Start transaction
    cursor = conn.cursor()
    
    try:
        # Idempotency check
        cursor.execute(
            "SELECT status_id FROM trade_details WHERE trade_details_id = %s",
            (tp_id,)
        )
        tp = cursor.fetchone()
        
        if not tp:
            # print(f"TP {tp_id} not found, skipping")
            conn.rollback()
            cursor.close()
            return
        
        if tp[0] == STATUS_TP_REACHED:
            # print(f"TP {tp_id} already reached, skipping duplicate")
            conn.rollback()
            cursor.close()
            return
        
        # Update TP status
        cursor.execute("""
            UPDATE trade_details 
            SET status_id = %s, 
                reached_at = NOW(), 
                reached_price = %s,
                updated_at = NOW()
            WHERE trade_details_id = %s 
              AND status_id = %s
        """, (STATUS_TP_REACHED, price, tp_id, STATUS_TP_NOT_REACHED))
        
        if cursor.rowcount == 0:
            # print(f"TP {tp_id} was not in NOT_REACHED state, skipping")
            conn.rollback()
            cursor.close()
            return
        
        # Update trade
        cursor.execute("""
            UPDATE trade 
            SET reached_tp_count = reached_tp_count + 1,
                last_evaluated_price = %s,
                qualified_at = COALESCE(qualified_at, NOW()),
                updated_at = NOW()
            WHERE trade_id = %s
            RETURNING reached_tp_count
        """, (price, trade_id))
        
        result = cursor.fetchone()
        reached_count = result[0]
        
        # Check if all TPs reached
        cursor.execute("""
            SELECT COUNT(*) 
            FROM trade_details 
            WHERE trade_id = %s
        """, (trade_id,))
        
        total_count = cursor.fetchone()[0]
        
        new_status = STATUS_IN_PROGRESS
        previous_status = STATUS_IN_PROGRESS
        
        if reached_count == total_count:
            # All TPs reached - WIN
            # Compute PnL percentage at final TP using action + entry_price
            cursor.execute(
                "SELECT action, entry_price FROM trade WHERE trade_id = %s",
                (trade_id,)
            )
            tr = cursor.fetchone()
            pnl_percent = None
            if tr and tr[0] and tr[1]:
                action = str(tr[0]).upper()
                entry = Decimal(str(tr[1]))
                if entry and entry != 0:
                    if action == 'BUY':
                        pnl_percent = (price - entry) / entry * Decimal('100')
                    elif action == 'SELL':
                        pnl_percent = (entry - price) / entry * Decimal('100')
            cursor.execute("""
                UPDATE trade 
                SET status_id = %s,
                    last_evaluated_price = %s,
                    pnl_percent = %s,
                    updated_at = NOW()
                WHERE trade_id = %s
                RETURNING status_id
            """, (STATUS_WIN, price, pnl_percent, trade_id))
            
            new_status = STATUS_WIN
            print(f"Trade {trade_id} completed: {reached_count}/{total_count} TPs reached -> WIN")
        else:
            # print(f"Trade {trade_id} progress: {reached_count}/{total_count} TPs reached")
            pass
        
        # Log event
        cursor.execute("""
            INSERT INTO trade_qualification_event 
            (trade_id, event_type, trade_details_id, observed_price, previous_trade_status, new_trade_status, metadata)
            VALUES (%s, 'TP_REACHED', %s, %s, %s, %s, %s)
        """, (
            trade_id, 
            tp_id, 
            price, 
            previous_status,
            new_status,
            json.dumps({'reached_count': reached_count, 'total_count': total_count})
        ))
        
        conn.commit()
        stats['tp_reached'] += 1
        
        # Send WebSocket notification
        send_trade_notification(trade_id, 'tp_reached', {
            'tp_id': tp_id,
            'reached_count': reached_count,
            'total_count': total_count,
            'price': float(price),
            'status': 'win' if new_status == STATUS_WIN else 'in_progress'
        })
        
    except Exception as e:
        conn.rollback()
        print(f"Error in handle_tp_reached: {e}")
        raise
    finally:
        cursor.close()


def handle_sl_hit(event: Dict[str, Any], conn, stats: Dict):
    """
    Handle stop loss hit event.
    
    Updates:
    - trade: status_id = LOSS (2) if no TPs reached, CLOSED (5) if some TPs reached
    - trade_details: unreached TPs remain NOT_REACHED (7)
    """
    trade_id = event['trade_id']
    price = Decimal(str(event['observed_price']))
    stop_loss = Decimal(str(event.get('stop_loss', '0')))
    
    # print(f"Stop loss hit: trade={trade_id}, price={price}, sl={stop_loss}")
    
    cursor = conn.cursor()
    
    try:
        # Get current trade state
        cursor.execute(
            "SELECT status_id, reached_tp_count, action, entry_price, stake FROM trade WHERE trade_id = %s",
            (trade_id,)
        )
        trade = cursor.fetchone()
        
        if not trade:
            # print(f"Trade {trade_id} not found, skipping")
            conn.rollback()
            cursor.close()
            return
        
        # Idempotency - already in terminal state
        if trade[0] in [STATUS_WIN, STATUS_LOSS, STATUS_CLOSED]:
            # print(f"Trade {trade[0]} already in terminal state, skipping")
            conn.rollback()
            cursor.close()
            return
        
        previous_status = trade[0]
        reached_count = trade[1]
        action = str(trade[2]).upper() if trade[2] else None
        entry = Decimal(str(trade[3])) if trade[3] is not None else None
        
        # Determine new status
        if reached_count == 0:
            new_status = STATUS_LOSS
            status_name = 'LOSS'
        else:
            new_status = STATUS_CLOSED
            status_name = 'CLOSED'
        
        # Compute PnL percent; if no TPs reached, mark as 0 per requirement
        pnl_percent = None
        if reached_count == 0:
            pnl_percent = Decimal('0')
        else:
            if action and entry and entry != 0:
                if action == 'BUY':
                    pnl_percent = (price - entry) / entry * Decimal('100')
                elif action == 'SELL':
                    pnl_percent = (entry - price) / entry * Decimal('100')

        # Compute portfolio impact based on outcome
        stake_percent = trade[4] if len(trade) > 4 else None  # stake from query
        stop_loss_hit = (new_status == STATUS_LOSS)  # True if SL triggered
        
        portfolio_impact = compute_portfolio_impact(
            stake_percent=stake_percent,
            pnl_percent=pnl_percent,
            status_id=new_status,
            stop_loss_hit=stop_loss_hit
        )

        # Update trade
        cursor.execute("""
            UPDATE trade 
            SET status_id = %s,
                last_evaluated_price = %s,
                pnl_percent = %s,
                portfolio_impact = %s,
                qualified_at = COALESCE(qualified_at, NOW()),
                updated_at = NOW()
            WHERE trade_id = %s
              AND status_id NOT IN (%s, %s, %s)
        """, (new_status, price, pnl_percent, portfolio_impact, trade_id, STATUS_WIN, STATUS_LOSS, STATUS_CLOSED))
        
        if cursor.rowcount == 0:
            # print(f"Trade {trade_id} already closed, skipping")
            conn.rollback()
            cursor.close()
            return
        
        # Mark unreached TPs
        cursor.execute("""
            UPDATE trade_details 
            SET status_id = %s,
                updated_at = NOW()
            WHERE trade_id = %s 
              AND status_id != %s
        """, (STATUS_TP_NOT_REACHED, trade_id, STATUS_TP_REACHED))
        
        unreached_count = cursor.rowcount
        
        # Log event
        cursor.execute("""
            INSERT INTO trade_qualification_event 
            (trade_id, event_type, observed_price, previous_trade_status, new_trade_status, metadata)
            VALUES (%s, %s, %s, %s, %s, %s)
        """, (
            trade_id,
            'TRADE_LOSS' if new_status == STATUS_LOSS else 'TRADE_CLOSED',
            price,
            previous_status,
            new_status,
            json.dumps({
                'reached_count': reached_count,
                'unreached_count': unreached_count,
                'stop_loss': float(stop_loss)
            })
        ))
        
        conn.commit()
        stats['sl_hit'] += 1
        
        print(f"Trade {trade_id} closed: {status_name} (reached {reached_count} TPs)")
        
        # Send WebSocket notification
        send_trade_notification(trade_id, 'trade_closed', {
            'reason': 'stop_loss',
            'status': status_name.lower(),
            'reached_count': reached_count,
            'price': float(price)
        })
        
    except Exception as e:
        conn.rollback()
        print(f"Error in handle_sl_hit: {e}")
        raise
    finally:
        cursor.close()


def handle_entry_hit(event: Dict[str, Any], conn, stats: Dict):
    """
    Handle entry price hit event (NOT_STARTED -> IN_PROGRESS).
    
    Updates:
    - trade: status_id = IN_PROGRESS (3) from NOT_STARTED (4)
    - trade: entry_hit_at, last_evaluated_price, qualified_at
    """
    trade_id = event['trade_id']
    price = Decimal(str(event['observed_price']))
    entry_price = event.get('entry_price')
    
    print(f"Entry hit: trade={trade_id}, entry={entry_price}, price={price}")
    
    cursor = conn.cursor()
    
    try:
        # Update trade status to IN_PROGRESS
        cursor.execute("""
            UPDATE trade 
            SET status_id = %s,
                entry_hit_at = NOW(),
                last_evaluated_price = %s,
                qualified_at = NOW(),
                updated_at = NOW()
            WHERE trade_id = %s
              AND status_id = %s
        """, (STATUS_IN_PROGRESS, price, trade_id, STATUS_NOT_STARTED))
        
        if cursor.rowcount == 0:
            print(f"Trade {trade_id} not in NOT_STARTED state, skipping")
            conn.rollback()
            cursor.close()
            return
        
        # Log event
        cursor.execute("""
            INSERT INTO trade_qualification_event 
            (trade_id, event_type, observed_price, previous_trade_status, new_trade_status, metadata)
            VALUES (%s, 'ENTRY_HIT', %s, %s, %s, %s)
        """, (
            trade_id, 
            price, 
            STATUS_NOT_STARTED, 
            STATUS_IN_PROGRESS,
            json.dumps({'entry_price': float(entry_price)}) if entry_price else None
        ))
        
        conn.commit()
        stats['entry_hit'] += 1
        
        print(f"Trade {trade_id} started: NOT_STARTED -> IN_PROGRESS")
        
        # Send WebSocket notification
        send_trade_notification(trade_id, 'entry_hit', {
            'price': float(price),
            'entry_price': float(entry_price) if entry_price else None,
            'status': 'in_progress'
        })
        
    except Exception as e:
        conn.rollback()
        print(f"Error in handle_entry_hit: {e}")
        raise
    finally:
        cursor.close()


def send_trade_notification(trade_id: int, event_type: str, metadata: Dict):
    """
    Send WebSocket notification for trade update.
    Uses existing _queue_trade_notification infrastructure.
    """
    if not WS_NOTIFIER_ARN:
        # print("WS_NOTIFIER_ARN not configured, skipping notification")
        return
    
    try:
        # Get enriched trade data
        conn = get_connection()
        cursor = conn.cursor()
        try:
            cursor.execute(
                """
                SELECT t.*, c.channel_id
                FROM trade t
                JOIN channel c ON t.channel_id = c.channel_id
                WHERE t.trade_id = %s
                """,
                (trade_id,)
            )
            trade = cursor.fetchone()
            
            if not trade:
                # print(f"Trade {trade_id} not found for notification")
                return
            
            # Assuming channel_id is last column based on SELECT t.*, c.channel_id
            channel_id = trade[-1]
            
            # Get active WebSocket connections
            cursor.execute(
                """
                SELECT connection_id 
                FROM ws_connections 
                WHERE channel_id = %s 
                  AND last_ping > NOW() - INTERVAL '2 hours'
                """,
                (channel_id,)
            )
            connections = cursor.fetchall()
            
            if not connections:
                # print(f"No active connections for channel {channel_id}")
                return
            
            connection_ids = [c[0] for c in connections]  # c is tuple, get first element
            
            # Prepare payload
            payload = {
                'connection_ids': connection_ids,
                'payload': {
                    'type': event_type,
                    'trade_id': trade_id,
                    'metadata': metadata,
                    'timestamp': datetime.utcnow().isoformat()
                }
            }
            
            # Invoke WsNotifier asynchronously
            lambda_client.invoke(
                FunctionName=WS_NOTIFIER_ARN,
                InvocationType='Event',
                Payload=json.dumps(payload).encode('utf-8')
            )
            
            # print(f"Notification sent to {len(connection_ids)} connections")
            
        finally:
            cursor.close()
            conn.close()
            
    except Exception as e:
        print(f"Error sending notification: {e}")
        # Don't fail the event processing


def publish_metrics(stats: Dict):
    """
    Publish custom CloudWatch metrics.
    Note: Disabled in VPC without CloudWatch endpoint to avoid timeouts.
    """
    # Skip metrics publishing - Lambda in VPC can't reach CloudWatch without endpoint
    print(f"[INFO] Metrics publishing skipped (VPC without CloudWatch endpoint): {stats}")
    return
    
    try:
        metric_data = []
        
        for metric_name, value in stats.items():
            metric_data.append({
                'MetricName': metric_name.replace('_', '').title(),
                'Value': value,
                'Unit': 'Count',
                'Timestamp': datetime.utcnow()
            })
        
        if metric_data:
            cloudwatch.put_metric_data(
                Namespace='SafeTrade/TradeQualification',
                MetricData=metric_data
            )
            
    except Exception as e:
        print(f"Error publishing metrics: {e}")
