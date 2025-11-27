"""
Price Ingestor - Live-Rates WebSocket to Redis

Connects to Live-Rates.com WebSocket, receives real-time price ticks,
normalizes symbols, publishes to Redis, and triggers trade evaluation.
"""

import os
import json
import time
import redis
from decimal import Decimal
from datetime import datetime
import socketio

# Live-Rates WebSocket endpoint (Socket.IO)
LIVE_RATES_WS_URL = os.environ.get('LIVE_RATES_WS_URL', 'https://wss.live-rates.com/')

# Configuration
LIVE_RATES_API_KEY = os.environ.get('LIVE_RATES_API_KEY', '')
REDIS_HOST = os.environ.get('REDIS_HOST', 'localhost')
REDIS_PORT = int(os.environ.get('REDIS_PORT', '6379'))
REDIS_DB = int(os.environ.get('REDIS_DB', '0'))

# Connect to Redis
redis_client = redis.Redis(
    host=REDIS_HOST,
    port=REDIS_PORT,
    db=REDIS_DB,
    decode_responses=True
)

sio = socketio.Client(ssl_verify=False, reconnection=True, reconnection_attempts=5, reconnection_delay=2)

# Track subscribed symbols
subscribed_symbols = set()


def normalize_symbol(symbol: str) -> str:
    """
    Normalize symbol to database format.
    EUR/USD -> EURUSD
    NATURAL_GAS -> NATURAL_GAS
    """
    return symbol.replace('/', '').replace('-', '').upper()


def get_asset_id_from_symbol(symbol: str) -> int:
    """
    Look up asset_id from normalized symbol.
    This would typically query DB or maintain a cache.
    For now, returns a placeholder.
    """
    # TODO: Implement DB lookup or Redis cache
    # For MVP, we'll use symbol hash as placeholder
    return hash(symbol) % 10000


@sio.event
def connect():
    """Handle WebSocket connection."""
    print('Connected to Live-Rates WebSocket')
    if not LIVE_RATES_API_KEY:
        print('LIVE_RATES_API_KEY not set. Disconnecting.')
        sio.disconnect()
        return
    # Send API key (required handshake for auth)
    print(f'Sending API key: {LIVE_RATES_API_KEY[:4]}...')
    sio.emit('key', LIVE_RATES_API_KEY)
    # Subscribe to instruments after key
    subscribe_to_active_assets()


@sio.event
def connect_error(data):
    """Handle connection errors."""
    print(f'Connection error: {data}')


@sio.event
def disconnect():
    """Handle WebSocket disconnection."""
    print('Disconnected from Live-Rates WebSocket')
    subscribed_symbols.clear()


@sio.on('error')
def on_error(data):
    """Handle error messages from server."""
    print(f'Server error: {data}')


@sio.on('message')
def on_message(data):
    """Handle generic messages from server."""
    print(f'Server message: {data}')


@sio.on('*')
def catch_all(event, data):
    """Catch all events for debugging."""
    if event not in ['rates', 'instruments']:
        print(f'Event [{event}]: {data}')


@sio.on('instruments')
def on_instruments(data):
    """Receive list of available instruments."""
    print(f'Available instruments: {len(data)}')
    
    # Store in Redis for reference
    redis_client.set(
        'live_rates:instruments',
        json.dumps(data),
        ex=3600  # 1 hour TTL
    )


@sio.on('rates')
def on_rates(data):
    """
    Receive real-time price updates.
    
    Example data (arrives as JSON string):
    [
        {"currency": "EUR/USD", "bid": "1.05234", "ask": "1.05236", "timestamp": 1732542345},
        {"currency": "NATURAL_GAS", "bid": "3.245", "ask": "3.247", "timestamp": 1732542345}
    ]
    """
    # Parse JSON string if needed (LiveRates sends string)
    try:
        if isinstance(data, str):
            data = json.loads(data)
    except json.JSONDecodeError as e:
        print(f'Error parsing rates JSON: {e}')
        return
    
    if not isinstance(data, list):
        data = [data]
    
    for tick in data:
        process_tick(tick)


