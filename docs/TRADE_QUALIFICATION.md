# Trade Qualification System - Technical Specification

**Version:** 1.0  
**Date:** November 26, 2025  
**Status:** Design Complete - Implementation Pending

---

## Overview

The Trade Qualification System automatically evaluates trades based on real-time market prices, updating their status and marking individual take profits as reached or not reached. This enables automated tracking of trade performance without manual intervention.

---

## Architecture

```
┌─────────────────┐
│  Live Rates WS  │ (External - Live-Rates.com)
└────────┬────────┘
         │ Price ticks
         ▼
┌─────────────────────────────────────────────────┐
│  Price Ingestor Lambda/ECS                      │
│  - Normalizes symbols                           │
│  - Publishes to Redis                           │
└────────┬────────────────────────────────────────┘
         │ SET price:<ASSET>
         ▼
┌─────────────────────────────────────────────────┐
│  Redis (ElastiCache)                            │
│  - price:<ASSET> = {price, ts}                  │
│  - tp_levels:<ASSET>:BUY = ZSET                 │
│  - tp_levels:<ASSET>:SELL = ZSET                │
│  - sl_levels:<ASSET>:BUY = ZSET                 │
│  - sl_levels:<ASSET>:SELL = ZSET                │
└────────┬────────────────────────────────────────┘
         │ Lua script evaluation
         ▼
┌─────────────────────────────────────────────────┐
│  Trade Evaluator (Lua Script)                   │
│  - Runs on each price update                    │
│  - ZRANGEBYSCORE to find crossed levels         │
│  - Returns list of events                       │
└────────┬────────────────────────────────────────┘
         │ Publish events
         ▼
┌─────────────────────────────────────────────────┐
│  SQS Queue: trade-qualification-events          │
│  - Standard queue (fifo not needed)             │
│  - Visibility timeout: 30s                      │
│  - DLQ after 3 retries                          │
└────────┬────────────────────────────────────────┘
         │ Batch (1-10 msgs)
         ▼
┌─────────────────────────────────────────────────┐
│  Event Consumer Lambda                          │
│  - Updates trade.status_id                      │
│  - Updates trade_details.status_id              │
│  - Updates reached_at, reached_price            │
│  - Inserts trade_qualification_event            │
│  - Invokes WsNotifierFunction                   │
└────────┬────────────────────────────────────────┘
         │ Async invoke
         ▼
┌─────────────────────────────────────────────────┐
│  WsNotifierFunction (existing)                  │
│  - Sends real-time updates to connected clients │
└─────────────────────────────────────────────────┘
```

---

## Trade States

### Trade Status (`trade.status_id`)

| ID | Status Name  | Description                                                  |
|----|--------------|--------------------------------------------------------------|
| 1  | WIN          | All take profits reached                                     |
| 2  | LOSS         | No take profits reached (hit stop loss before any TP)        |
| 3  | IN PROGRESS  | Price within range, at least 1 TP may be reached, not closed|
| 4  | NOT STARTED  | Price has not reached entry_price yet                        |
| 5  | CLOSED       | Manually closed by trader OR hit stop loss after reaching some TPs |

### Take Profit Status (`trade_details.status_id`)

| ID | Status Name  | Description                     |
|----|--------------|----------------------------------|
| 6  | REACHED      | Take profit level was hit       |
| 7  | NOT REACHED  | Take profit level not hit       |

---

## State Transitions

### Trade State Machine

```
NOT STARTED (4)
    │
    │ price reaches entry
    ▼
IN PROGRESS (3)
    │
    ├─► WIN (1)           [all TPs reached]
    ├─► LOSS (2)          [stop loss hit, no TPs reached]
    └─► CLOSED (5)        [stop loss hit after some TPs OR manual close]
```

### Take Profit State Machine

```
NOT REACHED (7)
    │
    │ price crosses TP level
    ▼
REACHED (6)
```

---

## Evaluation Rules

### BUY Trades

**Validation (at creation):**
```
stop_loss < entry_price < TP1 < TP2 < ... < TPn
```

**Evaluation Logic:**

1. **Price < entry_price:**
   - Trade status → `4 (NOT STARTED)`
   - All TPs → `7 (NOT REACHED)`

2. **Price >= entry_price AND Price > stop_loss:**
   - Trade status → `3 (IN PROGRESS)` (if not already in terminal state)
   - For each TP where `take_profit <= price` AND TP status is `7`:
     - Set TP status → `6 (REACHED)`
     - Set `reached_at = now()`, `reached_price = current_price`
     - Increment `trade.reached_tp_count`
   - If `reached_tp_count == total_tp_count`:
     - Trade status → `1 (WIN)`
     - Set `qualified_at = now()` (if first time)

