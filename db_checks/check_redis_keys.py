import redis

# Connect to Redis
redis_client = redis.Redis(
    host='saf-re-181xg8g04v05j.ktpilx.0001.use1.cache.amazonaws.com',
    port=6379,
    db=0,
    decode_responses=True
)

print("=== Checking Redis Keys ===\n")

# Check TP levels
tp_keys = redis_client.keys('tp_levels:*')
print(f"TP Level Keys ({len(tp_keys)}):")
for key in sorted(tp_keys):
    members = redis_client.zrange(key, 0, -1, withscores=True)
    print(f"  {key}:")
    for member, score in members:
        print(f"    {member} -> {score}")

print()

# Check SL levels
sl_keys = redis_client.keys('sl_levels:*')
print(f"SL Level Keys ({len(sl_keys)}):")
for key in sorted(sl_keys):
    members = redis_client.zrange(key, 0, -1, withscores=True)
    print(f"  {key}:")
    for member, score in members:
        print(f"    {member} -> {score}")

print()

# Check price keys
price_keys = redis_client.keys('price:*')
print(f"Price Keys ({len(price_keys)}):")
for key in sorted(price_keys)[:10]:  # Show first 10
    price_data = redis_client.hgetall(key)
    if price_data:
        symbol = price_data.get('symbol', 'unknown')
        price = price_data.get('price', 'N/A')
        print(f"  {key}: {symbol} = {price}")
if len(price_keys) > 10:
    print(f"  ... and {len(price_keys) - 10} more")

print("\n=== Done ===")
