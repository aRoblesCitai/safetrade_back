"""
Price Ingestor - Live-Rates WebSocket to Redis

Connects to Live-Rates.com WebSocket, receives real-time price ticks,
normalizes symbols, publishes to Redis, and triggers trade evaluation.

v2.0 - All unnecessary logging removed
"""

import os
import json
import time
import redis
from decimal import Decimal
from datetime import datetime
import socketio
import psycopg2
import psycopg2.extras
import boto3

# Live-Rates WebSocket endpoint (Socket.IO)
LIVE_RATES_WS_URL = os.environ.get('LIVE_RATES_WS_URL', 'https://wss.live-rates.com/')

# Configuration
LIVE_RATES_API_KEY = os.environ.get('LIVE_RATES_API_KEY', '')
REDIS_HOST = os.environ.get('REDIS_HOST', 'localhost')
REDIS_PORT = int(os.environ.get('REDIS_PORT', '6379'))
REDIS_DB = int(os.environ.get('REDIS_DB', '0'))
DB_SECRET_ARN = os.environ.get('DB_SECRET_ARN', '')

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

# Database connection
_db_secret_cache = None
_db_conn = None

def _get_db_secret():
    """Retrieve database credentials from Secrets Manager."""
    global _db_secret_cache
    if _db_secret_cache:
        return _db_secret_cache
    sm = boto3.client('secretsmanager')
    resp = sm.get_secret_value(SecretId=DB_SECRET_ARN)
    secret_str = resp.get('SecretString')
    data = json.loads(secret_str)
    _db_secret_cache = data
    return data

def _get_db_conn():
    """Get or create database connection."""
    global _db_conn
    if _db_conn is None or _db_conn.closed:
        cfg = _get_db_secret()
        _db_conn = psycopg2.connect(
            host=cfg['host'],
            port=int(cfg.get('port', 5432)),
            dbname=cfg['dbname'],
            user=cfg['username'],
            password=cfg['password'],
            connect_timeout=5,
            application_name='price-ingestor'
        )
        _db_conn.set_session(autocommit=True)
    return _db_conn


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
    Uses Redis cache with 1-hour TTL, falls back to DB query.
    """
    # Check Redis cache first
    cache_key = f'asset_id_cache:{symbol}'
    cached_id = redis_client.get(cache_key)
    if cached_id:
        return int(cached_id)
    
    # Query database
    try:
        conn = _get_db_conn()
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            # Try exact match first
            cur.execute(
                "SELECT asset_id FROM asset WHERE asset_name = %s LIMIT 1",
                (symbol,)
            )
            row = cur.fetchone()
            
            if not row:
                # Try with underscore format (BTC_USD)
                symbol_with_underscore = symbol[:3] + '_' + symbol[3:] if len(symbol) == 6 else symbol
                cur.execute(
                    "SELECT asset_id FROM asset WHERE asset_name = %s LIMIT 1",
                    (symbol_with_underscore,)
                )
                row = cur.fetchone()
            
            if row:
                asset_id = row['asset_id']
                # Cache for 1 hour
                redis_client.setex(cache_key, 3600, asset_id)
                return asset_id
            else:
                return None
    except Exception:
        return None


@sio.event
def connect():
    """Handle WebSocket connection."""
    if not LIVE_RATES_API_KEY:
        sio.disconnect()
        return
    # Send API key (required handshake for auth)
    sio.emit('key', LIVE_RATES_API_KEY)
    # Subscribe to instruments after key
    #subscribe_to_active_assets()


@sio.event
def connect_error(data):
    """Handle connection errors."""
    pass


@sio.event
def disconnect():
    """Handle WebSocket disconnection."""
    subscribed_symbols.clear()


@sio.on('error')
def on_error(data):
    """Handle error messages from server."""
    pass


@sio.on('message')
def on_message(data):
    """Handle generic messages from server."""
    pass


@sio.on('*')
def catch_all(event, data):
    """Catch all events for debugging."""
    pass


@sio.on('instruments')
def on_instruments(data):
    """Receive list of available instruments."""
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
    except json.JSONDecodeError:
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
        
        # Skip if asset not found in database
        if asset_id is None:
            return
        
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
                # Publish events to SQS
                publish_to_sqs(events)
        
    except Exception:
        pass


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
    
    -- Evaluate BUY Entry Prices (price crossed upward for NOT_STARTED trades)
    local buy_entries = redis.call('ZRANGEBYSCORE', 'entry_levels:' .. asset_id .. ':BUY', '-inf', price)
    for _, member in ipairs(buy_entries) do
        local parts = {}
        for part in string.gmatch(member, "[^:]+") do
            table.insert(parts, part)
        end
        
        local trade_id = tonumber(parts[1])
        local entry = tonumber(parts[2])
        
        table.insert(events, {
            event_type = 'entry_hit',
            trade_id = trade_id,
            observed_price = price,
            entry_price = entry,
            action = 'BUY',
            timestamp = tonumber(ts),
            asset_id = tonumber(asset_id)
        })
        
        redis.call('ZREM', 'entry_levels:' .. asset_id .. ':BUY', member)
    end
    
    -- Evaluate SELL Entry Prices (price crossed downward for NOT_STARTED trades)
    local sell_entries = redis.call('ZRANGEBYSCORE', 'entry_levels:' .. asset_id .. ':SELL', price, '+inf')
    for _, member in ipairs(sell_entries) do
        local parts = {}
        for part in string.gmatch(member, "[^:]+") do
            table.insert(parts, part)
        end
        
        local trade_id = tonumber(parts[1])
        local entry = tonumber(parts[2])
        
        table.insert(events, {
            event_type = 'entry_hit',
            trade_id = trade_id,
            observed_price = price,
            entry_price = entry,
            action = 'SELL',
            timestamp = tonumber(ts),
            asset_id = tonumber(asset_id)
        })
        
        redis.call('ZREM', 'entry_levels:' .. asset_id .. ':SELL', member)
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
            
            sqs.send_message_batch(
                QueueUrl=queue_url,
                Entries=entries
            )
        
    except Exception:
        pass


def subscribe_to_active_assets():
    """Subscribe to price updates for active assets.
    TODO: Replace sample list with DB-driven active asset list.
    """
    sample_symbols = ['EURUSD', 'GBPUSD', 'USDJPY', 'BTCUSD', 'ETHUSD']
    sio.emit('instruments', sample_symbols)
    subscribed_symbols.update(sample_symbols)


def run():
    """Main execution loop (supports MAX_RUNTIME_SECONDS for test runs)."""
    max_runtime = int(os.environ.get('MAX_RUNTIME_SECONDS', '0'))
    if not LIVE_RATES_API_KEY:
        return
    # Test Redis connection
    try:
        redis_client.ping()
    except Exception:
        return
    start = time.time()
    try:
        # Match LiveRates official example: use websocket transport
        sio.connect(LIVE_RATES_WS_URL, transports=['websocket'])
        if max_runtime > 0:
            # Manual loop to allow timed exit
            while sio.connected and (time.time() - start) < max_runtime:
                time.sleep(1)
        else:
            sio.wait()
    except Exception:
        pass
    finally:
        if sio.connected:
            sio.disconnect()


if __name__ == '__main__':
    run()
