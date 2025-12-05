import boto3
import json
import psycopg2
import psycopg2.extras

# Get DB credentials
session = boto3.Session(profile_name='safetrade', region_name='us-east-1')
sm = session.client('secretsmanager')
secret = sm.get_secret_value(SecretId='arn:aws:secretsmanager:us-east-1:355202574237:secret:safetrade-db-credentials-joQpo9')
db_config = json.loads(secret['SecretString'])

# Connect
conn = psycopg2.connect(
    host=db_config['host'],
    port=db_config.get('port', 5432),
    dbname=db_config['dbname'],
    user=db_config['username'],
    password=db_config['password']
)

print("=== Status Table ===\n")

with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
    cur.execute("SELECT * FROM status ORDER BY status_id")
    statuses = cur.fetchall()
    
    for status in statuses:
        print(f"ID {status['status_id']}: {status['status_name']}")

conn.close()
