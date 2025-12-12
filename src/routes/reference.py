"""Reference data endpoints (assets, countries) for SafeTrade API."""
from db import fetch_all
from utils import resp


def list_assets(event, qs, params):
    """List all assets with their types."""
    rows = fetch_all(
        """
        SELECT a.*, b.type_name
        FROM public."asset" a
        INNER JOIN public."asset_type" b ON a.asset_type_id = b.asset_type_id;
        """
    )
    return resp(200, {"items": rows})


def list_countries(event, qs, params):
    """Retrieve all countries from the database."""
    rows = fetch_all(
        """
        SELECT country_id, name_en, name_es, alpha2, alpha3, flag_url
        FROM public."country"
        ORDER BY name_en ASC;
        """
    )
    return resp(200, {"items": rows})
