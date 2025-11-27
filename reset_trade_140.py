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
    
    with conn.cursor() as cur:
        # Reset trade 140 to IN_PROGRESS status
        cur.execute("""
            UPDATE public.trade 
            SET status_id = 3, 
                reached_tp_count = 0,
                last_evaluated_price = NULL,
                qualified_at = NULL
            WHERE trade_id = 140;
        """)
        
        # Reset TPs to NOT_REACHED
        cur.execute("""
            UPDATE public.trade_details 
            SET status_id = 7,
                reached_at = NULL,
                reached_price = NULL
            WHERE trade_id = 140;
        """)
        
        conn.commit()
        print("✅ Trade 140 reset to IN_PROGRESS with NOT_REACHED TPs")
        
        # Verify
        cur.execute("""
            SELECT t.trade_id, s.status_name as trade_status,
                   t.reached_tp_count
            FROM public.trade t
            LEFT JOIN public.status s ON t.status_id = s.status_id
            WHERE t.trade_id = 140;
        """)
        trade = cur.fetchone()
        print(f"Trade 140: Status={trade[1]}, Reached TPs={trade[2]}")
        
        cur.execute("""
            SELECT td.trade_details_id, td.take_profit, s.status_name
            FROM public.trade_details td
            LEFT JOIN public.status s ON td.status_id = s.status_id
            WHERE td.trade_id = 140
            ORDER BY td.trade_details_id;
        """)
        details = cur.fetchall()
        print(f"\nTake Profits:")
        for d in details:
            print(f"  TP ID: {d[0]}, Price: {d[1]}, Status: {d[2]}")
    
    conn.close()

if __name__ == "__main__":
    main()
