# Trade Qualification System - Deployment Guide

## Overview

Automated system for qualifying trades based on real-time market prices.

**Components:**
1. **Price Ingestor (ECS):** Connects to Live-Rates WebSocket, publishes to Redis
2. **Redis (ElastiCache):** Stores prices and TP/SL levels for fast evaluation
3. **Lua Evaluator:** Runs in Redis to detect TP/SL crosses
4. **SQS Queue:** Buffers qualification events
5. **Consumer Lambda:** Processes events, updates DB, sends notifications
6. **Sync Lambda:** Populates Redis with active trades (scheduled)

---

## Prerequisites

- ✅ Database migration executed (`sql/add_trade_qualification.sql`)
- AWS CLI configured with `safetrade` profile
- Docker installed (for price ingestor)
- Live-Rates API key: `01b38f5805`

---

## Deployment Steps

### Step 1: Run Database Migration

```powershell
psql -h safetrade-db.c43gy0gwqdcl.us-east-1.rds.amazonaws.com -p 5432 -U postgres -d db -f sql/add_trade_qualification.sql
```

Verify:
```sql
SELECT column_name FROM information_schema.columns 
WHERE table_name = 'trade' AND column_name IN ('qualified_at', 'last_evaluated_price', 'reached_tp_count');
```

### Step 2: Merge Infrastructure to Main Template

**Option A: Merge into `template.yaml`**

Copy contents of `template-qualification.yaml` into `template.yaml` under `Resources` section.

**Option B: Deploy as Nested Stack (Recommended for modularity)**

Keep `template-qualification.yaml` separate and reference it from main stack.

### Step 3: Deploy Infrastructure

```powershell
# Build Lambda functions
sam build --parallel

# Deploy with qualification resources
sam deploy --config-file samconfig.toml --config-env default --profile safetrade --no-confirm-changeset --parameter-overrides Environment=dev
```

**What gets created:**
- ElastiCache Redis cluster (cache.t4g.micro)
- SQS queue + DLQ
- QualificationConsumerFunction Lambda
- TradeSyncFunction Lambda
- Security groups and IAM roles

**Expected time:** 10-15 minutes (Redis cluster takes longest)

### Step 4: Build and Push Price Ingestor Docker Image

```powershell
cd src/qualification/ingestor

# Run build script
.\build-push.ps1
```

This will:
1. Create ECR repository if needed
2. Build Docker image
3. Push to ECR

**Manual alternative:**
```powershell
aws ecr create-repository --repository-name safetrade-price-ingestor --region us-east-1 --profile safetrade

$ACCOUNT_ID = (aws sts get-caller-identity --profile safetrade --query Account --output text)
aws ecr get-login-password --region us-east-1 --profile safetrade | docker login --username AWS --password-stdin "$ACCOUNT_ID.dkr.ecr.us-east-1.amazonaws.com"

docker build -t safetrade-price-ingestor .
docker tag safetrade-price-ingestor:latest "$ACCOUNT_ID.dkr.ecr.us-east-1.amazonaws.com/safetrade-price-ingestor:latest"
docker push "$ACCOUNT_ID.dkr.ecr.us-east-1.amazonaws.com/safetrade-price-ingestor:latest"
```

### Step 5: Create ECS Cluster and Service (Manual)

**Note:** ECS service not included in SAM template due to WebSocket connection requirements.

```powershell
# Create ECS cluster
aws ecs create-cluster --cluster-name safetrade-qualification --region us-east-1 --profile safetrade

# Get stack outputs for configuration
$REDIS_HOST = (aws cloudformation describe-stacks --stack-name safetrade --profile safetrade --query "Stacks[0].Outputs[?OutputKey=='RedisEndpoint'].OutputValue" --output text)
$SQS_URL = (aws cloudformation describe-stacks --stack-name safetrade --profile safetrade --query "Stacks[0].Outputs[?OutputKey=='TradeQualificationQueueUrl'].OutputValue" --output text)

# Create ECS service (use AWS Console or CLI)
# - Task Definition: safetrade-price-ingestor
# - Desired count: 1
# - Launch type: FARGATE
# - VPC: vpc-03d6f82bb7119834a
# - Subnets: Same as Lambda (subnet-0770a47f0efcc6e85, etc.)
# - Security Group: Allow outbound to Redis (6379) and internet (443 for WebSocket)
# - Environment variables: REDIS_HOST, REDIS_PORT, SQS_QUEUE_URL, LIVE_RATES_API_KEY
```

