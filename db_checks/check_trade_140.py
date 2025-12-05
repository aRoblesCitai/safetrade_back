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
        # Get trade 140 with details
        cur.execute("""
            SELECT t.trade_id, t.channel_id, t.action, t.entry_price, t.stop_loss, 
                   s.status_name, a.asset_name, t.status_id
            FROM public.trade t
            LEFT JOIN public.status s ON t.status_id = s.status_id
            LEFT JOIN public.asset a ON t.asset_id = a.asset_id
            WHERE t.trade_id = 140;
        """)
        trade = cur.fetchone()
        
        if trade:
            print(f"\n=== Trade 140 ===")
            print(f"Channel: {trade['channel_id']}, Status: {trade['status_name']} (ID: {trade['status_id']})")
            print(f"Asset: {trade['asset_name']}, Action: {trade['action']}")
            print(f"Entry: {trade['entry_price']}, SL: {trade['stop_loss']}")
            
            # Get trade_details
            cur.execute("""
                SELECT td.trade_details_id, td.take_profit, s.status_name, td.status_id
                FROM public.trade_details td
                LEFT JOIN public.status s ON td.status_id = s.status_id
                WHERE td.trade_id = 140
                ORDER BY td.trade_details_id;
            """)
            details = cur.fetchall()
            
            if details:
                print(f"\n=== Take Profits ({len(details)}) ===")
                for d in details:
                    print(f"  TP ID: {d['trade_details_id']}, Price: {d['take_profit']}, Status: {d['status_name']} (ID: {d['status_id']})")
            else:
                print("\nNo take profits found for trade 140")
        else:
            print("Trade 140 not found")
    
    conn.close()

if __name__ == "__main__":
    main()