3. **Price <= stop_loss:**
   - If `reached_tp_count == 0`:
     - Trade status → `2 (LOSS)`
   - Else:
     - Trade status → `5 (CLOSED)` (some TPs reached but hit SL)
   - All unreached TPs remain `7 (NOT REACHED)`

### SELL Trades

**Validation (at creation):**
```
stop_loss > entry_price > TP1 > TP2 > ... > TPn
```

**Evaluation Logic:**

1. **Price > entry_price:**
   - Trade status → `4 (NOT STARTED)`
   - All TPs → `7 (NOT REACHED)`

2. **Price <= entry_price AND Price < stop_loss:**
   - Trade status → `3 (IN PROGRESS)` (if not terminal)
   - For each TP where `take_profit >= price` AND TP status is `7`:
     - Set TP status → `6 (REACHED)`
     - Set `reached_at = now()`, `reached_price = current_price`
     - Increment `trade.reached_tp_count`
   - If `reached_tp_count == total_tp_count`:
     - Trade status → `1 (WIN)`

3. **Price >= stop_loss:**
   - If `reached_tp_count == 0`:
     - Trade status → `2 (LOSS)`
   - Else:
     - Trade status → `5 (CLOSED)`
   - Unreached TPs remain `7 (NOT REACHED)`

---

## Database Schema Changes

### Modified Tables

#### `trade` (additions)

```sql
ALTER TABLE trade
  ADD COLUMN qualified_at timestamptz NULL,
  ADD COLUMN last_evaluated_price numeric(18,8) NULL,
  ADD COLUMN reached_tp_count integer NOT NULL DEFAULT 0;
```

| Column                | Type         | Description                                  |
|-----------------------|--------------|----------------------------------------------|
| qualified_at          | timestamptz  | First evaluation timestamp                   |
| last_evaluated_price  | numeric(18,8)| Last price used for evaluation               |
| reached_tp_count      | integer      | Count of TPs reached (for quick queries)     |

#### `trade_details` (additions)

```sql
ALTER TABLE trade_details
  ADD COLUMN reached_at timestamptz NULL,
  ADD COLUMN reached_price numeric(18,8) NULL;
```

| Column         | Type         | Description                              |
|----------------|--------------|------------------------------------------|
| reached_at     | timestamptz  | When this TP was reached                 |
| reached_price  | numeric(18,8)| Exact price when reached                 |

### New Table: `trade_qualification_event`

```sql
CREATE TABLE trade_qualification_event (
  event_id bigserial PRIMARY KEY,
  trade_id bigint NOT NULL REFERENCES trade(trade_id),
  event_type varchar(30) NOT NULL,
  trade_details_id bigint NULL REFERENCES trade_details(trade_details_id),
  observed_price numeric(18,8) NOT NULL,
  previous_trade_status smallint NULL,
  new_trade_status smallint NOT NULL,
  metadata jsonb NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);
```

**Event Types:**
- `ENTRY_HIT`: Price reached entry_price (4 → 3)
- `TP_REACHED`: Individual TP hit
- `TRADE_WIN`: All TPs reached (3 → 1)
- `TRADE_CLOSED`: Hit stop loss with some TPs (3 → 5)
- `TRADE_LOSS`: Hit stop loss with no TPs (3/4 → 2)
- `NOT_STARTED`: Price moved away from entry (3 → 4, rare)

---

## Redis Schema

### Keys

#### Price Storage
```
price:<ASSET_ID>
  Type: Hash
  Fields:
    - price: "1.23456"
    - ts: "1732542345000"
  TTL: 60 seconds
```

#### Take Profit Levels (BUY)
```
tp_levels:<ASSET_ID>:BUY
  Type: Sorted Set
  Score: take_profit level (e.g., 1.2500)
  Member: "<trade_id>:<tp_id>"
  Example: ZADD tp_levels:3:BUY 1.2500 "123:456"
```

#### Take Profit Levels (SELL)
```
tp_levels:<ASSET_ID>:SELL
  Type: Sorted Set
  Score: take_profit level (e.g., 1.2000)
  Member: "<trade_id>:<tp_id>"
```

#### Stop Loss Levels (BUY)
```
sl_levels:<ASSET_ID>:BUY
  Type: Sorted Set
  Score: stop_loss level
  Member: "<trade_id>"
```