def process_tick(tick: dict):
    """
    Process individual price tick:
    1. Normalize symbol
    2. Calculate mid price
    3. Store in Redis
    4. Trigger evaluation (via Lua script)
    """
    try:
        symbol = tick.get('currency', '')
        bid = Decimal(tick.get('bid', '0'))
        ask = Decimal(tick.get('ask', '0'))
        timestamp = tick.get('timestamp', int(time.time() * 1000))
        
        # Normalize symbol
        normalized = normalize_symbol(symbol)
        
        # Calculate mid price
        mid_price = (bid + ask) / 2
        
        # Get asset_id (from cache or DB)
        asset_id = get_asset_id_from_symbol(normalized)
        
        # Store price in Redis
        redis_client.hset(
            f'price:{asset_id}',
            mapping={
                'price': str(mid_price),
                'bid': str(bid),
                'ask': str(ask),
                'symbol': normalized,
                'ts': str(timestamp)
            }
        )
        
        # Set TTL (prices expire after 60 seconds)
        redis_client.expire(f'price:{asset_id}', 60)
        
        # Trigger evaluation (call Lua script)
        evaluate_trades(asset_id, mid_price, timestamp)
        
        # Publish to pub/sub for real-time listeners (optional)
        redis_client.publish(
            f'price_update:{asset_id}',
            json.dumps({
                'asset_id': asset_id,
                'symbol': normalized,
                'price': str(mid_price),
                'timestamp': timestamp
            })
        )
        
    except Exception as e:
        print(f'Error processing tick: {e}')


def evaluate_trades(asset_id: int, price: Decimal, timestamp: int):
    """
    Run Lua evaluation script to detect TP/SL crosses.
    Returns list of events to publish to SQS.
    """
    try:
        # Load Lua script (cached by Redis)
        script = get_evaluation_script()
        
        # Execute script
        result = script(
            keys=[str(asset_id)],
            args=[str(price), str(timestamp)]
        )
        
        if result:
            events = json.loads(result)
            
            if events:
                print(f'Evaluation generated {len(events)} events for asset {asset_id}')
                
                # Publish events to SQS
                publish_to_sqs(events)
        
    except Exception as e:
        print(f'Error in evaluation: {e}')


def get_evaluation_script():
    """
    Get cached Lua evaluation script.
    """
    lua_code = """
    -- evaluate_trade.lua
    local asset_id = KEYS[1]
    local price = tonumber(ARGV[1])
    local ts = ARGV[2]
    
    local events = {}
    
    -- Update current price
    redis.call('HSET', 'price:' .. asset_id, 'price', price, 'ts', ts)
    redis.call('EXPIRE', 'price:' .. asset_id, 60)
    
    -- Evaluate BUY TPs (price crossed upward)
    local buy_tps = redis.call('ZRANGEBYSCORE', 'tp_levels:' .. asset_id .. ':BUY', '-inf', price)
    for _, member in ipairs(buy_tps) do
        local parts = {}
        for part in string.gmatch(member, "[^:]+") do
            table.insert(parts, part)
        end
        
        table.insert(events, {
            event_type = 'tp_reached',
            trade_id = tonumber(parts[1]),
            tp_id = tonumber(parts[2]),
            observed_price = price,
            action = 'BUY',
            timestamp = tonumber(ts),
            asset_id = tonumber(asset_id)
        })
        
        redis.call('ZREM', 'tp_levels:' .. asset_id .. ':BUY', member)
    end
    
    -- Evaluate BUY Stop Losses (price crossed downward)
    local buy_sls = redis.call('ZRANGEBYSCORE', 'sl_levels:' .. asset_id .. ':BUY', price, '+inf')
    for _, member in ipairs(buy_sls) do
        local parts = {}
        for part in string.gmatch(member, "[^:]+") do
            table.insert(parts, part)
        end
        
        local trade_id = tonumber(parts[1])
        local sl = tonumber(parts[2])
        
        table.insert(events, {
            event_type = 'sl_hit',
            trade_id = trade_id,
            observed_price = price,
            stop_loss = sl,
            action = 'BUY',
            timestamp = tonumber(ts),
            asset_id = tonumber(asset_id)
        })
        
        redis.call('ZREM', 'sl_levels:' .. asset_id .. ':BUY', member)
    end
    
    -- Evaluate SELL TPs (price crossed downward)
    local sell_tps = redis.call('ZRANGEBYSCORE', 'tp_levels:' .. asset_id .. ':SELL', price, '+inf')
    for _, member in ipairs(sell_tps) do
        local parts = {}
        for part in string.gmatch(member, "[^:]+") do
            table.insert(parts, part)
        end
        
        table.insert(events, {
            event_type = 'tp_reached',
            trade_id = tonumber(parts[1]),
            tp_id = tonumber(parts[2]),
            observed_price = price,
            action = 'SELL',
            timestamp = tonumber(ts),
            asset_id = tonumber(asset_id)
        })
        
        redis.call('ZREM', 'tp_levels:' .. asset_id .. ':SELL', member)
    end
    
    -- Evaluate SELL Stop Losses (price crossed upward)
    local sell_sls = redis.call('ZRANGEBYSCORE', 'sl_levels:' .. asset_id .. ':SELL', '-inf', price)
    for _, member in ipairs(sell_sls) do
        local parts = {}
        for part in string.gmatch(member, "[^:]+") do
            table.insert(parts, part)
        end
        
        local trade_id = tonumber(parts[1])
        local sl = tonumber(parts[2])
        
        table.insert(events, {
            event_type = 'sl_hit',
            trade_id = trade_id,
            observed_price = price,
            stop_loss = sl,
            action = 'SELL',
            timestamp = tonumber(ts),
            asset_id = tonumber(asset_id)
        })
        
        redis.call('ZREM', 'sl_levels:' .. asset_id .. ':SELL', member)
    end
    
    return cjson.encode(events)
    """
    
    # Register script and return callable
    return redis_client.register_script(lua_code)