### Step 6: Initial Trade Sync

Manually invoke TradeSyncFunction to populate Redis with existing active trades:

```powershell
aws lambda invoke --function-name safetrade-TradeSync --profile safetrade response.json
Get-Content response.json
```

Expected output:
```json
{"statusCode": 200, "body": "Sync complete"}
```

Check CloudWatch logs:
```powershell
aws logs tail /aws/lambda/safetrade-TradeSync --since 5m --profile safetrade --follow
```

### Step 7: Verify Setup

**Check Redis connectivity:**
```powershell
# From within VPC (use Lambda console test or EC2 instance)
redis-cli -h $REDIS_HOST -p 6379 PING
# Expected: PONG
```

**Check SQS queue:**
```powershell
aws sqs get-queue-attributes --queue-url $SQS_URL --attribute-names All --profile safetrade --query "Attributes.{Messages:ApproximateNumberOfMessages,InFlight:ApproximateNumberOfMessagesNotVisible}"
```

**Check Consumer Lambda logs:**
```powershell
aws logs tail /aws/lambda/safetrade-QualificationConsumer --since 10m --profile safetrade --follow
```

**Check ECS task logs:**
```powershell
aws logs tail /ecs/safetrade-price-ingestor --since 10m --profile safetrade --follow
```

---

## Testing

### Test 1: Create Trade and Verify Redis Population

1. Create a new trade via POST /trade endpoint
2. Wait 5 minutes for sync or manually invoke TradeSyncFunction
3. Check Redis:

```bash
# From Lambda console or EC2 in VPC
redis-cli -h $REDIS_HOST

# Check TP levels for asset (example: asset_id=3, BUY)
ZRANGE tp_levels:3:BUY 0 -1 WITHSCORES

# Check SL levels
ZRANGE sl_levels:3:BUY 0 -1 WITHSCORES
```

### Test 2: Simulate Price Tick (Manual Event)

Send test event to SQS manually:

```powershell
$MESSAGE = @{
    event_type = "tp_reached"
    trade_id = 123
    tp_id = 456
    tp_level = 1.2500
    observed_price = 1.2501
    action = "BUY"
    timestamp = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()
    asset_id = 3
} | ConvertTo-Json

aws sqs send-message --queue-url $SQS_URL --message-body $MESSAGE --profile safetrade
```

Check consumer processes it:
```powershell
aws logs tail /aws/lambda/safetrade-QualificationConsumer --since 1m --profile safetrade
```

### Test 3: End-to-End with Live Prices

1. Start ECS service (price ingestor)
2. Monitor logs for WebSocket connection:
   ```
   Connected to Live-Rates WebSocket
   Subscribing to 5 symbols
   ```
3. Wait for price ticks
4. Check SQS for events
5. Verify DB updates:
   ```sql
   SELECT * FROM trade_qualification_event ORDER BY created_at DESC LIMIT 10;
   SELECT trade_id, status_id, reached_tp_count FROM trade WHERE qualified_at IS NOT NULL;
   ```

---

## Monitoring

### CloudWatch Dashboards

Create dashboard with:
- SQS queue depth
- Consumer Lambda invocations, errors, duration
- Sync Lambda success rate
- ECS task CPU/memory utilization
- Redis CPU/memory utilization

### Alarms

```powershell
# SQS backlog alarm
aws cloudwatch put-metric-alarm `
  --alarm-name safetrade-qualification-queue-backlog `
  --metric-name ApproximateNumberOfMessagesVisible `
  --namespace AWS/SQS `
  --statistic Average `
  --period 300 `
  --evaluation-periods 2 `
  --threshold 100 `
  --comparison-operator GreaterThanThreshold `
  --dimensions Name=QueueName,Value=safetrade-trade-qualification-events `
  --profile safetrade

# Consumer errors alarm
aws cloudwatch put-metric-alarm `
  --alarm-name safetrade-qualification-consumer-errors `
  --metric-name Errors `
  --namespace AWS/Lambda `
  --statistic Sum `
  --period 300 `
  --evaluation-periods 1 `
  --threshold 5 `
  --comparison-operator GreaterThanThreshold `
  --dimensions Name=FunctionName,Value=safetrade-QualificationConsumer `
  --profile safetrade
```

