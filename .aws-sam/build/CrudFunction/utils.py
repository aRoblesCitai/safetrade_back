import json, base64
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID
from typing import Type, TypeVar
from pydantic import BaseModel, ValidationError

T = TypeVar('T', bound=BaseModel)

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

def validate_body(event, model: Type[T]) -> tuple[T | None, dict | None]:
    """
    Validate request body against a Pydantic model.
    
    Args:
        event: Lambda event object
        model: Pydantic model class to validate against
    
    Returns:
        tuple: (validated_model, error_response)
               If validation succeeds: (model_instance, None)
               If validation fails: (None, error_dict)
    """
    try:
        body = parse_body(event)
        validated = model(**body)
        return validated, None
    except ValidationError as e:
        errors = []
        for error in e.errors():
            field = " -> ".join(str(loc) for loc in error['loc'])
            errors.append({
                "field": field,
                "message": error['msg'],
                "type": error['type']
            })
        return None, {
            "message": "Validation error",
            "errors": errors
        }
    except Exception as e:
        return None, {
            "message": "Invalid request body",
            "error": str(e)
        }


def validate_query_params(query_params: dict, model: Type[T]) -> tuple[T | None, dict | None]:
    """
    Validate query parameters against a Pydantic model.
    
    Args:
        query_params: Dict of query parameters from event
        model: Pydantic model class to validate against
    
    Returns:
        tuple: (validated_model, error_response)
               If validation succeeds: (model_instance, None)
               If validation fails: (None, error_dict)
    """
    try:
        # Pydantic will coerce strings to appropriate types
        validated = model(**query_params)
        return validated, None
    except ValidationError as e:
        errors = []
        for error in e.errors():
            field = " -> ".join(str(loc) for loc in error['loc'])
            errors.append({
                "field": field,
                "message": error['msg'],
                "type": error['type']
            })
        return None, {
            "message": "Query parameter validation error",
            "errors": errors
        }
    except Exception as e:
        return None, {
            "message": "Invalid query parameters",
            "error": str(e)
        }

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
