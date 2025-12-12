"""
Google Play In-App Purchase notification handlers and utilities.

This module handles Google Play Real-Time Developer Notifications for:
- SUBSCRIPTION_PURCHASED (4): New subscription
- SUBSCRIPTION_RENEWED (2): Subscription renewal
- SUBSCRIPTION_EXPIRED (13): Subscription expiration
- SUBSCRIPTION_REVOKED (12): Refund/cancellation
- SUBSCRIPTION_RECOVERED (1): Recovery from grace period

For production, implement Google Play Developer API verification.
"""

import json
import base64
from datetime import datetime, timezone, timedelta
from db import fetch_one, execute, execute_returning
from utils import resp, parse_body
from schemas import GoogleDeveloperNotification

# Google Play Notification Types (subscriptionNotification.notificationType)
GOOGLE_SUBSCRIPTION_RECOVERED = 1
GOOGLE_SUBSCRIPTION_RENEWED = 2
GOOGLE_SUBSCRIPTION_CANCELED = 3
GOOGLE_SUBSCRIPTION_PURCHASED = 4
GOOGLE_SUBSCRIPTION_ON_HOLD = 5
GOOGLE_SUBSCRIPTION_IN_GRACE_PERIOD = 6
GOOGLE_SUBSCRIPTION_RESTARTED = 7
GOOGLE_SUBSCRIPTION_PRICE_CHANGE_CONFIRMED = 8
GOOGLE_SUBSCRIPTION_DEFERRED = 9
GOOGLE_SUBSCRIPTION_PAUSED = 10
GOOGLE_SUBSCRIPTION_PAUSE_SCHEDULE_CHANGED = 11
GOOGLE_SUBSCRIPTION_REVOKED = 12
GOOGLE_SUBSCRIPTION_EXPIRED = 13

# One-time product notification types
GOOGLE_ONE_TIME_PRODUCT_PURCHASED = 1
GOOGLE_ONE_TIME_PRODUCT_CANCELED = 2


def _get_product_by_google_id(google_product_id):
    """
    Busca el producto interno y trader_id usando el google_product_id.
    
    Args:
        google_product_id (str): ID del producto de Google (ej: "trader5_monthly")
    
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
                p.google_product_id,
                c.trader_id
            FROM product p
            LEFT JOIN channel c ON c.channel_id::text = 
                REGEXP_REPLACE(p.google_product_id, '^trader(\\d+)_.*$', '\\1')
            WHERE p.google_product_id = %s
            LIMIT 1;
            """,
            (google_product_id,)
        )
        
        if not product:
            print(f"⚠️ Product not found for google_product_id: {google_product_id}")
            return None
        
        return product
    
    except Exception as e:
        print(f"Error fetching product by google_product_id: {e}")
        return None


def _verify_google_purchase_token(package_name, product_id, purchase_token):
    """
    Verifica un purchase token con la API de Google Play Developer.
    
    En producción, debes hacer una llamada a la API de Google Play para obtener
    los detalles de la compra y verificar su validez.
    
    API Endpoint:
    - Subscriptions: https://androidpublisher.googleapis.com/androidpublisher/v3/applications/{packageName}/purchases/subscriptions/{subscriptionId}/tokens/{token}
    - Products: https://androidpublisher.googleapis.com/androidpublisher/v3/applications/{packageName}/purchases/products/{productId}/tokens/{token}
    
    Args:
        package_name (str): Package name de la app (ej: "com.safetrade.app")
        product_id (str): ID del producto (ej: "trader5_monthly")
        purchase_token (str): Token de compra de Google
    
    Returns:
        dict: Datos de la compra desde Google API
        None: Si la verificación falla
    """
    # TODO: Implementar llamada real a Google Play Developer API
    # Por ahora, retornamos datos simulados para desarrollo
    
    print(f"⚠️ MOCK: Verifying Google purchase token: {purchase_token[:20]}...")
    
    # En producción, usar google-auth y google-api-python-client:
    # from google.oauth2 import service_account
    # from googleapiclient.discovery import build
    # 
    # credentials = service_account.Credentials.from_service_account_file(
    #     'path/to/service-account.json',
    #     scopes=['https://www.googleapis.com/auth/androidpublisher']
    # )
    # 
    # service = build('androidpublisher', 'v3', credentials=credentials)
    # result = service.purchases().subscriptions().get(
    #     packageName=package_name,
    #     subscriptionId=product_id,
    #     token=purchase_token
    # ).execute()
    
    # Mock data para desarrollo
    return {
        "kind": "androidpublisher#subscriptionPurchase",
        "startTimeMillis": str(int(datetime.now(timezone.utc).timestamp() * 1000)),
        "expiryTimeMillis": str(int((datetime.now(timezone.utc) + timedelta(days=30)).timestamp() * 1000)),
        "autoRenewing": True,
        "priceCurrencyCode": "USD",
        "priceAmountMicros": "9990000",  # $9.99
        "countryCode": "US",
        "paymentState": 1,  # 1 = paid
        "orderId": f"GPA.{purchase_token[:10]}..{purchase_token[-10:]}"
    }