#### Stop Loss Levels (SELL)
```
sl_levels:<ASSET_ID>:SELL
  Type: Sorted Set
  Score: stop_loss level
  Member: "<trade_id>"
```

#### Trade State Cache
```
trade_state:<TRADE_ID>
  Type: Hash
  Fields:
    - status_id: "3"
    - reached_tp_count: "1"
    - total_tp_count: "3"
    - action: "BUY"
    - entry_price: "1.2300"
    - stop_loss: "1.2200"
  TTL: 3600 seconds (refresh on update)
```

---

## Lua Script (Evaluator)

```lua
-- evaluate_trade.lua
-- Input: KEYS[1] = asset_id, ARGV[1] = price, ARGV[2] = timestamp
local asset_id = KEYS[1]
local price = tonumber(ARGV[1])
local ts = ARGV[2]

local events = {}

-- Update price
redis.call('HSET', 'price:' .. asset_id, 'price', price, 'ts', ts)

-- Evaluate BUY TPs (price crossed upward)
local buy_tps = redis.call('ZRANGEBYSCORE', 'tp_levels:' .. asset_id .. ':BUY', '-inf', price)
for _, member in ipairs(buy_tps) do
  table.insert(events, {type='tp_reached', member=member, price=price, action='BUY'})
  -- Remove from pending (will be handled by consumer)
  redis.call('ZREM', 'tp_levels:' .. asset_id .. ':BUY', member)
end

-- Evaluate BUY Stop Losses (price crossed downward)
local buy_sls = redis.call('ZRANGEBYSCORE', 'sl_levels:' .. asset_id .. ':BUY', price, '+inf')
for _, trade_id in ipairs(buy_sls) do
  table.insert(events, {type='sl_hit', trade_id=trade_id, price=price, action='BUY'})
  redis.call('ZREM', 'sl_levels:' .. asset_id .. ':BUY', trade_id)
end

-- Evaluate SELL TPs (price crossed downward)
local sell_tps = redis.call('ZRANGEBYSCORE', 'tp_levels:' .. asset_id .. ':SELL', price, '+inf')
for _, member in ipairs(sell_tps) do
  table.insert(events, {type='tp_reached', member=member, price=price, action='SELL'})
  redis.call('ZREM', 'tp_levels:' .. asset_id .. ':SELL', member)
end

-- Evaluate SELL Stop Losses (price crossed upward)
local sell_sls = redis.call('ZRANGEBYSCORE', 'sl_levels:' .. asset_id .. ':SELL', '-inf', price)
for _, trade_id in ipairs(sell_sls) do
  table.insert(events, {type='sl_hit', trade_id=trade_id, price=price, action='SELL'})
  redis.call('ZREM', 'sl_levels:' .. asset_id .. ':SELL', trade_id)
end

return cjson.encode(events)
```

---

## SQS Event Payloads

### TP Reached Event
```json
{
  "event_type": "tp_reached",
  "trade_id": 123,
  "tp_id": 456,
  "tp_level": 1.2500,
  "observed_price": 1.2501,
  "action": "BUY",
  "timestamp": 1732542345000,
  "asset_id": 3
}
```

### Stop Loss Hit Event
```json
{
  "event_type": "sl_hit",
  "trade_id": 123,
  "stop_loss": 1.2200,
  "observed_price": 1.2199,
  "action": "BUY",
  "timestamp": 1732542350000,
  "asset_id": 3
}
```

### Entry Hit Event (Optional)
```json
{
  "event_type": "entry_hit",
  "trade_id": 123,
  "entry_price": 1.2300,
  "observed_price": 1.2301,
  "action": "BUY",
  "timestamp": 1732542340000,
  "asset_id": 3
}
```

---

## Consumer Lambda Logic

### Pseudocode

