import json, base64
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

def parse_body(event):
    body = event.get("body")
    if not body:
        return {}
    if event.get("isBase64Encoded"):
        body = base64.b64decode(body).decode("utf-8")
    try:
        return json.loads(body)
    except Exception:
        return {}

def _coerce(obj):
    # Serializa tipos no JSON nativos
    if isinstance(obj, (datetime, date)):
        # ISO 8601 (ej. 2025-10-28T12:34:56.789123)
        return obj.isoformat()
    if isinstance(obj, Decimal):
        # Finanzas: usa str para NO perder precisión (evitar float)
        return str(obj)
    if isinstance(obj, UUID):
        return str(obj)
    # Iterables/sets opcionalmente:
    if isinstance(obj, set):
        return list(obj)
    # Si llega algo raro, convierte a string como último recurso
    return str(obj)

def resp(status: int, data=None):
    return {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": "*"
        },
        "body": json.dumps(data if data is not None else {}, default=_coerce)
    }
