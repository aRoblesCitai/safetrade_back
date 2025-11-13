# src/websocket/ws_default/handler.py
import json
import datetime
import boto3

def _mgmt_client(event):
    domain = event['requestContext']['domainName']          # <wsId>.execute-api.<region>.amazonaws.com
    stage = event['requestContext']['stage']                 # '$default'
    endpoint = f"https://{domain}/{stage}"
    return boto3.client('apigatewaymanagementapi', endpoint_url=endpoint)

def _safe_json(body_text):
    try:
        return json.loads(body_text) if body_text else {}
    except Exception:
        return {}

def handler(event, context):
    connection_id = event['requestContext']['connectionId']
    body = _safe_json(event.get('body', ''))
    action = (body.get('action') or 'default').lower()

    mgmt = _mgmt_client(event)

    if action == 'ping':
        payload = {
            "type": "pong",
            "ts": datetime.datetime.utcnow().isoformat() + "Z"
        }
    elif action == 'echo':
        payload = {
            "type": "echo",
            "data": body.get('data')
        }
    else:
        payload = {
            "type": "unknown_action",
            "message": "Ruta $default recibió un action no reconocido. Usa 'subscribe', 'unsubscribe', 'ping' o 'echo'.",
            "received_action": action
        }

    try:
        mgmt.post_to_connection(ConnectionId=connection_id, Data=json.dumps(payload).encode('utf-8'))
    except mgmt.exceptions.GoneException:
        # Conexión ya no existe; no necesitamos limpiar en DB aquí porque $default no escribe DB
        pass

    return {"statusCode": 200, "body": json.dumps("ok")}
