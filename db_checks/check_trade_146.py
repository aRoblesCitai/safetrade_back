import boto3
import json
import psycopg2
import psycopg2.extras

# Get DB credentials from Secrets Manager
session = boto3.Session(profile_name='safetrade')
sm = session.client('secretsmanager')
secret = sm.get_secret_value(SecretId='safetrade-db-credentials')
db_creds = json.loads(secret['SecretString'])

# Connect to database
conn = psycopg2.connect(
    host='safetrade-db.c43gy0gwqdcl.us-east-1.rds.amazonaws.com',
    port=5432,
    database=db_creds['dbname'],
    user=db_creds['username'],
    password=db_creds['password']
)

cursor = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)

# Get trade 146 details
cursor.execute("""
    SELECT 
        t.trade_id,
        t.asset_id,
        a.asset_name,
        t.action,
        t.entry_price,
        t.stop_loss,
        t.status_id,
        s.status_name,
        t.entry_hit_at,
        t.created_at,
        t.updated_at
    FROM trade t
    JOIN asset a ON t.asset_id = a.asset_id
    JOIN status s ON t.status_id = s.status_id
    WHERE t.trade_id = 146
""")

trade = cursor.fetchone()

if trade:
    print(f"\n=== Trade 146 Details ===")
    print(f"Asset: {trade['asset_name']} (ID: {trade['asset_id']})")
    print(f"Action: {trade['action']}")
    print(f"Entry Price: {trade['entry_price']}")
    print(f"Stop Loss: {trade['stop_loss']}")
    print(f"Status: {trade['status_name']} (ID: {trade['status_id']})")
    print(f"Entry Hit At: {trade['entry_hit_at']}")
    print(f"Created At: {trade['created_at']}")
    print(f"Updated At: {trade['updated_at']}")
    
    # Get trade details (TPs)
    cursor.execute("""
        SELECT 
            td.trade_details_id,
            td.take_profit,
            td.status_id,
            s.status_name,
            td.reached_at,
            td.reached_price
        FROM trade_details td
        JOIN status s ON td.status_id = s.status_id
        WHERE td.trade_id = 146
        ORDER BY td.take_profit
    """)
    
    details = cursor.fetchall()
    print(f"\n=== Take Profits ({len(details)}) ===")
    for td in details:
        print(f"TP ID {td['trade_details_id']}: {td['take_profit']} - {td['status_name']} (ID: {td['status_id']})")
        if td['reached_at']:
            print(f"  Reached at: {td['reached_at']} @ price {td['reached_price']}")
else:
    print("Trade 146 not found")

cursor.close()
conn.close()
