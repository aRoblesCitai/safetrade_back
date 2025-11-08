import os, json, boto3, psycopg2
_sm = boto3.client('secretsmanager')
_pg_conn = None
def _get_db_cfg():
    sec = _sm.get_secret_value(SecretId=os.environ['DB_SECRET_ARN'])
    return json.loads(sec['SecretString'])
def _pg():
    global _pg_conn
    if _pg_conn and _pg_conn.closed == 0:
        return _pg_conn
    cfg = _get_db_cfg()
    _pg_conn = psycopg2.connect(host=cfg['host'],dbname=cfg['dbname'],user=cfg['username'],password=cfg['password'],connect_timeout=5)
    _pg_conn.autocommit=True
    return _pg_conn
def handler(event, context):
    connection_id = event['requestContext']['connectionId']
    user_id = event['requestContext'].get('authorizer',{}).get('user_id','')
    conn = _pg()
    with conn.cursor() as cur:
        cur.execute('INSERT INTO ws_connections(connection_id,user_id,connected_at) VALUES (%s,%s,NOW()) ON CONFLICT (connection_id) DO UPDATE SET user_id=EXCLUDED.user_id, connected_at=NOW();',(connection_id,user_id))
    return {'statusCode':200,'body':'connected'}