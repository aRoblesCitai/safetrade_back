"""
Apple In-App Purchase (StoreKit 2) notification handlers and utilities.

This module handles Apple App Store Server Notifications V2 for:
- SUBSCRIBED: Initial subscription purchase
- DID_RENEW: Subscription renewal
- EXPIRED: Subscription expiration
- REFUND: Purchase refund

For production, implement JWS signature verification using Apple's public keys.
"""

import json
import base64
from datetime import datetime, timezone
from db import fetch_one, execute, execute_returning
from utils import resp, validate_body, parse_body
from schemas import AppleNotificationPayload


def _decode_jws_payload(jws_token):
    """
    Decodifica el payload JWS de Apple sin verificar la firma.
    
    Para producción, deberías verificar la firma usando las claves públicas de Apple.
    Esta implementación simplificada solo decodifica el payload para desarrollo/testing.
    
    Args:
        jws_token (str): Token JWS firmado de Apple (formato: header.payload.signature)
    
    Returns:
        dict: Payload decodificado como diccionario
    
    Raises:
        ValueError: Si el token no tiene el formato correcto
    """
    try:
        # JWS tiene formato: header.payload.signature
        parts = jws_token.split('.')
        if len(parts) != 3:
            raise ValueError(f"Invalid JWS format: expected 3 parts, got {len(parts)}")
        
        # Decodificar el payload (segunda parte)
        payload_b64 = parts[1]
        
        # Añadir padding si es necesario (base64 requiere múltiplos de 4)
        padding = len(payload_b64) % 4
        if padding:
            payload_b64 += '=' * (4 - padding)
        
        # Decodificar de base64
        payload_bytes = base64.urlsafe_b64decode(payload_b64)
        payload_json = payload_bytes.decode('utf-8')
        
        return json.loads(payload_json)
    
    except Exception as e:
        print(f"Error decoding JWS payload: {e}")
        raise ValueError(f"Failed to decode JWS: {str(e)}")


def _get_product_by_apple_id(apple_product_id):
    """
    Busca el producto interno y trader_id usando el apple_product_id.
    
    Args:
        apple_product_id (str): ID del producto de Apple (ej: "com.safetrade.trader123")
    
    Returns:
        dict: Diccionario con product_id, trader_id, product_name, price
        None: Si no se encuentra el producto
    """
    try:
        product = fetch_one(
            """
            SELECT 
                p.product_id,
                p.product_name,
                p.price,
                p.product_type,
                p.apple_product_id,
                c.trader_id
            FROM product p
            LEFT JOIN channel c ON c.channel_id::text = 
                REGEXP_REPLACE(p.apple_product_id, '^.*\\.trader(\\d+).*$', '\\1')
            WHERE p.apple_product_id = %s
            LIMIT 1;
            """,
            (apple_product_id,)
        )
        
        if not product:
            print(f"⚠️ Product not found for apple_product_id: {apple_product_id}")
            return None
        
        return product
    
    except Exception as e:
        print(f"Error fetching product by apple_product_id: {e}")
        return None


def _get_user_id_by_cognito_sub(cognito_sub):
    """
    Busca el user_id interno usando el cognito_sub.
    
    Args:
        cognito_sub (str): Cognito subject ID del usuario
    
    Returns:
        int: user_id si se encuentra
        None: Si no se encuentra el usuario
    """
    try:
        user = fetch_one(
            "SELECT user_id FROM public.\"user\" WHERE cognito_sub = %s LIMIT 1;",
            (cognito_sub,)
        )
        return user['user_id'] if user else None
    except Exception as e:
        print(f"Error fetching user by cognito_sub: {e}")
        return None


def _create_payment_transaction(user_id, product_id, access_id, transaction_id_gateway, amount, status_id):
    """
    Crea un registro en payment_transaction.
    
    Args:
        user_id (int): ID del usuario
        product_id (int): ID del producto
        access_id (int): ID del access relacionado
        transaction_id_gateway (str): ID de transacción de Apple
        amount (Decimal/float): Monto de la transacción
        status_id (int): Status de la transacción
    
    Returns:
        dict: Registro creado
    """
    try:
        return execute_returning(
            """
            INSERT INTO payment_transaction (
                user_id, 
                product_id, 
                access_id, 
                status_id, 
                amount, 
                payment_gateway_id,
                created_at,
                updated_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, NOW(), NOW())
            RETURNING transaction_id, user_id, product_id, access_id, status_id, amount, payment_gateway_id;
            """,
            (user_id, product_id, access_id, status_id, amount, transaction_id_gateway)
        )
    except Exception as e:
        print(f"Error creating payment_transaction: {e}")
        raise


