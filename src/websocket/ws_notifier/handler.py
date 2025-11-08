import os
import json
import boto3
from decimal import Decimal

def handler(event, context):
    """
    Lambda que recibe notificaciones de SNS y las envía a usuarios WebSocket suscritos.
    Esta Lambda NO está en VPC, por lo que puede acceder directamente a API Gateway.
    """
    ws_endpoint = os.environ.get("WEBSOCKET_API_ENDPOINT")
    if not ws_endpoint:
        print("WEBSOCKET_API_ENDPOINT no configurado")
        return {"statusCode": 200}
    
    # Procesar cada mensaje SNS
    for record in event.get("Records", []):
        try:
            # El mensaje SNS contiene el payload serializado
            sns_message = json.loads(record["Sns"]["Message"])
            channel_id = sns_message.get("channel_id")
            payload = sns_message.get("payload")
            
            if not channel_id or not payload:
                print(f"Mensaje SNS inválido: {sns_message}")
                continue
            
            # Obtener conexiones activas del canal
            connections = _get_active_connections(channel_id)
            
            if not connections:
                print(f"No hay conexiones activas para channel_id={channel_id}")
                continue
            
            # Enviar notificaciones
            _send_to_connections(ws_endpoint, connections, payload)
            
        except Exception as e:
            print(f"Error procesando mensaje SNS: {e}")
            import traceback
            traceback.print_exc()
    
    return {"statusCode": 200}


def _get_active_connections(channel_id):
    """Obtiene conexiones activas suscritas al canal desde la base de datos."""
    import psycopg2
    
    db_secret_arn = os.environ.get("DB_SECRET_ARN")
    if not db_secret_arn:
        print("DB_SECRET_ARN no configurado")
        return []
    
    # Obtener credenciales de la base de datos
    sm = boto3.client('secretsmanager')
    secret = sm.get_secret_value(SecretId=db_secret_arn)
    db_config = json.loads(secret['SecretString'])
    
    # Conectar a la base de datos
    conn = psycopg2.connect(
        host=db_config['host'],
        dbname=db_config['dbname'],
        user=db_config['username'],
        password=db_config['password'],
        connect_timeout=5
    )
    
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT connection_id 
                FROM ws_connections 
                WHERE channel_id = %s 
                AND last_ping > NOW() - INTERVAL '2 hours'
                """,
                (channel_id,)
            )
            return [row[0] for row in cur.fetchall()]
    finally:
        conn.close()


def _send_to_connections(ws_endpoint, connections, payload):
    """Envía el payload a todas las conexiones WebSocket."""
    # Construir endpoint correcto
    ws_api_id = ws_endpoint.split('.')[0].replace('wss://', '').replace('https://', '')
    region = os.environ.get('AWS_REGION', 'us-east-1')
    mgmt_endpoint = f'https://{ws_api_id}.execute-api.{region}.amazonaws.com/$default'
    
    print(f"Enviando a {len(connections)} conexiones via {mgmt_endpoint}")
    
    # Serializar payload
    def _default_serializer(obj):
        if isinstance(obj, Decimal):
            return float(obj)
        if hasattr(obj, 'isoformat'):
            return obj.isoformat()
        raise TypeError(f"Object of type {type(obj)} is not JSON serializable")
    
    message = json.dumps(payload, default=_default_serializer).encode('utf-8')
    
    # Cliente de API Gateway Management
    apigw_mgmt = boto3.client(
        'apigatewaymanagementapi',
        endpoint_url=mgmt_endpoint
    )
    
    stale_connections = []
    for conn_id in connections:
        try:
            apigw_mgmt.post_to_connection(ConnectionId=conn_id, Data=message)
            print(f"✓ Mensaje enviado a {conn_id}")
        except apigw_mgmt.exceptions.GoneException:
            print(f"✗ Conexión {conn_id} cerrada")
            stale_connections.append(conn_id)
        except Exception as e:
            print(f"✗ Error enviando a {conn_id}: {e}")
    
    # Limpiar conexiones cerradas
    if stale_connections:
        _cleanup_stale_connections(stale_connections)


def _cleanup_stale_connections(connection_ids):
    """Elimina conexiones cerradas de la base de datos."""
    import psycopg2
    
    db_secret_arn = os.environ.get("DB_SECRET_ARN")
    if not db_secret_arn:
        return
    
    sm = boto3.client('secretsmanager')
    secret = sm.get_secret_value(SecretId=db_secret_arn)
    db_config = json.loads(secret['SecretString'])
    
    conn = psycopg2.connect(
        host=db_config['host'],
        dbname=db_config['dbname'],
        user=db_config['username'],
        password=db_config['password'],
        connect_timeout=5
    )
    
    try:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM ws_connections WHERE connection_id = ANY(%s)",
                (connection_ids,)
            )
        conn.commit()
        print(f"Limpiadas {len(connection_ids)} conexiones obsoletas")
    finally:
        conn.close()
