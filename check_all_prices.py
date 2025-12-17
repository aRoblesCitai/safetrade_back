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
        # Get trade 140 with all price fields
        cur.execute("""
            SELECT trade_id, action, entry_price, stop_loss, last_evaluated_price, pnl_percent
            FROM public.trade
            WHERE trade_id = 140;
        """)
        trade = cur.fetchone()
        
        if trade:
            print("\n" + "="*70)
            print("TRADE 140 - ALL PRICE FIELDS")
            print("="*70)
            print(f"Trade ID: {trade['trade_id']}")
            print(f"Action: {trade['action']}")
            print(f"Entry Price: {trade['entry_price']}")
            print(f"Stop Loss: {trade['stop_loss']}")
            print(f"Last Evaluated Price: {trade['last_evaluated_price']}")
            print(f"PnL Percent: {trade['pnl_percent']}")
            
            # Verify the calculation
            if trade['last_evaluated_price'] and trade['entry_price']:
                entry = float(trade['entry_price'])
                lep = float(trade['last_evaluated_price'])
                action = trade['action']
                
                if action == 'BUY':
                    calc_pnl = (lep - entry) / entry * 100
                else:
                    calc_pnl = (entry - lep) / entry * 100
                
                print(f"\nCalculated PnL from LEP: {calc_pnl:.4f}%")
                print(f"Database PnL: {float(trade['pnl_percent']):.4f}%")
                print(f"Match: {'✅' if abs(calc_pnl - float(trade['pnl_percent'])) < 0.01 else '❌'}")
        
        print("\n" + "="*70)
    
    conn.close()

if __name__ == "__main__":
    main()