def _handle_apple_subscribed(transaction_info, renewal_info, product, user_id):
    """
    Maneja el evento SUBSCRIBED (compra inicial de suscripción).
    
    Crea un nuevo registro en la tabla access con el originalTransactionId.
    También registra la transacción en payment_transaction.
    
    Args:
        transaction_info (dict): Información decodificada de la transacción
        renewal_info (dict): Información decodificada de renovación (puede ser None)
        product (dict): Información del producto desde la DB
        user_id (int): ID del usuario que realizó la compra
    
    Returns:
        dict: Registro de access creado
    """
    try:
        original_transaction_id = transaction_info['originalTransactionId']
        expires_timestamp = transaction_info.get('expiresDate')
        
        # Convertir timestamp de milisegundos a datetime
        expiring_dt = None
        if expires_timestamp:
            expiring_dt = datetime.fromtimestamp(expires_timestamp / 1000, tz=timezone.utc)
        
        # Determinar auto_renew_status
        auto_renew_status = renewal_info.get('autoRenewStatus', 1) if renewal_info else 1
        
        # Determinar status_id (asumiendo 1=Active, ajusta según tu tabla status)
        status_id = 1  # Active
        
        # Crear registro en access
        access_record = execute_returning(
            """
            INSERT INTO access (
                user_id, 
                expiring_timestamp, 
                original_transaction_id, 
                platform, 
                auto_renew_status, 
                status_id,
                product_id,
                trader_id,
                created_at,
                updated_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, NOW(), NOW())
            RETURNING access_id, user_id, expiring_timestamp, original_transaction_id, 
                      platform, auto_renew_status, status_id, product_id, trader_id;
            """,
            (
                user_id,
                expiring_dt,
                original_transaction_id,
                'apple',
                auto_renew_status == 1,
                status_id,
                product['product_id'],
                product.get('trader_id'),
            )
        )
        
        # Registrar en payment_transaction
        amount = product.get('price', 0)
        _create_payment_transaction(
            user_id=user_id,
            product_id=product['product_id'],
            access_id=access_record['access_id'],
            transaction_id_gateway=transaction_info['transactionId'],
            amount=amount,
            status_id=1  # Completed/Active
        )
        
        print(f"✅ SUBSCRIBED: Created access_id={access_record['access_id']} for user_id={user_id}")
        return access_record
    
    except Exception as e:
        print(f"❌ Error handling SUBSCRIBED event: {e}")
        raise


def _handle_apple_did_renew(transaction_info, renewal_info, product, user_id):
    """
    Maneja el evento DID_RENEW (renovación de suscripción).
    
    Busca el registro en access usando originalTransactionId y actualiza 
    la fecha de expiración (expiring_timestamp).
    
    Args:
        transaction_info (dict): Información decodificada de la transacción
        renewal_info (dict): Información decodificada de renovación (puede ser None)
        product (dict): Información del producto desde la DB
        user_id (int): ID del usuario
    
    Returns:
        dict: Registro de access actualizado
    """
    try:
        original_transaction_id = transaction_info['originalTransactionId']
        expires_timestamp = transaction_info.get('expiresDate')
        
        # Convertir timestamp de milisegundos a datetime
        expiring_dt = None
        if expires_timestamp:
            expiring_dt = datetime.fromtimestamp(expires_timestamp / 1000, tz=timezone.utc)
        
        # Actualizar access
        execute(
            """
            UPDATE access
            SET expiring_timestamp = %s,
                auto_renew_status = %s,
                updated_at = NOW()
            WHERE original_transaction_id = %s;
            """,
            (
                expiring_dt,
                renewal_info.get('autoRenewStatus', 1) == 1 if renewal_info else True,
                original_transaction_id
            )
        )
        
        # Obtener el access_id para registrar la transacción
        access_record = fetch_one(
            "SELECT access_id, user_id FROM access WHERE original_transaction_id = %s LIMIT 1;",
            (original_transaction_id,)
        )
        
        if access_record:
            # Registrar renovación en payment_transaction
            amount = product.get('price', 0)
            _create_payment_transaction(
                user_id=access_record['user_id'],
                product_id=product['product_id'],
                access_id=access_record['access_id'],
                transaction_id_gateway=transaction_info['transactionId'],
                amount=amount,
                status_id=1  # Completed
            )
            
            print(f"✅ DID_RENEW: Updated access for original_tx={original_transaction_id}, new expiry={expiring_dt}")
            return access_record
        else:
            print(f"⚠️ DID_RENEW: Access not found for original_tx={original_transaction_id}")
            return None
    
    except Exception as e:
        print(f"❌ Error handling DID_RENEW event: {e}")
        raise


