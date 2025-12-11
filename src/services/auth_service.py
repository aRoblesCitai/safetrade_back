"""Authentication and authorization service functions."""
from db import fetch_one


def get_user_id_from_token(event):
    """
    Extrae el user_id del JWT token de Cognito.
    
    Args:
        event: Lambda event con requestContext de API Gateway
    
    Returns:
        user_id (int) si se encuentra, None si no
    """
    try:
        # Cognito JWT claims están en requestContext.authorizer.jwt.claims
        authorizer = event.get('requestContext', {}).get('authorizer', {})
        claims = authorizer.get('jwt', {}).get('claims', {})
        
        cognito_sub = claims.get('sub')
        
        if not cognito_sub:
            print("No se encontró cognito_sub en el token")
            return None
        
        # Buscar user_id por cognito_sub
        row = fetch_one(
            'SELECT user_id FROM public."user" WHERE cognito_sub = %s',
            (cognito_sub,)
        )
        
        if not row:
            print(f"Usuario no encontrado para cognito_sub: {cognito_sub}")
            return None
        
        return row['user_id']
    except Exception as e:
        print(f"Error extrayendo user_id del token: {e}")
        import traceback
        traceback.print_exc()
        return None


def verify_channel_ownership(channel_id, user_id):
    """
    Verifica que el usuario sea el dueño del canal.
    
    Args:
        channel_id: ID del canal
        user_id: ID del usuario (no trader_id)
    
    Returns:
        True si el usuario es dueño del canal, False en caso contrario
    """
    try:
        row = fetch_one(
            """
            SELECT c.channel_id
            FROM public.channel c
            JOIN public.trader t ON c.trader_id = t.trader_id
            WHERE c.channel_id = %s AND t.user_id = %s
            """,
            (channel_id, user_id)
        )
        return row is not None
    except Exception as e:
        print(f"Error verificando propiedad del canal: {e}")
        return False
