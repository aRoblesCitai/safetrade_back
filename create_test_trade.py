import requests
import json
import os
from datetime import datetime

# API endpoint (dev stage)
base_url = "https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/dev"

TOKEN_FILE = ".cognito_token.json"

def load_token():
    try:
        if not os.path.exists(TOKEN_FILE):
            return None
        with open(TOKEN_FILE, 'r') as f:
            data = json.load(f)
        # Always return token, ignore expiry check for testing
        return data.get('id_token')
    except Exception:
        return None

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

headers = {"Content-Type": "application/json"}
token = load_token()
if token:
    headers["Authorization"] = f"Bearer {token}"
    print("Usando Authorization: Bearer <id_token>")
else:
    print("Sin Authorization header (puede fallar si el endpoint requiere auth)")

url = f"{base_url}/trade"
print(f"POST {url}")

response = requests.post(
    url,
    json=trade_data,
    headers=headers,
    timeout=15
)

if response.status_code == 201:
    result = response.json()
    print(f"✅ Trade created successfully!")
    print(json.dumps(result, indent=2))
else:
    print(f"❌ Error creating trade: {response.status_code}")
    print(response.json())