def _create_payment_transaction(user_id, product_id, access_id, transaction_id_gateway, amount, status_id):
    """
    Crea un registro en payment_transaction.
    
    Args:
        user_id (int): ID del usuario
        product_id (int): ID del producto
        access_id (int): ID del access relacionado
        transaction_id_gateway (str): ID de transacción de Google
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


def _handle_google_subscription_purchased(notification, purchase_data, product, user_id):
    """
    Maneja SUBSCRIPTION_PURCHASED (nueva suscripción).
    
    Args:
        notification (dict): Google subscription notification
        purchase_data (dict): Datos de la compra desde Google API
        product (dict): Información del producto desde DB
        user_id (int): ID del usuario
    
    Returns:
        dict: Registro de access creado
    """
    try:
        purchase_token = notification['purchaseToken']
        
        # Convertir timestamp de milisegundos a datetime
        expiry_millis = int(purchase_data.get('expiryTimeMillis', 0))
        expiring_dt = datetime.fromtimestamp(expiry_millis / 1000, tz=timezone.utc) if expiry_millis else None
        
        auto_renew = purchase_data.get('autoRenewing', False)
        order_id = purchase_data.get('orderId', purchase_token)
        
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
                purchase_token,  # Google usa purchase_token como identificador único
                'google',
                auto_renew,
                1,  # Active
                product['product_id'],
                product.get('trader_id'),
            )
        )
        
        # Registrar en payment_transaction
        price_micros = int(purchase_data.get('priceAmountMicros', 0))
        amount = price_micros / 1000000  # Convertir micros a dólares
        
        _create_payment_transaction(
            user_id=user_id,
            product_id=product['product_id'],
            access_id=access_record['access_id'],
            transaction_id_gateway=order_id,
            amount=amount or product.get('price', 0),
            status_id=1
        )
        
        print(f"✅ GOOGLE SUBSCRIPTION_PURCHASED: Created access_id={access_record['access_id']} for user_id={user_id}")
        return access_record
    
    except Exception as e:
        print(f"❌ Error handling Google SUBSCRIPTION_PURCHASED: {e}")
        raise


def _handle_google_subscription_renewed(notification, purchase_data, product):
    """
    Maneja SUBSCRIPTION_RENEWED (renovación automática).
    
    Args:
        notification (dict): Google subscription notification
        purchase_data (dict): Datos de la compra desde Google API
        product (dict): Información del producto desde DB
    
    Returns:
        dict: Registro de access actualizado
    """
    try:
        purchase_token = notification['purchaseToken']
        
        # Convertir timestamp
        expiry_millis = int(purchase_data.get('expiryTimeMillis', 0))
        expiring_dt = datetime.fromtimestamp(expiry_millis / 1000, tz=timezone.utc) if expiry_millis else None
        
        auto_renew = purchase_data.get('autoRenewing', False)
        
        # Actualizar access
        execute(
            """
            UPDATE access
            SET expiring_timestamp = %s,
                auto_renew_status = %s,
                updated_at = NOW()
            WHERE original_transaction_id = %s;
            """,
            (expiring_dt, auto_renew, purchase_token)
        )
        
        # Obtener access_id
        access_record = fetch_one(
            "SELECT access_id, user_id FROM access WHERE original_transaction_id = %s LIMIT 1;",
            (purchase_token,)
        )
        
        if access_record:
            # Registrar renovación
            price_micros = int(purchase_data.get('priceAmountMicros', 0))
            amount = price_micros / 1000000
            order_id = purchase_data.get('orderId', purchase_token)
            
            _create_payment_transaction(
                user_id=access_record['user_id'],
                product_id=product['product_id'],
                access_id=access_record['access_id'],
                transaction_id_gateway=order_id,
                amount=amount or product.get('price', 0),
                status_id=1
            )
            
            print(f"✅ GOOGLE SUBSCRIPTION_RENEWED: Updated access for token={purchase_token[:20]}..., new expiry={expiring_dt}")
            return access_record
        else:
            print(f"⚠️ GOOGLE SUBSCRIPTION_RENEWED: Access not found for token={purchase_token[:20]}...")
            return None
    
    except Exception as e:
        print(f"❌ Error handling Google SUBSCRIPTION_RENEWED: {e}")
        raise


def _handle_google_subscription_expired(notification):
    """
    Maneja SUBSCRIPTION_EXPIRED (suscripción expirada).
    
    Args:
        notification (dict): Google subscription notification
    
    Returns:
        bool: True si se actualizó correctamente
    """
    try:
        purchase_token = notification['purchaseToken']
        
        execute(
            """
            UPDATE access
            SET status_id = 2,  -- Expired
                updated_at = NOW()
            WHERE original_transaction_id = %s;
            """,
            (purchase_token,)
        )
        
        print(f"✅ GOOGLE SUBSCRIPTION_EXPIRED: Deactivated subscription for token={purchase_token[:20]}...")
        return True
    
    except Exception as e:
        print(f"❌ Error handling Google SUBSCRIPTION_EXPIRED: {e}")
        raise


def _handle_google_subscription_revoked(notification):
    """
    Maneja SUBSCRIPTION_REVOKED (reembolso/revocación).
    
    Args:
        notification (dict): Google subscription notification
    
    Returns:
        bool: True si se procesó correctamente
    """
    try:
        purchase_token = notification['purchaseToken']
        
        execute(
            """
            UPDATE access
            SET status_id = 3,  -- Refunded
                updated_at = NOW()
            WHERE original_transaction_id = %s;
            """,
            (purchase_token,)
        )
        
        # Registrar reembolso en payment_transaction
        access_record = fetch_one(
            "SELECT access_id, user_id, product_id FROM access WHERE original_transaction_id = %s LIMIT 1;",
            (purchase_token,)
        )
        
        if access_record:
            product = fetch_one(
                "SELECT price FROM product WHERE product_id = %s;",
                (access_record['product_id'],)
            )
            
            _create_payment_transaction(
                user_id=access_record['user_id'],
                product_id=access_record['product_id'],
                access_id=access_record['access_id'],
                transaction_id_gateway=f"REFUND_{purchase_token[:20]}",
                amount=-abs(product.get('price', 0)),
                status_id=3
            )
        
        print(f"✅ GOOGLE SUBSCRIPTION_REVOKED: Processed refund for token={purchase_token[:20]}...")
        return True
    
    except Exception as e:
        print(f"❌ Error handling Google SUBSCRIPTION_REVOKED: {e}")
        raise


def handle_google_notification(event, qs, params):
    """
    Endpoint para recibir notificaciones de Google Play Billing (Real-Time Developer Notifications).
    
    Google envía notificaciones vía Cloud Pub/Sub en formato:
    {
      "message": {
        "data": "<base64-encoded DeveloperNotification>",
        "messageId": "123456789",
        "publishTime": "2024-01-10T14:30:00Z"
      },
      "subscription": "projects/PROJECT_ID/subscriptions/SUBSCRIPTION_ID"
    }
    
    Este endpoint:
    1. Decodifica el mensaje base64 de Pub/Sub
    2. Extrae la notificación de suscripción
    3. Verifica el purchase_token con Google Play API
    4. Procesa según notificationType:
       - SUBSCRIPTION_PURCHASED (4): Crear access
       - SUBSCRIPTION_RENEWED (2): Actualizar expiring_timestamp
       - SUBSCRIPTION_EXPIRED (13): Marcar como inactivo
       - SUBSCRIPTION_REVOKED (12): Procesar reembolso
    
    Args:
        event: Lambda event con el body de Pub/Sub
        qs: Query string parameters
        params: Path parameters
    
    Returns:
        HTTP response con status 200
    """
    try:
        # Parsear body
        body = parse_body(event)
        
        # Extraer mensaje de Pub/Sub
        if 'message' not in body:
            return resp(400, {"message": "Invalid Pub/Sub message: missing 'message' field"})
        
        pubsub_message = body['message']
        message_id = pubsub_message.get('messageId', 'unknown')
        
        # Decodificar data (base64)
        if 'data' not in pubsub_message:
            # Puede ser notificación de test
            if 'attributes' in pubsub_message:
                print(f"📬 Google Test Notification received: {message_id}")
                return resp(200, {"message": "Test notification acknowledged"})
            return resp(400, {"message": "Invalid Pub/Sub message: missing 'data' field"})
        
        data_b64 = pubsub_message['data']
        data_json = base64.b64decode(data_b64).decode('utf-8')
        developer_notification = json.loads(data_json)
        
        print(f"📬 Google Notification received: messageId={message_id}")
        
        # Validar con Pydantic
        try:
            validated_notification = GoogleDeveloperNotification(**developer_notification)
        except Exception as validation_error:
            print(f"Validation error: {validation_error}")
            return resp(400, {"message": "Invalid DeveloperNotification format", "detail": str(validation_error)})
        
        # Procesar según tipo de notificación
        if validated_notification.testNotification:
            print(f"✅ Google Test Notification: version={validated_notification.testNotification.get('version')}")
            return resp(200, {"message": "Test notification acknowledged", "messageId": message_id})
        
        # Notificación de suscripción
        if validated_notification.subscriptionNotification:
            sub_notif = validated_notification.subscriptionNotification
            notification_type = sub_notif.notificationType
            purchase_token = sub_notif.purchaseToken
            product_id_google = sub_notif.subscriptionId
            package_name = validated_notification.packageName
            
            print(f"Subscription notification: type={notification_type}, product={product_id_google}")
            
            # Mapear producto
            product = _get_product_by_google_id(product_id_google)
            if not product:
                return resp(404, {
                    "message": f"Product not found for google_product_id: {product_id_google}",
                    "notification_type": notification_type
                })
            
            # Verificar purchase token con Google API
            purchase_data = _verify_google_purchase_token(package_name, product_id_google, purchase_token)
            if not purchase_data:
                return resp(400, {"message": "Failed to verify purchase token with Google Play API"})
            
            # Obtener user_id (Google no provee identificador directo en notificaciones)
            # Opción 1: Buscar en access existente por purchase_token
            # Opción 2: Tu app debe enviar el user_id/cognito_sub cuando hace la compra inicial
            #           y guardarlo en una tabla de mapeo purchase_token → user_id
            
            user_id = None
            
            # Para PURCHASED, necesitas identificar al usuario
            if notification_type == GOOGLE_SUBSCRIPTION_PURCHASED:
                # Buscar en purchase_token_mapping
                mapping = fetch_one(
                    "SELECT user_id FROM purchase_token_mapping WHERE purchase_token = %s LIMIT 1;",
                    (purchase_token,)
                )
                user_id = mapping['user_id'] if mapping else None
                
                if not user_id:
                    return resp(400, {
                        "message": "Cannot determine user_id for SUBSCRIPTION_PURCHASED",
                        "hint": "App should call POST /purchase-tokens after purchase to register mapping"
                    })
            
            # Para renovaciones/expiración, buscar user existente
            if notification_type in [GOOGLE_SUBSCRIPTION_RENEWED, GOOGLE_SUBSCRIPTION_EXPIRED, 
                                     GOOGLE_SUBSCRIPTION_REVOKED, GOOGLE_SUBSCRIPTION_RECOVERED]:
                existing_access = fetch_one(
                    "SELECT user_id FROM access WHERE original_transaction_id = %s LIMIT 1;",
                    (purchase_token,)
                )
                user_id = existing_access['user_id'] if existing_access else None
            
            # Procesar según tipo
            result = None
            
            if notification_type == GOOGLE_SUBSCRIPTION_PURCHASED:
                result = _handle_google_subscription_purchased(
                    sub_notif.dict(), purchase_data, product, user_id
                )
            
            elif notification_type in [GOOGLE_SUBSCRIPTION_RENEWED, GOOGLE_SUBSCRIPTION_RECOVERED]:
                result = _handle_google_subscription_renewed(
                    sub_notif.dict(), purchase_data, product
                )
            
            elif notification_type == GOOGLE_SUBSCRIPTION_EXPIRED:
                result = _handle_google_subscription_expired(sub_notif.dict())
            
            elif notification_type in [GOOGLE_SUBSCRIPTION_REVOKED, GOOGLE_SUBSCRIPTION_CANCELED]:
                result = _handle_google_subscription_revoked(sub_notif.dict())
            
            else:
                print(f"⚠️ Unhandled Google notification type: {notification_type}")
                return resp(200, {
                    "message": f"Notification type {notification_type} acknowledged but not processed",
                    "messageId": message_id
                })
            
            return resp(200, {
                "message": f"Google notification type {notification_type} processed successfully",
                "messageId": message_id,
                "purchase_token": purchase_token[:20] + "...",
                "product": product['product_name'],
                "result": result
            })
        
        # Tipo de notificación no soportado
        return resp(200, {
            "message": "Notification acknowledged but not processed (unsupported type)",
            "messageId": message_id
        })
    
    except Exception as e:
        print(f"Error processing Google notification: {e}")
        import traceback
        traceback.print_exc()
        return resp(500, {"message": "Internal server error", "detail": str(e)})
