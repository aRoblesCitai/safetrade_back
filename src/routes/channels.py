"""Channel endpoints for SafeTrade API."""
from db import fetch_all


def resp(status, body):
    """Response helper."""
    from utils import resp as utils_resp
    return utils_resp(status, body)


def get_channel(event, qs, params):
    """
    Retrieve channel information.
    
    Path Parameters:
        id (int): The trader ID to get channel for
    
    Returns:
        200: Channel information
        404: Channel not found
    """
    row = fetch_all(
        """
        SELECT channel_id, trader_id, is_premium, description, created_at, updated_at
        FROM public."channel" WHERE trader_id = %s;
        """,
        (int(params["id"]),),
    )
    if not row:
        return resp(404, {"message": "Channel no encontrado"})
    return resp(200, row)
