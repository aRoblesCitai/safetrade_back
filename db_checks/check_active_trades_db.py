import os
import json
import boto3
import psycopg2
import psycopg2.extras

# Get DB credentials
session = boto3.Session(profile_name='safetrade', region_name='us-east-1')
sm = session.client('secretsmanager')
secret = sm.get_secret_value(SecretId='arn:aws:secretsmanager:us-east-1:355202574237:secret:safetrade-db-credentials-joQpo9')
db_config = json.loads(secret['SecretString'])

# Connect to database
conn = psycopg2.connect(
    host=db_config['host'],
    port=db_config.get('port', 5432),
    dbname=db_config['dbname'],
    user=db_config['username'],
    password=db_config['password']
)

print("=== Checking Active Trades ===\n")

# Query active trades
with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
    cur.execute("""
        SELECT 
            t.trade_id,
            t.asset_id,
            a.asset_name,
            t.action,
            t.entry_price,
            t.stop_loss,
            s.status_name,
            COUNT(td.trade_details_id) as tp_count
        FROM trade t
        JOIN asset a ON t.asset_id = a.asset_id
        JOIN status s ON t.status_id = s.status_id
        LEFT JOIN trade_details td ON t.trade_id = td.trade_id AND td.status_id IN (1, 2, 3)
        --WHERE t.status_id = 1  -- Active trades
        GROUP BY t.trade_id, t.asset_id, a.asset_name, t.action, t.entry_price, t.stop_loss, s.status_name
        ORDER BY t.trade_id DESC
    """)
    
    trades = cur.fetchall()
    
    print(f"Active Trades: {len(trades)}\n")
    
    for trade in trades:
        print(f"Trade ID: {trade['trade_id']}")
        print(f"  Asset: {trade['asset_name']} (ID: {trade['asset_id']})")
        print(f"  Action: {trade['action']}")
        print(f"  Entry: {trade['entry_price']}")
        print(f"  Stop Loss: {trade['stop_loss']}")
        print(f"  Status: {trade['status_name']}")
        print(f"  TP Count: {trade['tp_count']}")
        print()

print("\n=== Checking Trade Details ===\n")

# Check trade details for active trades
with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
    cur.execute("""
        SELECT 
            td.trade_details_id,
            td.trade_id,
            td.take_profit,
            s.status_name,
            td.created_at
        FROM trade_details td
        JOIN trade t ON td.trade_id = t.trade_id
        JOIN status s ON td.status_id = s.status_id
        WHERE t.status_id = 1
          AND td.status_id IN (1, 2, 3)  -- Pending, Partially Hit, Active
        ORDER BY td.trade_id, td.created_at
    """)
    
    details = cur.fetchall()
    
    print(f"Active Trade Details: {len(details)}\n")
    
    for detail in details:
        print(f"Trade Detail ID: {detail['trade_details_id']}")
        print(f"  Trade ID: {detail['trade_id']}")
        print(f"  Take Profit: {detail['take_profit']}")
        print(f"  Status: {detail['status_name']}")
        print()

conn.close()
print("=== Done ===")
