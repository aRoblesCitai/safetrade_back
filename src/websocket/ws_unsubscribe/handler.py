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
    Desuscribe la conexión de un canal específico.
    Elimina el registro (connection_id, channel_id) de ws_connections.
    """
    connection_id = event['requestContext']['connectionId']
    body = json.loads(event.get('body','{}'))
    channel_id = body.get('channelId')
    
    if not channel_id:
        return {'statusCode':400,'body':json.dumps({'error':'channelId_required'})}
    
    conn = _pg()
    with conn.cursor() as cur:
        # Eliminar la suscripción específica
        cur.execute('''
            DELETE FROM ws_connections 
            WHERE connection_id = %s AND channel_id = %s
        ''', (connection_id, channel_id))
        
        rows_deleted = cur.rowcount
        
        # Obtener canales restantes
        cur.execute('''
            SELECT channel_id 
            FROM ws_connections 
            WHERE connection_id = %s 
            AND last_ping > NOW() - INTERVAL '2 hours'
            ORDER BY channel_id
        ''', (connection_id,))
        
        remaining_channels = [row[0] for row in cur.fetchall()]
    
    #print(f"Connection {connection_id} desuscrito del canal {channel_id}. Canales restantes: {remaining_channels}")
    
    return {
        'statusCode': 200,
        'body': json.dumps({
            'ok': True,
            'unsubscribed': channel_id,
            'deleted': rows_deleted > 0,
            'subscribedChannels': remaining_channels
        })
    }
