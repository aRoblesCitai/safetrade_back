"""Trade-related business logic and data enrichment."""
from db import fetch_one, fetch_all


def get_enriched_trade(trade_id):
    """
    Obtiene un trade enriquecido con datos de status, asset, trade_type y sus trade_details.
    Cada trade_detail también incluye su status enriquecido.
    
    Args:
        trade_id: ID del trade a enriquecer
    
    Returns:
        dict con el trade enriquecido o None si no existe
    """
    # Obtener trade principal con JOINs
    trade_sql = """
        SELECT 
            t.trade_id, t.channel_id, t.action, t.confidence, t.stake, 
            t.description, t.entry_price, t.stop_loss, t.created_at, t.updated_at,
            s.status_id, s.status_name,
            a.asset_id, a.asset_name, a.asset_type_id,
            at.type_name as asset_type_name,
            tt.trade_type_id, tt.name as trade_type_name
        FROM public."trade" t
        LEFT JOIN public."status" s ON t.status_id = s.status_id
        LEFT JOIN public."asset" a ON t.asset_id = a.asset_id
        LEFT JOIN public."asset_type" at ON a.asset_type_id = at.asset_type_id
        LEFT JOIN public."trade_type" tt ON t.trade_type_id = tt.trade_type_id
        WHERE t.trade_id = %s;
    """
    trade = fetch_one(trade_sql, (trade_id,))
    
    if not trade:
        return None
    
    # Obtener trade_details enriquecidos con status
    details_sql = """
        SELECT 
            td.trade_details_id, td.trade_id, td.take_profit, 
            td.created_at, td.updated_at,
            s.status_id, s.status_name
        FROM public."trade_details" td
        LEFT JOIN public."status" s ON td.status_id = s.status_id
        WHERE td.trade_id = %s
        ORDER BY td.trade_details_id;
    """
    details_rows = fetch_all(details_sql, (trade_id,))
    
    # Convertir todo a dicts serializables
    result = dict(trade)
    result['details'] = [dict(d) for d in details_rows] if details_rows else []
    
    return result
