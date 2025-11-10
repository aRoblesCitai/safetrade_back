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
    No crea ninguna suscripción todavía - eso se hace con el action 'subscribe'.
    """
    connection_id = event['requestContext']['connectionId']
    user_id = event['requestContext'].get('authorizer',{}).get('user_id','')
    
    # No insertamos nada aquí - las suscripciones se crean con el action subscribe
    # Esto evita filas huérfanas sin channel_id
    
    print(f"WebSocket conectado: connection_id={connection_id}, user_id={user_id}")
    
    return {'statusCode':200,'body':'connected'}