"""
Trade Sync Job - Populate Redis with Active Trades

Queries database for active trades (IN_PROGRESS, NOT_STARTED) and
populates Redis sorted sets with TP/SL levels for fast evaluation.

Run this:
- On startup (initial sync)
- Periodically (every 5 minutes to catch new trades)
- After creating new trades (webhook/trigger)
"""

import os
import redis
import socket
import time
from decimal import Decimal

from db import get_connection, fetch_all

# Redis connection
REDIS_HOST = os.environ.get('REDIS_HOST', 'localhost')
REDIS_PORT = int(os.environ.get('REDIS_PORT', '6379'))

def _test_network_to_redis():
    print(f"[TradeSync] Testing raw network connectivity to {REDIS_HOST}:{REDIS_PORT}")
    try:
        start = time.time()
        ip = socket.gethostbyname(REDIS_HOST)
        print(f"[TradeSync] DNS resolved {REDIS_HOST} -> {ip} in {round(time.time()-start,3)}s")
        start = time.time()
        s = socket.create_connection((ip, REDIS_PORT), timeout=3)
        print(f"[TradeSync] TCP connect succeeded in {round(time.time()-start,3)}s")
        s.close()
    except Exception as e:
        print(f"[TradeSync] Raw socket test failed: {e}")


def get_redis_client():
    """Get Redis client (lazy init)"""
    return redis.Redis(
        host=REDIS_HOST,
        port=REDIS_PORT,
        decode_responses=True,
        socket_connect_timeout=3,
        socket_timeout=5
    )

# Status constants
STATUS_IN_PROGRESS = 3
STATUS_NOT_STARTED = 4
STATUS_TP_NOT_REACHED = 7


def sync_active_trades():
    """
    Main sync function.
    
    1. Query active trades from DB
    2. For each trade, add TPs and SL to Redis sorted sets
    3. Index by asset_id and action (BUY/SELL)
    """
    print('Starting trade sync...')
    print(f'Redis config: {REDIS_HOST}:{REDIS_PORT}')
    
    print('Creating Redis client...')
    # Network test disabled - already verified connectivity
    # _test_network_to_redis()
    redis_client = get_redis_client()
    print('Redis client created')
    
    print('Testing Redis connection (PING)...')
    try:
        start = time.time()
        redis_client.ping()
        print(f'Redis PING successful in {round(time.time()-start,3)}s')
    except Exception as e:
        print(f'Redis PING failed: {e}')
        raise
    
    print('Getting DB connection...')
    conn = get_connection()
    print('DB connection established')
    
    try:
        print('Querying active trades...')
        # Get active trades
        active_trades = fetch_all(
            """
            SELECT 
                t.trade_id,
                t.asset_id,
                t.action,
                t.entry_price,
                t.stop_loss,
                t.status_id
            FROM trade t
            WHERE t.status_id IN (%s, %s)
            ORDER BY t.asset_id
            """,
            (STATUS_IN_PROGRESS, STATUS_NOT_STARTED)
        )
        
        print(f'Found {len(active_trades)} active trades')
        
        stats = {
            'trades_synced': 0,
            'tps_added': 0,
            'sls_added': 0,
            'entries_added': 0
        }
        
        for trade in active_trades:
            print(f'Syncing trade {trade["trade_id"]}...')
            sync_trade(trade, redis_client, stats)
        
        print(f'Sync complete: {stats}')
        return stats
        
    except Exception as e:
        print(f'Sync error: {e}')
        raise
    # No finally - connection is managed by db.py module singleton


def sync_trade(trade: dict, redis_client, stats: dict):
    """
    Sync individual trade to Redis.
    
    Adds:
    - TPs to tp_levels:<asset_id>:<action>
    - SL to sl_levels:<asset_id>:<action>
    """
    trade_id = trade['trade_id']
    asset_id = trade['asset_id']
    action = trade['action']
    stop_loss = trade['stop_loss']
    
    # Get unreached TPs
    tps = fetch_all(
        """
        SELECT trade_details_id, take_profit
        FROM trade_details
        WHERE trade_id = %s
          AND status_id = %s
        ORDER BY take_profit
        """,
        (trade_id, STATUS_TP_NOT_REACHED)
    )
    
    # Add TPs to sorted set
    tp_key = f'tp_levels:{asset_id}:{action}'
    
    for tp in tps:
        tp_id = tp['trade_details_id']
        tp_level = float(tp['take_profit'])
        member = f'{trade_id}:{tp_id}'
        
        redis_client.zadd(tp_key, {member: tp_level})
        stats['tps_added'] += 1
    
    # Add SL to sorted set
    if stop_loss:
        sl_key = f'sl_levels:{asset_id}:{action}'
        sl_level = float(stop_loss)
        member = f'{trade_id}:{sl_level}'
        
        redis_client.zadd(sl_key, {member: sl_level})
        stats['sls_added'] += 1
    
    # Add entry price for NOT_STARTED trades
    if trade['status_id'] == STATUS_NOT_STARTED and trade['entry_price']:
        entry_key = f'entry_levels:{asset_id}:{action}'
        entry_level = float(trade['entry_price'])
        member = f'{trade_id}:{entry_level}'
        
        redis_client.zadd(entry_key, {member: entry_level})
        if 'entries_added' not in stats:
            stats['entries_added'] = 0
        stats['entries_added'] += 1
    
    # Cache trade state
    trade_state_key = f'trade_state:{trade_id}'
    redis_client.hset(
        trade_state_key,
        mapping={
            'status_id': str(trade['status_id']),
            'action': action,
            'entry_price': str(trade['entry_price']),
            'stop_loss': str(stop_loss),
            'asset_id': str(asset_id)
        }
    )
    redis_client.expire(trade_state_key, 3600)  # 1 hour TTL
    
    stats['trades_synced'] += 1


def remove_trade_from_redis(trade_id: int, asset_id: int, action: str):
    """
    Remove trade from Redis (when closed or completed).
    
    Call this after trade reaches terminal state.
    """
    redis_client = get_redis_client()
    
    # Remove all TPs for this trade
    tp_key = f'tp_levels:{asset_id}:{action}'
    members = redis_client.zrangebyscore(tp_key, '-inf', '+inf')
    
    for member in members:
        if member.startswith(f'{trade_id}:'):
            redis_client.zrem(tp_key, member)
    
    # Remove SL for this trade
    sl_key = f'sl_levels:{asset_id}:{action}'
    members = redis_client.zrangebyscore(sl_key, '-inf', '+inf')
    
    for member in members:
        if member.startswith(f'{trade_id}:'):
            redis_client.zrem(sl_key, member)
    
    # Remove trade state cache
    redis_client.delete(f'trade_state:{trade_id}')
    
    print(f'Removed trade {trade_id} from Redis')


def handler(event, context):
    """
    Lambda handler for periodic sync.
    """
    print(f'Handler invoked with event: {event}')
    try:
        result = sync_active_trades()
        print(f'Handler returning success: {result}')
        return {'statusCode': 200, 'body': 'Sync complete', 'stats': result}
    except Exception as e:
        print(f'Sync error: {e}')
        import traceback
        traceback.print_exc()
        return {'statusCode': 500, 'body': str(e)}


if __name__ == '__main__':
    # Run standalone for testing
    sync_active_trades()
