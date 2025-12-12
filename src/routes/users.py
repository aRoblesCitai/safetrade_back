"""User endpoints for SafeTrade API."""
from db import fetch_all, fetch_one, execute_returning
from utils import resp, validate_body
from schemas import UserCreate, UserUpdate


def list_users(event, qs, params):
    """Retrieve a paginated list of users."""
    limit = int(qs.get("limit", "50"))
    rows = fetch_all(
        """
        SELECT user_id, name_es AS country_name, flag_url, cognito_sub, nickname, name, last_name, phone, email, avatar_url, sex, A.created_at, A.updated_at
        FROM public."user" A
        LEFT JOIN public."country" B
        ON B.country_id = A.country_id
        ORDER BY user_id DESC
        LIMIT %s;
        """,
        (limit,),
    )
    return resp(200, {"items": rows})


def create_user(event, qs, params):
    """Create a new user with Pydantic validation."""
    validated_data, error = validate_body(event, UserCreate)
    if error:
        return resp(400, error)
    
    row = execute_returning(
        """
        INSERT INTO public."user" (cognito_sub, nickname, name, last_name, phone, email, avatar_url, sex)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING user_id, cognito_sub, nickname, name, last_name, phone, email, avatar_url, sex, created_at, updated_at;
        """,
        (
            validated_data.cognito_sub,
            validated_data.nickname,
            validated_data.name,
            validated_data.last_name,
            validated_data.phone,
            validated_data.email,
            validated_data.avatar_url,
            validated_data.sex,
        ),
    )
    return resp(201, row)


def get_user(event, qs, params):
    """Get a single user by cognito_sub."""
    row = fetch_one(
        """
        SELECT user_id, name_es AS country_name, flag_url, cognito_sub, nickname, name, last_name, phone, email, avatar_url, sex, A.created_at, A.updated_at
        FROM public."user" A
        LEFT JOIN public."country" B
        ON B.country_id = A.country_id WHERE cognito_sub = %s;
        """,
        (str(params["id"]),),
    )
    if not row:
        return resp(404, {"message": "User no encontrado"})
    user_id = row.get("user_id")
    row_t = fetch_one(
        """SELECT trader_id FROM public."trader" WHERE user_id = %s;""",
        (int(user_id),),
    )
    row["is_trader"] = True if row_t else False
    row["trader_id"] = row_t["trader_id"] if row_t else None
    return resp(200, row)


def update_user(event, qs, params):
    """Update user with Pydantic validation."""
    validated_data, error = validate_body(event, UserUpdate)
    if error:
        return resp(400, error)
    
    if not validated_data.has_updates():
        return resp(400, {"message": "Nada que actualizar"})
    
    fields = validated_data.get_update_fields()
    
    sets, params_list = [], []
    for k, v in fields.items():
        sets.append(f'"{k}" = %s')
        params_list.append(v)
    params_list.append(str(params["id"]))
    
    sql = f'''UPDATE public."user" SET {", ".join(sets)} WHERE cognito_sub = %s
              RETURNING user_id, cognito_sub, nickname, name, last_name, phone, email, avatar_url, sex, country_id, created_at, updated_at;'''
    
    row = execute_returning(sql, params_list)
    if not row:
        return resp(404, {"message": "User no encontrado"})
    
    return resp(200, row)


def delete_user(event, qs, params):
    """Delete a user."""
    row = execute_returning(
        'DELETE FROM public."user" WHERE cognito_sub = %s RETURNING cognito_sub;',
        (str(params["id"]),),
    )
    if not row:
        return resp(404, {"message": "User no encontrado"})
    return resp(204, {"message": "User eliminado"})
