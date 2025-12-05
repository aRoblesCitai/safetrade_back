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
        # Count active trades
        cur.execute("SELECT COUNT(*) FROM trade WHERE status_id = 1;")
        active_count = cur.fetchone()['count']
        print(f"\n=== Active Trades: {active_count} ===\n")
        
        # Get details of active trades
        cur.execute("""
            SELECT t.trade_id, t.channel_id, t.action, 
                   a.asset_name, t.entry_price, t.stop_loss,
                   t.created_at
            FROM trade t
            LEFT JOIN asset a ON t.asset_id = a.asset_id
            --WHERE t.status_id = 1
            ORDER BY t.created_at DESC
            LIMIT 10;
        """)
        
        trades = cur.fetchall()
        for trade in trades:
            print(f"Trade {trade['trade_id']}: {trade['action']} {trade['asset_name']}")
            print(f"  Entry: {trade['entry_price']}, SL: {trade['stop_loss']}")
            print(f"  Created: {trade['created_at']}")
            print()
        
        # Check what symbols are being tracked in Redis
        cur.execute("""
            SELECT DISTINCT a.asset_name
            FROM trade t
            JOIN asset a ON t.asset_id = a.asset_id
            WHERE t.status_id = 1;
        """)
        
        symbols = [row['asset_name'] for row in cur.fetchall()]
        print(f"Symbols being tracked: {symbols}")
    
    conn.close()

if __name__ == '__main__':
    main()
