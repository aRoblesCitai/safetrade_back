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

def compute_portfolio_impact(stake_percent: int | float | Decimal | None, 
                             pnl_percent: Decimal | float | None,
                             status_id: int,
                             stop_loss_hit: bool = False) -> Decimal | None:
    """
    Calcula el impacto real en el portafolio del trader basándose en el resultado del trade.
    
    Esta función implementa un modelo de riesgo agresivo tipo "Isolated Margin":
    - En trades ganadores: el impacto es proporcional al ROI y al stake
    - En trades perdedores (Stop Loss): se asume PÉRDIDA TOTAL del stake asignado
    - En trades cerrados manualmente: se calcula el impacto basado en el PnL real
    
    Business Rules (CRÍTICO):
        1. Trade Ganador (Take Profit alcanzado, status_id=1):
           Impacto = stake% * (pnl% / 100)
           Ejemplo: stake=20%, pnl=+50% → impacto=+10% (cartera crece 10%)
        
        2. Trade Perdedor (Stop Loss hit, status_id=2):
           Impacto = -stake%  (pérdida total del stake)
           Ejemplo: stake=20% → impacto=-20% (cartera decrece 20%)
           NOTA: No importa cuánto bajó el activo, asumimos liquidación total.
        
        3. Trade Cerrado Manualmente (status_id=5):
           Impacto = stake% * (pnl% / 100)
           Basado en el PnL real al momento del cierre.
        
        4. Trade Activo/Pendiente (status_id=4 u otros):
           Impacto = None (no aplica hasta que se cierre)
    
    Args:
        stake_percent: Porcentaje del portafolio asignado al trade (1-100)
        pnl_percent: Porcentaje de ganancia/pérdida del trade (puede ser None)
        status_id: ID del status del trade (1=Win, 2=Loss, 4=Active, 5=Closed)
        stop_loss_hit: Si True, fuerza pérdida total del stake (override para status_id=2)
    
    Returns:
        Decimal: Impacto en portafolio como porcentaje (puede ser positivo o negativo)
        None: Si el trade no está cerrado o faltan datos necesarios
    
    Examples:
        >>> compute_portfolio_impact(20, Decimal('50'), 1)  # Win: 20% stake, +50% ROI
        Decimal('10.0000')  # Portafolio crece +10%
        
        >>> compute_portfolio_impact(20, Decimal('-10'), 2, stop_loss_hit=True)  # Loss (SL)
        Decimal('-20.0000')  # Portafolio decrece -20% (pérdida total del stake)
        
        >>> compute_portfolio_impact(15, Decimal('5.5'), 5)  # Closed: 15% stake, +5.5% ROI
        Decimal('0.8250')  # Portafolio crece +0.825%
        
        >>> compute_portfolio_impact(10, None, 4)  # Active trade
        None  # No aplica hasta que se cierre
    """
    # Status IDs (basados en el código actual)
    STATUS_WIN = 1      # Take Profit alcanzado
    STATUS_LOSS = 2     # Stop Loss hit
    STATUS_ACTIVE = 4   # Trade activo
    STATUS_CLOSED = 5   # Cerrado manualmente
    
    # Validaciones básicas
    if stake_percent is None or stake_percent == 0:
        return None
    
    # Convertir stake a Decimal para precisión financiera
    stake = Decimal(str(stake_percent))
    
    # CASO 1: Stop Loss Hit (Pérdida Total del Stake)
    # Regla de negocio: Si toca SL, asumimos liquidación completa de la posición
    if status_id == STATUS_LOSS or stop_loss_hit:
        return -stake  # Pérdida total del porcentaje asignado
    
    # CASO 2: Trade aún Activo (no cerrado)
    # No calculamos impacto hasta que se cierre
    if status_id == STATUS_ACTIVE:
        return None
    
    # CASO 3: Trade Ganador o Cerrado
    # Requiere PnL para calcular impacto proporcional
    if pnl_percent is None:
        return None
    
    pnl = Decimal(str(pnl_percent))
    
    # Fórmula: Impacto = stake% * (pnl% / 100)
    # Esto representa cuánto crece/decrece la cartera total
    impact = stake * (pnl / Decimal('100'))
    
    # Redondear a 4 decimales (consistente con NUMERIC(9,4) en BD)
    return impact.quantize(Decimal('0.0001'))


def resp(status: int, data=None):
    return {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": "*"
        },
        "body": json.dumps(data if data is not None else {}, default=_coerce)
    }
