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
        # Get trades from channel 6
        cur.execute("""
            SELECT t.trade_id, t.channel_id, t.action, t.entry_price, t.stop_loss, 
                   s.status_name, a.asset_name
            FROM public.trade t
            LEFT JOIN public.status s ON t.status_id = s.status_id
            LEFT JOIN public.asset a ON t.asset_id = a.asset_id
            WHERE t.channel_id = 6
            ORDER BY t.trade_id DESC
            LIMIT 10;
        """)
        trades = cur.fetchall()
        
        print(f"\n=== Trades del canal 6 ===")
        if not trades:
            print("No hay trades en canal 6")
        else:
            for trade in trades:
                print(f"Trade ID: {trade['trade_id']}, Status: {trade['status_name']}, "
                      f"Asset: {trade['asset_name']}, Entry: {trade['entry_price']}")
        
        # Get status IDs for reference
        cur.execute("SELECT status_id, status_name FROM public.status ORDER BY status_id;")
        statuses = cur.fetchall()
        print(f"\n=== Status disponibles ===")
        for s in statuses:
            print(f"ID {s['status_id']}: {s['status_name']}")
    
    conn.close()

if __name__ == "__main__":
    main()