def _handle_apple_expired(transaction_info, product):
    """
    Maneja el evento EXPIRED (suscripción expirada).
    
    Actualiza el status_id en access a inactivo (asumiendo status_id=2 para inactivo).
    
    Args:
        transaction_info (dict): Información decodificada de la transacción
        product (dict): Información del producto desde la DB
    
    Returns:
        bool: True si se actualizó correctamente
    """
    try:
        original_transaction_id = transaction_info['originalTransactionId']
        
        # Actualizar status a inactivo (ajusta el status_id según tu tabla)
        execute(
            """
            UPDATE access
            SET status_id = 2,  -- Asumiendo 2 = Inactive/Expired
                updated_at = NOW()
            WHERE original_transaction_id = %s;
            """,
            (original_transaction_id,)
        )
        
        print(f"✅ EXPIRED: Deactivated subscription for original_tx={original_transaction_id}")
        return True
    
    except Exception as e:
        print(f"❌ Error handling EXPIRED event: {e}")
        raise


def _handle_apple_refund(transaction_info, product):
    """
    Maneja el evento REFUND (reembolso de compra).
    
    Actualiza el status_id en access a inactivo/reembolsado.
    Opcionalmente, registra una transacción de reembolso.
    
    Args:
        transaction_info (dict): Información decodificada de la transacción
        product (dict): Información del producto desde la DB
    
    Returns:
        bool: True si se procesó correctamente
    """
    try:
        original_transaction_id = transaction_info['originalTransactionId']
        
        # Actualizar status a refunded (ajusta según tu tabla status)
        execute(
            """
            UPDATE access
            SET status_id = 3,  -- Asumiendo 3 = Refunded
                updated_at = NOW()
            WHERE original_transaction_id = %s;
            """,
            (original_transaction_id,)
        )
        
        # Opcional: registrar transacción de reembolso en payment_transaction
        access_record = fetch_one(
            "SELECT access_id, user_id FROM access WHERE original_transaction_id = %s LIMIT 1;",
            (original_transaction_id,)
        )
        
        if access_record:
            _create_payment_transaction(
                user_id=access_record['user_id'],
                product_id=product['product_id'],
                access_id=access_record['access_id'],
                transaction_id_gateway=transaction_info['transactionId'],
                amount=-abs(product.get('price', 0)),  # Monto negativo para reembolso
                status_id=3  # Refunded
            )
        
        print(f"✅ REFUND: Processed refund for original_tx={original_transaction_id}")
        return True
    
    except Exception as e:
        print(f"❌ Error handling REFUND event: {e}")
        raise