def publish_to_sqs(events: list):
    """
    Publish events to SQS queue for processing.
    """
    import boto3
    
    sqs = boto3.client('sqs')
    queue_url = os.environ.get('SQS_QUEUE_URL')
    
    if not queue_url:
        print('SQS_QUEUE_URL not configured, events not published')
        return
    
    try:
        # Batch send (up to 10 messages at a time)
        for i in range(0, len(events), 10):
            batch = events[i:i+10]
            
            entries = [
                {
                    'Id': str(idx),
                    'MessageBody': json.dumps(event)
                }
                for idx, event in enumerate(batch)
            ]
            
            response = sqs.send_message_batch(
                QueueUrl=queue_url,
                Entries=entries
            )
            
            if response.get('Failed'):
                print(f'Failed to send {len(response["Failed"])} messages')
        
        print(f'Published {len(events)} events to SQS')
        
    except Exception as e:
        print(f'Error publishing to SQS: {e}')


def subscribe_to_active_assets():
    """Subscribe to price updates for active assets.
    TODO: Replace sample list with DB-driven active asset list.
    """
    sample_symbols = ['EURUSD', 'GBPUSD', 'USDJPY', 'BTCUSD', 'ETHUSD']
    print(f'Subscribing to {len(sample_symbols)} symbols: {sample_symbols}')
    sio.emit('instruments', sample_symbols)
    subscribed_symbols.update(sample_symbols)


def run():
    """Main execution loop (supports MAX_RUNTIME_SECONDS for test runs)."""
    print('Starting Price Ingestor')
    print(f'Redis: {REDIS_HOST}:{REDIS_PORT}')
    max_runtime = int(os.environ.get('MAX_RUNTIME_SECONDS', '0'))
    if not LIVE_RATES_API_KEY:
        print('LIVE_RATES_API_KEY missing. Set env var and redeploy.')
        return
    # Test Redis connection
    try:
        redis_client.ping()
        print('Redis connection OK')
    except Exception as e:
        print(f'Redis connection failed: {e}')
        return
    print(f'Connecting to Live-Rates at {LIVE_RATES_WS_URL} ...')
    start = time.time()
    try:
        # Match LiveRates official example: use websocket transport
        sio.connect(LIVE_RATES_WS_URL, transports=['websocket'])
        print('WebSocket connected, streaming...')
        if max_runtime > 0:
            # Manual loop to allow timed exit
            while sio.connected and (time.time() - start) < max_runtime:
                time.sleep(1)
        else:
            sio.wait()
    except Exception as e:
        print(f'WebSocket error: {e}')
    finally:
        if sio.connected:
            sio.disconnect()
        elapsed = round(time.time() - start, 2)
        print(f'Ingestor finished after {elapsed}s (max_runtime={max_runtime})')


if __name__ == '__main__':
    run()
