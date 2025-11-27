import os
import json
import psycopg2
import boto3

# Get DB credentials from Secrets Manager
sm = boto3.client('secretsmanager', region_name='us-east-1')
secret_arn = 'arn:aws:secretsmanager:us-east-1:355202574237:secret:safetrade-db-credentials-joQpo9'

try:
    resp = sm.get_secret_value(SecretId=secret_arn)
    secret = json.loads(resp['SecretString'])
    
    # Connect to DB
    conn = psycopg2.connect(
        host=secret['host'],
        port=secret.get('port', 5432),
        dbname=secret['dbname'],
        user=secret['username'],
        password=secret['password']
    )
    
    print("Connected to database")
    
    # Query trade_details for trade 130
    cursor = conn.cursor()
    cursor.execute("""
        SELECT td.trade_details_id, td.take_profit, td.status_id, s.status_name
        FROM trade_details td
        JOIN status s ON td.status_id = s.status_id
        WHERE td.trade_id = 130
        ORDER BY td.take_profit
    """)
    
    rows = cursor.fetchall()
    
    print(f"\nTrade 130 has {len(rows)} take profits:")
    for row in rows:
        print(f"  TP ID: {row[0]}, Price: {row[1]}, Status: {row[3]} (ID: {row[2]})")
    
    # Also check the trade itself
    cursor.execute("""
        SELECT t.trade_id, t.action, t.entry_price, t.stop_loss, t.status_id, s.status_name
        FROM trade t
        JOIN status s ON t.status_id = s.status_id
        WHERE t.trade_id = 130
    """)
    
    trade = cursor.fetchone()
    if trade:
        print(f"\nTrade 130 details:")
        print(f"  Action: {trade[1]}")
        print(f"  Entry: {trade[2]}")
        print(f"  Stop Loss: {trade[3]}")
        print(f"  Status: {trade[5]} (ID: {trade[4]})")
    
    cursor.close()
    conn.close()
    
except Exception as e:
    print(f"Error: {e}")