```python
def process_event(event):
    if event['event_type'] == 'tp_reached':
        handle_tp_reached(event)
    elif event['event_type'] == 'sl_hit':
        handle_sl_hit(event)
    elif event['event_type'] == 'entry_hit':
        handle_entry_hit(event)

def handle_tp_reached(event):
    trade_id = event['trade_id']
    tp_id = event['tp_id']
    price = event['observed_price']
    
    # Idempotency check
    tp = fetch_one("SELECT status_id FROM trade_details WHERE trade_details_id=%s", (tp_id,))
    if tp['status_id'] == 6:  # Already REACHED
        return  # Skip duplicate
    
    # Update TP
    execute("""
        UPDATE trade_details 
        SET status_id = 6, reached_at = NOW(), reached_price = %s
        WHERE trade_details_id = %s AND status_id = 7
    """, (price, tp_id))
    
    # Update trade
    result = execute("""
        UPDATE trade 
        SET reached_tp_count = reached_tp_count + 1,
            last_evaluated_price = %s
        WHERE trade_id = %s
        RETURNING reached_tp_count, (SELECT COUNT(*) FROM trade_details WHERE trade_id = %s)
    """, (price, trade_id, trade_id))
    
    reached = result['reached_tp_count']
    total = result['count']
    
    new_status = 3  # IN PROGRESS
    if reached == total:
        new_status = 1  # WIN
        execute("UPDATE trade SET status_id = 1, qualified_at = NOW() WHERE trade_id = %s", (trade_id,))
    
    # Log event
    execute("""
        INSERT INTO trade_qualification_event 
        (trade_id, event_type, trade_details_id, observed_price, previous_trade_status, new_trade_status, metadata)
        VALUES (%s, 'TP_REACHED', %s, %s, 3, %s, %s)
    """, (trade_id, tp_id, price, new_status, json.dumps({'reached': reached, 'total': total})))
    
    # Notify WebSocket
    enriched_trade = get_enriched_trade(trade_id)
    queue_notification(trade['channel_id'], {
        'type': 'tp_reached',
        'trade': enriched_trade
    })

def handle_sl_hit(event):
    trade_id = event['trade_id']
    price = event['observed_price']
    
    # Check current state
    trade = fetch_one("SELECT status_id, reached_tp_count FROM trade WHERE trade_id = %s", (trade_id,))
    
    if trade['status_id'] in [1, 2, 5]:  # Already terminal
        return
    
    if trade['reached_tp_count'] == 0:
        new_status = 2  # LOSS
    else:
        new_status = 5  # CLOSED
    
    execute("""
        UPDATE trade 
        SET status_id = %s, last_evaluated_price = %s, qualified_at = COALESCE(qualified_at, NOW())
        WHERE trade_id = %s
    """, (new_status, price, trade_id))
    
    # Mark unreached TPs
    execute("""
        UPDATE trade_details 
        SET status_id = 7 
        WHERE trade_id = %s AND status_id IS NULL
    """, (trade_id,))
    
    # Log event
    execute("""
        INSERT INTO trade_qualification_event 
        (trade_id, event_type, observed_price, previous_trade_status, new_trade_status)
        VALUES (%s, %s, %s, %s, %s)
    """, (trade_id, 'TRADE_LOSS' if new_status == 2 else 'TRADE_CLOSED', price, trade['status_id'], new_status))
    
    # Notify
    enriched_trade = get_enriched_trade(trade_id)
    queue_notification(trade['channel_id'], {
        'type': 'trade_closed',
        'trade': enriched_trade,
        'reason': 'stop_loss'
    })
```

---

## Idempotency Guarantees

1. **TP Reached:**
   - Check `trade_details.status_id != 6` before updating
   - Use `WHERE status_id = 7` in UPDATE to make it conditional

2. **Stop Loss Hit:**
   - Check `trade.status_id NOT IN (1,2,5)` before updating
   - Only process if trade is active

3. **SQS Deduplication:**
   - Use message attributes with trade_id + event_type + timestamp
   - Consumer checks DB state before applying changes

4. **Redis Atomic Operations:**
   - ZREM after ZRANGEBYSCORE ensures TP/SL only triggers once
   - Lua script is atomic per asset

---

## Performance Considerations

### Scaling

- **Redis:** Single ElastiCache node (cache.t4g.micro) handles ~10K ops/sec
- **SQS:** Standard queue, no throughput limits
- **Consumer Lambda:** Concurrent executions = SQS batch size × reserved concurrency
- **Price Ingestor:** ECS Fargate task with 0.5 vCPU handles ~1000 ticks/sec

### Optimizations

1. **Batch Processing:**
   - Consumer processes up to 10 SQS messages per invocation
   - Batch DB updates in single transaction

2. **Indexes:**
   - `idx_trade_asset_active` on (asset_id, status_id) for fast filtering
   - `idx_trade_details_status` on (trade_id, status_id) for TP lookups

3. **Redis TTLs:**
   - Price keys expire after 60s (prevent stale data)
   - Trade state cache expires after 1 hour (rebuild on demand)

4. **Selective Evaluation:**
   - Only evaluate trades with status 3 or 4
   - Remove from Redis sorted sets after reaching terminal state

---