### Custom Metrics

Consumer Lambda publishes:
- `SafeTrade/TradeQualification/Processed`
- `SafeTrade/TradeQualification/TpReached`
- `SafeTrade/TradeQualification/SlHit`
- `SafeTrade/TradeQualification/EntryHit`
- `SafeTrade/TradeQualification/Errors`

Query in CloudWatch Metrics:
```
Namespace: SafeTrade/TradeQualification
```

---

## Cost Estimate (Monthly, Development)

| Resource | Configuration | Cost |
|----------|---------------|------|
| ElastiCache Redis | cache.t4g.micro, 1 node | ~$11 |
| SQS | 1M requests | ~$0.40 |
| Lambda (Consumer) | 100K invocations, 512MB | ~$1 |
| Lambda (Sync) | 8,640 invocations/month | ~$0.20 |
| ECS Fargate | 0.25 vCPU, 0.5 GB, continuous | ~$9 |
| Data Transfer | Minimal (within VPC) | ~$1 |
| **Total** | | **~$22.60/month** |

**Production scaling:**
- Redis: cache.t4g.small (~$22/mo) for higher throughput
- ECS: 0.5 vCPU, 1 GB (~$18/mo) for more assets
- NAT Gateway if using private subnets (~$32/mo + data)

---

## Troubleshooting

### Issue: Consumer not processing events

**Check:**
1. SQS queue has messages?
   ```
   aws sqs get-queue-attributes --queue-url $SQS_URL --attribute-names All --profile safetrade
   ```
2. Consumer Lambda has SQS trigger enabled?
   ```
   aws lambda list-event-source-mappings --function-name safetrade-QualificationConsumer --profile safetrade
   ```
3. Lambda has VPC access to DB?
   - Check security group allows PostgreSQL (5432)
   - Check CloudWatch logs for connection errors

### Issue: Redis connection timeout

**Check:**
1. Lambda security group allows outbound to Redis (6379)
2. Redis security group allows inbound from Lambda SG
3. Subnets are correct (same as Lambda)
4. Redis endpoint correct in env vars

Test from Lambda:
```python
import redis
r = redis.Redis(host='REDIS_HOST', port=6379)
print(r.ping())  # Should print True
```

### Issue: Price ingestor not connecting

**Check:**
1. ECS task has internet access (for WebSocket)
   - Public subnet with IGW route, OR
   - Private subnet with NAT Gateway route
2. API key correct
3. Container logs in CloudWatch

### Issue: Trades not syncing to Redis

**Check:**
1. TradeSyncFunction has correct DB credentials
2. Active trades exist in DB:
   ```sql
   SELECT COUNT(*) FROM trade WHERE status_id IN (3,4);
   ```
3. Lambda can connect to Redis
4. Check logs for errors

---

## Rollback

If issues arise:

1. **Disable feature flag:**
   ```powershell
   # Update env var
   aws lambda update-function-configuration `
     --function-name safetrade-QualificationConsumer `
     --environment "Variables={FEATURE_TRADE_QUALIFICATION=false,...}" `
     --profile safetrade
   ```

2. **Stop ECS service:**
   ```powershell
   aws ecs update-service --cluster safetrade-qualification --service price-ingestor --desired-count 0 --profile safetrade
   ```

3. **Drain SQS queue:**
   ```powershell
   aws sqs purge-queue --queue-url $SQS_URL --profile safetrade
   ```

4. **Keep infrastructure for future retry** (Redis, SQS, Lambdas)
   - DB changes are additive (no data loss)
   - Can re-enable when issues resolved

---

## Next Steps

1. ✅ Deploy infrastructure
2. ✅ Test with sample trade
3. ⏭️ Add asset_id lookup from symbol in ingestor
4. ⏭️ Implement WebSocket notification payload mapping
5. ⏭️ Add unit tests for consumer logic
6. ⏭️ Create load test script
7. ⏭️ Set up production environment with private subnets

---

## Support

- Documentation: `docs/TRADE_QUALIFICATION.md`
- Architecture: See diagrams in docs
- Code: `src/qualification/`
- SQL: `sql/add_trade_qualification.sql`
