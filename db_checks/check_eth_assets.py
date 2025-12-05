import boto3
import json
import psycopg2
import psycopg2.extras

# Get DB credentials
session = boto3.Session(profile_name='safetrade')
sm = session.client('secretsmanager')
secret = sm.get_secret_value(SecretId='safetrade-db-credentials')
db_creds = json.loads(secret['SecretString'])

# Connect
conn = psycopg2.connect(
    host='safetrade-db.c43gy0gwqdcl.us-east-1.rds.amazonaws.com',
    port=5432,
    database=db_creds['dbname'],
    user=db_creds['username'],
    password=db_creds['password']
)

cursor = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)

# Find all ETH related assets
cursor.execute("""
    SELECT asset_id, asset_name, asset_type_id
    FROM asset
    WHERE asset_name LIKE '%ETH%'
    ORDER BY asset_id
""")

assets = cursor.fetchall()

print("\n=== ETH Related Assets ===")
for asset in assets:
    print(f"ID {asset['asset_id']}: {asset['asset_name']} (type {asset['asset_type_id']})")

cursor.close()
conn.close()
