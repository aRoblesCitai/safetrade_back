import requests
import json

# API endpoint
base_url = "https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com"

# Create a new trade
trade_data = {
    "channel_id": 6,
    "trade_type_id": 2,
    "product_id": 1,
    "action": "BUY",
    "confidence": 85,
    "stake": 100,
    "description": "Test trade for qualification system - BTCUSD at current price",
    "entry_price": "92000",  # Close to current BTC price
    "stop_loss": "90000",     # 2k below entry
    "asset_id": 390,          # BTC_USD
    "trader_id": 1,
    "take_profits": [
        {
            "take_profit": "94000",  # First TP: 2k above entry
            "status_id": 3           # Active
        },
        {
            "take_profit": "96000",  # Second TP: 4k above entry  
            "status_id": 3           # Active
        }
    ]
}

print("Creating test trade...")
print(f"Entry: {trade_data['entry_price']}")
print(f"Stop Loss: {trade_data['stop_loss']}")
print(f"TP1: {trade_data['take_profits'][0]['take_profit']}")
print(f"TP2: {trade_data['take_profits'][1]['take_profit']}")
print()

response = requests.post(
    f"{base_url}/trade",
    json=trade_data,
    headers={"Content-Type": "application/json"}
)

if response.status_code == 200:
    result = response.json()
    print(f"✅ Trade created successfully!")
    print(json.dumps(result, indent=2))
else:
    print(f"❌ Error creating trade: {response.status_code}")
    print(response.text)
