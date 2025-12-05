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
        # Get active WebSocket connections for channel 6
        cur.execute("""
            SELECT connection_id, user_id, channel_id, connected_at, last_ping
            FROM ws_connections
            WHERE channel_id = 6
            AND last_ping > NOW() - INTERVAL '2 hours'
            ORDER BY connected_at DESC;
        """)
        connections = cur.fetchall()
        
        print(f"\n=== Active WebSocket Connections for Channel 6 ===")
        if not connections:
            print("No active connections")
        else:
            for conn_rec in connections:
                print(f"Connection ID: {conn_rec['connection_id']}")
                print(f"  User: {conn_rec['user_id']}, Connected: {conn_rec['connected_at']}, Last Ping: {conn_rec['last_ping']}")
        
        # Check trade_qualification_event table
        cur.execute("""
            SELECT event_id, trade_id, event_type, observed_price, 
                   new_trade_status, created_at
            FROM trade_qualification_event
            WHERE trade_id = 140
            ORDER BY created_at DESC
            LIMIT 5;
        """)
        events = cur.fetchall()
        
        print(f"\n=== Recent Qualification Events for Trade 140 ===")
        if not events:
            print("No qualification events recorded")
        else:
            for evt in events:
                print(f"Event {evt['event_id']}: {evt['event_type']}, Price: {evt['observed_price']}, Status: {evt['new_trade_status']}, Time: {evt['created_at']}")
    
    conn.close()

if __name__ == "__main__":
    main()
