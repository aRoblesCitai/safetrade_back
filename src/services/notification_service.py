"""WebSocket notification service for real-time trade updates."""
import os
import json
import boto3
import botocore.config
from decimal import Decimal
from db import fetch_all


def queue_trade_notification(channel_id, payload):
    """
    Encola una notificación asíncrona a las conexiones WebSocket del canal.
    
    Invoca WsNotifierFunction asíncronamente (fire-and-forget) con las conexiones
    activas del canal. No bloquea la ejecución del endpoint principal.
    
    Args:
        channel_id: ID del canal donde enviar la notificación
        payload: dict con los datos a enviar (será serializado a JSON)
    """
    try:
        notifier_function_arn = os.environ.get("WS_NOTIFIER_FUNCTION_ARN")
        if not notifier_function_arn:
            return
        
        # Obtener conexiones activas del canal (estamos en VPC, tenemos acceso a la DB)
        connection_ids = get_active_websocket_connections(channel_id)
        if not connection_ids:
            return
        
        # Serializar payload (manejar Decimal y datetime)
        def _default_serializer(obj):
            if isinstance(obj, Decimal):
                return float(obj)
            if hasattr(obj, 'isoformat'):
                return obj.isoformat()
            raise TypeError(f"Object of type {type(obj)} is not JSON serializable")
        
        # Payload para WsNotifierFunction con connection_ids ya resueltos
        event_payload = {
            "connection_ids": connection_ids,
            "payload": payload
        }
        
        # Invocar Lambda asíncronamente con timeout muy corto
        lambda_client = boto3.client(
            'lambda',
            config=botocore.config.Config(
                connect_timeout=1,
                read_timeout=1,
                retries={'max_attempts': 0}
            )
        )
        
        response = lambda_client.invoke(
            FunctionName=notifier_function_arn,
            InvocationType='Event',  # Asíncrono - no espera respuesta
            Payload=json.dumps(event_payload, default=_default_serializer).encode('utf-8')
        )
        
    except Exception as e:
        # No fallar la creación del trade si la notificación falla
        print(f"Error encolando notificación (no crítico): {e}")
        import traceback
        traceback.print_exc()


def get_active_websocket_connections(channel_id):
    """
    Obtiene conexiones WebSocket activas del canal desde la base de datos.
    
    Args:
        channel_id: ID del canal
    
    Returns:
        Lista de connection_ids activos (con ping en las últimas 2 horas)
    """
    try:
        rows = fetch_all(
            """
            SELECT connection_id 
            FROM ws_connections 
            WHERE channel_id = %s 
            AND last_ping > NOW() - INTERVAL '2 hours'
            """,
            (channel_id,)
        )
        return [row['connection_id'] for row in rows]
    except Exception as e:
        print(f"Error consultando conexiones WebSocket: {e}")
        return []
