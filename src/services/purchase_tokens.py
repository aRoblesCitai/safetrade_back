"""
Purchase token mapping management for Google Play purchases.

This module handles the registration and lookup of purchase tokens,
which is necessary because Google Play notifications only include
the purchase_token, not the user_id.

The Android app must call POST /purchase-tokens immediately after
a successful purchase to create the mapping.
"""

from db import fetch_one, execute
from utils import resp, parse_body


def register_purchase_token(event, qs, params):
    """
    Registra un purchase_token de Google Play con el user_id.
    
    La app Android debe llamar este endpoint INMEDIATAMENTE después
    de una compra exitosa para mapear el token con el usuario.
    
    Esto es necesario porque las notificaciones de Google Play solo
    incluyen el purchase_token, no el user_id.
    
    Body:
        purchase_token (str): Token único de la compra de Google Play
        cognito_sub (str): Cognito user sub del comprador
        platform (str, optional): "google" (default)
        product_id (str, optional): google_product_id para referencia
    
    Returns:
        201: Purchase token registrado exitosamente
        400: Parámetros faltantes
        404: Usuario no encontrado
        500: Error de base de datos
    """
    try:
        body = parse_body(event)
        
        purchase_token = body.get('purchase_token')
        cognito_sub = body.get('cognito_sub')
        platform = body.get('platform', 'google')
        product_id_google = body.get('product_id')
        
        if not all([purchase_token, cognito_sub]):
            return resp(400, {"message": "purchase_token and cognito_sub are required"})
        
        # Obtener user_id desde cognito_sub
        user = fetch_one(
            'SELECT user_id, username FROM public."user" WHERE cognito_sub = %s;',
            (cognito_sub,)
        )
        
        if not user:
            return resp(404, {"message": f"User not found with cognito_sub: {cognito_sub}"})
        
        user_id = user['user_id']
        
        # Insertar o actualizar mapeo
        execute(
            """
            INSERT INTO purchase_token_mapping 
                (purchase_token, user_id, platform, product_id_google, created_at, updated_at)
            VALUES (%s, %s, %s, %s, NOW(), NOW())
            ON CONFLICT (purchase_token) 
            DO UPDATE SET 
                user_id = EXCLUDED.user_id,
                platform = EXCLUDED.platform,
                product_id_google = EXCLUDED.product_id_google,
                updated_at = NOW();
            """,
            (purchase_token, user_id, platform, product_id_google)
        )
        
        print(f"✅ Registered purchase_token mapping: {purchase_token[:30]}... → user_id={user_id} ({user['username']})")
        
        return resp(201, {
            "message": "Purchase token registered successfully",
            "purchase_token": purchase_token[:20] + "..." if len(purchase_token) > 20 else purchase_token,
            "user_id": user_id,
            "username": user['username'],
            "platform": platform,
            "product_id": product_id_google
        })
    
    except Exception as e:
        print(f"❌ Error registering purchase token: {e}")
        import traceback
        traceback.print_exc()
        return resp(500, {"message": "Internal server error", "detail": str(e)})


def get_purchase_token_mapping(event, qs, params):
    """
    Consulta el mapeo de un purchase_token específico.
    
    Path:
        purchase_token (str): Token de compra de Google Play
    
    Returns:
        200: Mapeo encontrado
        404: Token no encontrado
    """
    try:
        purchase_token = params.get('purchase_token')
        
        if not purchase_token:
            return resp(400, {"message": "purchase_token is required"})
        
        mapping = fetch_one(
            """
            SELECT 
                ptm.purchase_token,
                ptm.user_id,
                ptm.platform,
                ptm.product_id_google,
                ptm.created_at,
                ptm.updated_at,
                u.username,
                u.email
            FROM purchase_token_mapping ptm
            LEFT JOIN "user" u ON ptm.user_id = u.user_id
            WHERE ptm.purchase_token = %s;
            """,
            (purchase_token,)
        )
        
        if not mapping:
            return resp(404, {"message": f"Purchase token not found: {purchase_token[:20]}..."})
        
        return resp(200, {
            "purchase_token": mapping['purchase_token'][:20] + "..." if len(mapping['purchase_token']) > 20 else mapping['purchase_token'],
            "user_id": mapping['user_id'],
            "username": mapping['username'],
            "email": mapping['email'],
            "platform": mapping['platform'],
            "product_id": mapping['product_id_google'],
            "created_at": mapping['created_at'].isoformat() if mapping['created_at'] else None,
            "updated_at": mapping['updated_at'].isoformat() if mapping['updated_at'] else None
        })
    
    except Exception as e:
        print(f"❌ Error retrieving purchase token mapping: {e}")
        return resp(500, {"message": "Internal server error", "detail": str(e)})
