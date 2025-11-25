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
    Suscribe la conexión a un canal.
    Una conexión puede estar suscrita a múltiples canales.
    Cada suscripción crea/actualiza un registro en ws_connections.
    """
    connection_id = event['requestContext']['connectionId']
    
    try:
        body = json.loads(event.get('body', '{}'))
    except json.JSONDecodeError as e:
        return {'statusCode':400,'body':json.dumps({'error':'invalid_json','details':str(e)})}
    
    channel_id = body.get('channelId')
    
    if not channel_id:
        return {'statusCode':400,'body':json.dumps({'error':'channelId_required'})}
    
    conn = _pg()
    with conn.cursor() as cur:
        # Obtener user_id de la sesión guardada en $connect
        cur.execute('SELECT user_id FROM ws_user_sessions WHERE connection_id = %s', (connection_id,))
        row = cur.fetchone()
        user_id = row[0] if row else None
        
        if not user_id:
            return {'statusCode':401,'body':json.dumps({'error':'session_not_found'})}
        
        # INSERT con ON CONFLICT para permitir múltiples suscripciones
        # Si ya existe (connection_id, channel_id), actualiza last_ping
        cur.execute('''
            INSERT INTO ws_connections (connection_id, user_id, channel_id, connected_at, last_ping)
            VALUES (%s, %s, %s, NOW(), NOW())
            ON CONFLICT (connection_id, channel_id) 
            DO UPDATE SET last_ping = NOW(), user_id = EXCLUDED.user_id
        ''', (connection_id, user_id, channel_id))
        
        # Obtener todos los canales activos de esta conexión
        cur.execute('''
            SELECT channel_id 
            FROM ws_connections 
            WHERE connection_id = %s 
            AND last_ping > NOW() - INTERVAL '2 hours'
            ORDER BY channel_id
        ''', (connection_id,))
        
        subscribed_channels = [row[0] for row in cur.fetchall()]
    
    #print(f"Connection {connection_id} suscrito a canal {channel_id}. Canales totales: {subscribed_channels}")
    
    return {
        'statusCode': 200,
        'body': json.dumps({
            'ok': True,
            'channelId': channel_id,
            'subscribedChannels': subscribed_channels
        })
    }