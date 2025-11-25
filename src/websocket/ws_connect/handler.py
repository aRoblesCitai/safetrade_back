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
    """
    Maneja la conexión inicial del WebSocket.
    El user_id ya fue validado por el authorizer y viene en el contexto.
    """
    connection_id = event['requestContext']['connectionId']
    user_id = event['requestContext'].get('authorizer', {}).get('user_id', '')
    
    if not user_id:
        print(f"Missing user_id in authorizer context for connection {connection_id}")
        return {'statusCode': 401, 'body': 'Unauthorized'}
    
    # Guardar sesión en DB
    try:
        conn = _pg()
        with conn.cursor() as cur:
            # Crear tabla si no existe
            cur.execute('''
                CREATE TABLE IF NOT EXISTS ws_user_sessions (
                    connection_id VARCHAR(128) PRIMARY KEY,
                    user_id UUID NOT NULL,
                    created_at TIMESTAMP DEFAULT NOW()
                )
            ''')
            
            # Guardar sesión
            cur.execute('''
                INSERT INTO ws_user_sessions (connection_id, user_id)
                VALUES (%s, %s)
                ON CONFLICT (connection_id) 
                DO UPDATE SET user_id = EXCLUDED.user_id, created_at = NOW()
            ''', (connection_id, user_id))
    except Exception as e:
        print(f"Error saving user session: {e}")
        # No bloqueamos la conexión si falla guardar en DB
    
    #print(f"WebSocket connected: connection_id={connection_id}, user_id={user_id}")
    
    return {'statusCode': 200, 'body': 'connected'}