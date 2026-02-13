import os
import json
import boto3
import psycopg2
import psycopg2.extras

def get_db_credentials():
    secret_arn = "arn:aws:secretsmanager:us-east-1:355202574237:secret:safetrade-db-credentials-joQpo9"
    session = boto3.session.Session(profile_name='safetrade')
    client = session.client('secretsmanager', region_name='us-east-1')
    response = client.get_secret_value(SecretId=secret_arn)
    return json.loads(response['SecretString'])

def main():
    creds = get_db_credentials()
    conn = psycopg2.connect(
        host="safetrade-db.c43gy0gwqdcl.us-east-1.rds.amazonaws.com",
        port=5432,
        database=creds['dbname'],
        user=creds['username'],
        password=creds['password']
    )
    
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        # Get full trade details
        cur.execute("""
            SELECT 
                t.trade_id, 
                t.channel_id,
                ch.trader_id,
                t.entry_price,
                t.pnl_percent,
                t.portfolio_impact,
                t.stake,
                t.status_id,
                s.status_name
            FROM public.trade t
            LEFT JOIN public.channel ch ON t.channel_id = ch.channel_id
            LEFT JOIN public.status s ON t.status_id = s.status_id
            WHERE t.trade_id = 162;
        """)
        trade = cur.fetchone()
        
        if trade:
            print(f"\n=== Trade 162 Details ===")
            print(f"Trade ID: {trade['trade_id']}")
            print(f"Channel ID: {trade['channel_id']}")
            print(f"Trader ID: {trade['trader_id']}")
            print(f"Entry Price: {trade['entry_price']}")
            print(f"Stake: {trade['stake']}")
            print(f"PnL %: {trade['pnl_percent']}")
            print(f"Portfolio Impact: {trade['portfolio_impact']}")
            print(f"Status: {trade['status_name']} (ID: {trade['status_id']})")
        else:
            print("Trade 162 not found")
    
    conn.close()

if __name__ == "__main__":
    main()
