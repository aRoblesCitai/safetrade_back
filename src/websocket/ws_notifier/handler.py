import os
import json
import boto3
from decimal import Decimal

def handler(event, context):
    """
    Lambda que recibe invocaciones directas y envía notificaciones a usuarios WebSocket.
    Esta Lambda está FUERA del VPC para poder llamar a API Gateway Management API sin problemas.
    Los connection IDs ya vienen resueltos en el evento desde CrudFunction (que está en VPC).
    
    Event format:
    {
        "connection_ids": [<str>, ...],
        "payload": <dict>
    }
    """
    ws_endpoint = os.environ.get("WEBSOCKET_API_ENDPOINT")
    if not ws_endpoint:
        print("WEBSOCKET_API_ENDPOINT no configurado")
        return {"statusCode": 200}
    
    try:
        # Event contiene connection_ids y payload directamente
        connection_ids = event.get("connection_ids")
        payload = event.get("payload")
        
        if not connection_ids or not payload:
            print(f"Evento inválido: {event}")
            return {"statusCode": 400, "body": "connection_ids y payload son requeridos"}
        
        if not isinstance(connection_ids, list):
            print(f"connection_ids debe ser una lista: {connection_ids}")
            return {"statusCode": 400, "body": "connection_ids debe ser una lista"}
        
        #print(f"Recibidos {len(connection_ids)} connection IDs")
        
        # Enviar notificaciones
        _send_to_connections(ws_endpoint, connection_ids, payload)
        
        return {"statusCode": 200}
        
    except Exception as e:
        print(f"Error procesando notificación: {e}")
        import traceback
        traceback.print_exc()
        return {"statusCode": 500, "body": str(e)}


def _send_to_connections(ws_endpoint, connections, payload):
    """Envía el payload a todas las conexiones WebSocket."""
    # Construir endpoint correcto para Management API
    # El endpoint debe incluir el stage: https://{api-id}.execute-api.{region}.amazonaws.com/{stage}
    ws_api_id = ws_endpoint.split('.')[0].replace('wss://', '').replace('https://', '')
    region = os.environ.get('AWS_REGION', 'us-east-1')
    stage = '$default'  # WebSocket API siempre usa $default
    mgmt_endpoint = f'https://{ws_api_id}.execute-api.{region}.amazonaws.com/{stage}'
    
    #print(f"Enviando a {len(connections)} conexiones via {mgmt_endpoint}")
    #print(f"Connection IDs: {connections}")
    #print(f"WebSocket API ID: {ws_api_id}")
    
    # Serializar payload
    def _default_serializer(obj):
        if isinstance(obj, Decimal):
            return float(obj)
        if hasattr(obj, 'isoformat'):
            return obj.isoformat()
        raise TypeError(f"Object of type {type(obj)} is not JSON serializable")
    
    message = json.dumps(payload, default=_default_serializer).encode('utf-8')
    #print(f"Mensaje serializado: {len(message)} bytes")
    
    # Cliente de API Gateway Management con timeout corto
    from botocore.config import Config
    config = Config(
        connect_timeout=5,
        read_timeout=10,
        retries={'max_attempts': 0}
    )
    
    apigw_mgmt = boto3.client(
        'apigatewaymanagementapi',
        endpoint_url=mgmt_endpoint,
        region_name=region,
        config=config
    )
    
    success_count = 0
    error_count = 0
    
    for conn_id in connections:
        try:
            #print(f"Intentando enviar a {conn_id}...")
            response = apigw_mgmt.post_to_connection(ConnectionId=conn_id, Data=message)
            #print(f"✓ Mensaje enviado a {conn_id}, respuesta: {response}")
            success_count += 1
        except apigw_mgmt.exceptions.GoneException:
            print(f"✗ Conexión {conn_id} cerrada (GoneException)")
            error_count += 1
        except Exception as e:
            print(f"✗ Error enviando a {conn_id}: {e}")
            print(f"Tipo de error: {type(e)}")
            error_count += 1
            import traceback
            traceback.print_exc()
    
    print(f"Resumen: {success_count} exitosos, {error_count} errores")