## Monitoring & Alerts

### CloudWatch Metrics

```python
# Custom metrics to publish
cloudwatch.put_metric_data(
    Namespace='SafeTrade/TradeQualification',
    MetricData=[
        {'MetricName': 'TradesEvaluated', 'Value': count, 'Unit': 'Count'},
        {'MetricName': 'TPReachedCount', 'Value': tp_count, 'Unit': 'Count'},
        {'MetricName': 'TradeWinCount', 'Value': win_count, 'Unit': 'Count'},
        {'MetricName': 'TradeLossCount', 'Value': loss_count, 'Unit': 'Count'},
        {'MetricName': 'EvaluationLatency', 'Value': latency_ms, 'Unit': 'Milliseconds'},
        {'MetricName': 'SQSBacklog', 'Value': approx_msgs, 'Unit': 'Count'}
    ]
)
```

### Alarms

1. **SQS Backlog > 100:** Scale consumer concurrency
2. **Evaluation Latency > 500ms:** Investigate Redis performance
3. **TP Reached Rate = 0 for 5 min:** Check price ingestor
4. **Consumer Errors > 5%:** Check DB connections

---

## Deployment Strategy

### Phase 1: Infrastructure (Week 1)
- Deploy ElastiCache Redis cluster
- Create SQS queue and DLQ
- Deploy migration SQL to add columns

### Phase 2: Ingestor (Week 2)
- Implement price ingestor Lambda/ECS
- Connect to Live-Rates WebSocket
- Publish prices to Redis
- Test with sample assets

### Phase 3: Evaluator (Week 3)
- Implement Lua evaluation script
- Deploy trade sync job (populate Redis sorted sets)
- Test evaluation logic with historical data

### Phase 4: Consumer (Week 4)
- Implement event consumer Lambda
- Deploy with feature flag `FEATURE_TRADE_QUALIFICATION=false`
- Test end-to-end with canary trades (10% of new trades)

### Phase 5: Rollout (Week 5)
- Enable for 50% of trades
- Monitor metrics for 48 hours
- Full rollout if metrics healthy

---

## Feature Flag

```yaml
# template.yaml
Globals:
  Function:
    Environment:
      Variables:
        FEATURE_TRADE_QUALIFICATION: "true"  # or "false"
        QUALIFICATION_SAMPLE_RATE: "1.0"     # 0.0 - 1.0
```

Consumer checks flag:
```python
if os.environ.get('FEATURE_TRADE_QUALIFICATION') != 'true':
    return {'statusCode': 200, 'body': 'Feature disabled'}

sample_rate = float(os.environ.get('QUALIFICATION_SAMPLE_RATE', '1.0'))
if random.random() > sample_rate:
    return  # Skip this trade
```

---

## Testing Plan

### Unit Tests
- BUY TP reached (single, multiple, all)
- SELL TP reached
- BUY stop loss (before any TP, after some TPs)
- SELL stop loss
- Entry hit transitions
- Idempotency (duplicate events)
- Edge cases (price == TP, price == SL, gaps)

### Integration Tests
- End-to-end: Tick → Redis → Evaluation → SQS → Consumer → DB
- Redis Lua script correctness
- SQS batch processing
- WebSocket notification delivery

### Load Tests
- 1000 concurrent trades per asset
- 100 price ticks/second
- Measure: latency, throughput, error rate

---

## Rollback Plan

1. Set `FEATURE_TRADE_QUALIFICATION=false`
2. Drain SQS queue (wait for in-flight messages)
3. Optionally: Delete Redis keys to free memory
4. Keep DB changes (columns, events table) for future retry

---

## Future Enhancements

1. **Partial Closes:** Support reducing stake at each TP
2. **Trailing Stop Loss:** Dynamic SL adjustment
3. **Time-based Expiry:** Auto-close trades after N days
4. **Manual Close API:** Allow trader to close before all TPs
5. **PnL Calculation:** Compute profit/loss on close
6. **Advanced Metrics:** Win rate by asset, by trader, by channel
7. **Historical Replay:** Backfill qualification for old trades

---

## References

- [AWS ElastiCache Redis](https://docs.aws.amazon.com/AmazonElastiCache/latest/red-ug/)
- [Redis Sorted Sets](https://redis.io/docs/data-types/sorted-sets/)
- [Lua Scripting in Redis](https://redis.io/docs/manual/programmability/eval-intro/)
- [AWS SQS Best Practices](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-best-practices.html)
- [Live-Rates API Documentation](https://live-rates.com/documentation)
