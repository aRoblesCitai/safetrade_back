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
        # Get trade 140 with PnL percent
        cur.execute("""
            SELECT t.trade_id, t.channel_id, t.action, t.entry_price, t.stop_loss, 
                   t.pnl_percent, s.status_name, a.asset_name, t.status_id
            FROM public.trade t
            LEFT JOIN public.status s ON t.status_id = s.status_id
            LEFT JOIN public.asset a ON t.asset_id = a.asset_id
            WHERE t.trade_id = 140;
        """)
        trade = cur.fetchone()
        
        if trade:
            print("\n" + "="*70)
            print("TRADE 140 - PnL VERIFICATION")
            print("="*70)
            print(f"Trade ID: {trade['trade_id']}")
            print(f"Channel: {trade['channel_id']}")
            print(f"Status: {trade['status_name']} (ID: {trade['status_id']})")
            print(f"Asset: {trade['asset_name']}")
            print(f"Action: {trade['action']}")
            print(f"Entry Price: {trade['entry_price']}")
            print(f"Stop Loss: {trade['stop_loss']}")
            print(f"\n{'PnL PERCENT:':<20} {trade['pnl_percent']}")
            
            if trade['pnl_percent'] is not None:
                print(f"\n✅ PnL Percent Successfully Persisted!")
                print(f"   Value: {float(trade['pnl_percent']):.4f}%")
                
                # Verify calculation
                entry = float(trade['entry_price'])
                pnl = float(trade['pnl_percent'])
                if trade['action'] == 'BUY':
                    # BUY: (close - entry) / entry * 100 = pnl
                    # close = entry + (pnl / 100 * entry)
                    close = entry * (1 + pnl / 100)
                    print(f"   Implied Close Price (BUY): {close:.2f}")
                else:
                    # SELL: (entry - close) / entry * 100 = pnl
                    # close = entry - (pnl / 100 * entry)
                    close = entry * (1 - pnl / 100)
                    print(f"   Implied Close Price (SELL): {close:.2f}")
            else:
                print(f"\n⚠️  PnL Percent is NULL")
        
        # Get take profits
        cur.execute("""
            SELECT trade_details_id, take_profit, status_name
            FROM public.trade_details
            LEFT JOIN public.status ON trade_details.status_id = status.status_id
            WHERE trade_id = 140
            ORDER BY take_profit ASC;
        """)
        details = cur.fetchall()
        
        print(f"\n{'Take Profits (%):':<20} {len(details)}")
        for detail in details:
            print(f"  TP ID {detail['trade_details_id']}: {detail['take_profit']} - {detail['status_name']}")
        
        print("\n" + "="*70)
    
    conn.close()

if __name__ == "__main__":
    main()