def handle_apple_notification(event, qs, params):
    """
    Endpoint para recibir notificaciones de Apple App Store Server Notifications V2.
    
    Este endpoint:
    1. Recibe el payload con signedPayload de Apple
    2. Decodifica el JWS (sin verificar firma en desarrollo)
    3. Mapea el productId de Apple a nuestro product_id interno
    4. Procesa el evento según notificationType:
       - SUBSCRIBED: Crea registro en access
       - DID_RENEW: Actualiza expiring_timestamp
       - EXPIRED: Marca como inactivo
       - REFUND: Procesa reembolso
    5. Registra cada transacción en payment_transaction
    
    Args:
        event: Lambda event con el body de la notificación
        qs: Query string parameters (no usado)
        params: Path parameters (no usado)
    
    Returns:
        HTTP response con status 200 si éxito, 400/500 si error
    """
    try:
        # Parsear y validar el body
        validated_data, error = validate_body(event, AppleNotificationPayload)
        if error:
            return resp(400, {"message": "Invalid payload", "errors": error})
        
        notification_type = validated_data.notificationType
        notification_uuid = validated_data.notificationUUID
        data = validated_data.data
        
        print(f"📬 Apple Notification received: type={notification_type}, uuid={notification_uuid}")
        
        # Decodificar signedTransactionInfo
        transaction_info = _decode_jws_payload(data.signedTransactionInfo)
        
        # Decodificar signedRenewalInfo si existe
        renewal_info = None
        if data.signedRenewalInfo:
            renewal_info = _decode_jws_payload(data.signedRenewalInfo)
        
        # Extraer datos clave
        product_id_apple = transaction_info.get('productId')
        original_transaction_id = transaction_info.get('originalTransactionId')
        
        if not product_id_apple or not original_transaction_id:
            return resp(400, {
                "message": "Missing required fields in transaction",
                "productId": product_id_apple,
                "originalTransactionId": original_transaction_id
            })
        
        # Mapear producto de Apple a producto interno
        product = _get_product_by_apple_id(product_id_apple)
        if not product:
            return resp(404, {
                "message": f"Product not found for apple_product_id: {product_id_apple}",
                "notification_type": notification_type
            })
        
        # TODO: Extraer user_id del payload de Apple o usar otro método
        # Por ahora, asumimos que necesitas implementar autenticación
        # Opción 1: Apple envía appAccountToken que mapeas a user_id
        # Opción 2: Buscas en access por original_transaction_id existente
        
        # Para este ejemplo, intentamos buscar el user existente si es renovación
        user_id = None
        if notification_type in ['DID_RENEW', 'EXPIRED', 'REFUND']:
            existing_access = fetch_one(
                "SELECT user_id FROM access WHERE original_transaction_id = %s LIMIT 1;",
                (original_transaction_id,)
            )
            user_id = existing_access['user_id'] if existing_access else None
        
        # Para SUBSCRIBED, necesitas el appAccountToken o cognito_sub del payload
        # Este es un campo que configuras en tu app iOS
        if notification_type == 'SUBSCRIBED':
            # Apple puede enviar appAccountToken en el payload
            app_account_token = transaction_info.get('appAccountToken')
            if app_account_token:
                # Asumiendo que usas cognito_sub como appAccountToken
                user_id = _get_user_id_by_cognito_sub(app_account_token)
            
            if not user_id:
                return resp(400, {
                    "message": "Cannot determine user_id for SUBSCRIBED event",
                    "hint": "Ensure appAccountToken is set when purchasing"
                })
        
        # Procesar según tipo de notificación
        result = None
        
        if notification_type == 'SUBSCRIBED':
            result = _handle_apple_subscribed(transaction_info, renewal_info, product, user_id)
        
        elif notification_type == 'DID_RENEW':
            result = _handle_apple_did_renew(transaction_info, renewal_info, product, user_id)
        
        elif notification_type == 'EXPIRED':
            result = _handle_apple_expired(transaction_info, product)
        
        elif notification_type == 'REFUND':
            result = _handle_apple_refund(transaction_info, product)
        
        else:
            # Tipos no manejados: DID_CHANGE_RENEWAL_STATUS, GRACE_PERIOD_EXPIRED, etc.
            print(f"⚠️ Unhandled notification type: {notification_type}")
            return resp(200, {
                "message": f"Notification type {notification_type} acknowledged but not processed",
                "notification_uuid": notification_uuid
            })
        
        return resp(200, {
            "message": f"Notification {notification_type} processed successfully",
            "notification_uuid": notification_uuid,
            "original_transaction_id": original_transaction_id,
            "product": product['product_name'],
            "result": result
        })
    
    except ValueError as ve:
        print(f"Validation error: {ve}")
        return resp(400, {"message": "Invalid request", "detail": str(ve)})
    
    except Exception as e:
        print(f"Error processing Apple notification: {e}")
        import traceback
        traceback.print_exc()
        return resp(500, {"message": "Internal server error", "detail": str(e)})
