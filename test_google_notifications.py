"""
Test script para Google Play Real-Time Developer Notifications.

Simula diferentes tipos de notificaciones de Google Play Billing:
- SUBSCRIPTION_PURCHASED (4)
- SUBSCRIPTION_RENEWED (2)
- SUBSCRIPTION_EXPIRED (13)
- SUBSCRIPTION_REVOKED (12)

Uso:
    python test_google_notifications.py
"""

import requests
import json
import base64
from datetime import datetime, timedelta

# Configuración
API_ENDPOINT = "https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com"
GOOGLE_NOTIFICATIONS_PATH = "/dev/google/notifications"  # Incluye /dev prefix

# Package name de tu app en Google Play
PACKAGE_NAME = "com.safetrade.app"

# NOTA: Este endpoint requiere autenticación de Cognito.
# Para testing desde Google Pub/Sub, el servicio no necesita autenticación,
# pero para testing manual necesitarás un token de Cognito válido.

def create_google_notification(notification_type: int, subscription_id: str, purchase_token: str):
    """
    Crea una notificación de Google Play en formato Pub/Sub.
    
    Args:
        notification_type: Código de notificación (1-13)
        subscription_id: ID del producto (ej: "trader5_monthly")
        purchase_token: Token único de la compra
    """
    # Crear DeveloperNotification
    developer_notification = {
        "version": "1.0",
        "packageName": PACKAGE_NAME,
        "eventTimeMillis": str(int(datetime.now().timestamp() * 1000)),
        "subscriptionNotification": {
            "version": "1.0",
            "notificationType": notification_type,
            "purchaseToken": purchase_token,
            "subscriptionId": subscription_id
        }
    }
    
    # Convertir a JSON y encodear en base64
    json_str = json.dumps(developer_notification)
    data_base64 = base64.b64encode(json_str.encode('utf-8')).decode('utf-8')
    
    # Crear mensaje Pub/Sub
    pubsub_message = {
        "message": {
            "data": data_base64,
            "messageId": f"msg-{int(datetime.now().timestamp())}",
            "publishTime": datetime.utcnow().isoformat() + "Z"
        },
        "subscription": "projects/safetrade-iap/subscriptions/safetrade-billing-subscription"
    }
    
    return pubsub_message

def send_notification(notification_type: int, subscription_id: str, purchase_token: str, test_name: str):
    """
    Envía una notificación de prueba al endpoint.
    
    Args:
        notification_type: Código de notificación (1-13)
        subscription_id: ID del producto
        purchase_token: Token de la compra
        test_name: Nombre descriptivo del test
    """
    print(f"\n{'='*70}")
    print(f"🧪 Test: {test_name}")
    print(f"{'='*70}")
    print(f"📦 Product: {subscription_id}")
    print(f"🎫 Purchase Token: {purchase_token}")
    print(f"🔔 Notification Type: {notification_type}")
    
    payload = create_google_notification(notification_type, subscription_id, purchase_token)
    
    print(f"\n📤 Sending to: {API_ENDPOINT}{GOOGLE_NOTIFICATIONS_PATH}")
    print(f"📋 Payload (decoded):")
    decoded_data = json.loads(base64.b64decode(payload['message']['data']).decode('utf-8'))
    print(json.dumps(decoded_data, indent=2))
    
    try:
        response = requests.post(
            f"{API_ENDPOINT}{GOOGLE_NOTIFICATIONS_PATH}",
            json=payload,
            headers={"Content-Type": "application/json"},
            timeout=30
        )
        
        print(f"\n📥 Response:")
        print(f"   Status Code: {response.status_code}")
        print(f"   Headers: {dict(response.headers)}")
        
        if response.text:
            try:
                response_json = response.json()
                print(f"   Body: {json.dumps(response_json, indent=2)}")
            except:
                print(f"   Body (raw): {response.text}")
        
        if response.status_code == 200:
            print("✅ SUCCESS")
        else:
            print(f"❌ FAILED (Status: {response.status_code})")
            
    except requests.exceptions.RequestException as e:
        print(f"❌ ERROR: {str(e)}")

def run_all_tests():
    """Ejecuta todos los tests de notificaciones de Google Play."""
    
    print("="*70)
    print("🎮 Google Play Billing - Test de Notificaciones")
    print("="*70)
    print(f"🌐 Endpoint: {API_ENDPOINT}{GOOGLE_NOTIFICATIONS_PATH}")
    print(f"📦 Package: {PACKAGE_NAME}")
    print("="*70)
    
    # Test 1: SUBSCRIPTION_PURCHASED
    # NOTA: Este test fallará con 400 porque no hay user_id mapping
    # Primero debes llamar POST /purchase-tokens desde la app
    send_notification(
        notification_type=4,  # SUBSCRIPTION_PURCHASED
        subscription_id="trader1_monthly",
        purchase_token="test_purchase_token_new_subscription_123",
        test_name="Nueva Suscripción - Trader 1 Monthly"
    )
    
    input("\n⏸️  Press Enter para continuar con el siguiente test...")
    
    # Test 2: SUBSCRIPTION_RENEWED
    # Para este test, necesitas un purchase_token de una suscripción existente en DB
    send_notification(
        notification_type=2,  # SUBSCRIPTION_RENEWED
        subscription_id="trader5_monthly",
        purchase_token="existing_purchase_token_trader5",  # Cambiar por un token real de tu DB
        test_name="Renovación Automática - Trader 5 Monthly"
    )
    
    input("\n⏸️  Press Enter para continuar con el siguiente test...")
    
    # Test 3: SUBSCRIPTION_EXPIRED
    send_notification(
        notification_type=13,  # SUBSCRIPTION_EXPIRED
        subscription_id="trader2_yearly",
        purchase_token="existing_purchase_token_trader2",  # Cambiar por un token real
        test_name="Suscripción Expirada - Trader 2 Yearly"
    )
    
    input("\n⏸️  Press Enter para continuar con el siguiente test...")
    
    # Test 4: SUBSCRIPTION_REVOKED (Reembolso)
    send_notification(
        notification_type=12,  # SUBSCRIPTION_REVOKED
        subscription_id="trader3_monthly",
        purchase_token="existing_purchase_token_trader3",  # Cambiar por un token real
        test_name="Suscripción Revocada (Reembolso) - Trader 3"
    )
    
    input("\n⏸️  Press Enter para continuar con el siguiente test...")
    
    # Test 5: SUBSCRIPTION_RECOVERED
    send_notification(
        notification_type=1,  # SUBSCRIPTION_RECOVERED
        subscription_id="trader1_monthly",
        purchase_token="existing_purchase_token_recovered",  # Cambiar por un token real
        test_name="Suscripción Recuperada de On-Hold"
    )
    
    print("\n" + "="*70)
    print("✅ Todos los tests completados")
    print("="*70)
    print("\n📝 Notas importantes:")
    print("   1. SUBSCRIPTION_PURCHASED fallará con 400 si no existe purchase_token → user_id mapping")
    print("   2. Para testear renovaciones/expiraciones, usa purchase_tokens de la tabla 'access'")
    print("   3. Verifica los logs de CloudWatch para ver el procesamiento completo")
    print("\n🔍 Ver logs:")
    print("   aws logs tail /aws/lambda/safetrade-CrudFunction-... --since 5m --follow --profile safetrade")

def test_subscription_purchased_with_mapping():
    """
    Test específico para SUBSCRIPTION_PURCHASED.
    
    Primero debes registrar el purchase_token con:
    curl -X POST https://API_URL/purchase-tokens \
         -H "Content-Type: application/json" \
         -d '{
           "purchase_token": "test_new_purchase_12345",
           "cognito_sub": "<cognito_sub_real>",
           "platform": "google",
           "product_id": "trader5_monthly"
         }'
    """
    print("\n" + "="*70)
    print("🧪 Test Especial: SUBSCRIPTION_PURCHASED con User Mapping")
    print("="*70)
    
    purchase_token = "test_new_purchase_12345"
    
    print(f"\n⚠️  IMPORTANTE:")
    print(f"   Antes de ejecutar este test, debes registrar el purchase_token:")
    print(f"\n   curl -X POST {API_ENDPOINT}/purchase-tokens \\")
    print(f"        -H 'Content-Type: application/json' \\")
    print(f"        -d '{{")
    print(f"          \"purchase_token\": \"{purchase_token}\",")
    print(f"          \"cognito_sub\": \"<tu_cognito_sub>\",")
    print(f"          \"platform\": \"google\",")
    print(f"          \"product_id\": \"trader5_monthly\"")
    print(f"        }}'\n")
    
    response = input("¿Has registrado el purchase_token? (y/n): ")
    
    if response.lower() == 'y':
        send_notification(
            notification_type=4,  # SUBSCRIPTION_PURCHASED
            subscription_id="trader5_monthly",
            purchase_token=purchase_token,
            test_name="Nueva Compra con User Mapping"
        )
    else:
        print("\n❌ Test cancelado. Registra el purchase_token primero.")

def check_database_after_tests():
    """
    Instrucciones para verificar la base de datos después de los tests.
    """
    print("\n" + "="*70)
    print("🔍 Verificación en Base de Datos")
    print("="*70)
    
    print("\nConéctate a PostgreSQL y ejecuta:")
    print("""
-- Ver todas las subscripciones de Google
SELECT 
    a.access_id,
    a.original_transaction_id AS purchase_token,
    a.platform,
    a.status_id,
    s.status_name,
    a.expiring_timestamp,
    a.auto_renew_status,
    p.product_name,
    p.google_product_id,
    c.channel_name AS trader_name
FROM access a
LEFT JOIN status s ON a.status_id = s.status_id
LEFT JOIN product p ON a.product_id = p.product_id
LEFT JOIN channel c ON a.trader_id = c.channel_id
WHERE a.platform = 'google'
ORDER BY a.created_at DESC
LIMIT 10;

-- Ver transacciones de pago de Google
SELECT 
    pt.payment_transaction_id,
    pt.payment_gateway_id AS purchase_token,
    pt.amount,
    pt.status_id,
    s.status_name,
    pt.created_at
FROM payment_transaction pt
LEFT JOIN status s ON pt.status_id = s.status_id
WHERE pt.payment_gateway_id LIKE 'test_purchase%'
   OR pt.payment_gateway_id LIKE 'existing_purchase%'
ORDER BY pt.created_at DESC
LIMIT 10;

-- Ver mapeos de purchase_token → user_id
SELECT * FROM purchase_token_mapping
ORDER BY created_at DESC
LIMIT 10;
""")

if __name__ == "__main__":
    import sys
    
    if len(sys.argv) > 1:
        if sys.argv[1] == "--new-purchase":
            test_subscription_purchased_with_mapping()
        elif sys.argv[1] == "--check-db":
            check_database_after_tests()
        else:
            print("Opciones disponibles:")
            print("  python test_google_notifications.py              # Ejecutar todos los tests")
            print("  python test_google_notifications.py --new-purchase  # Test de nueva compra")
            print("  python test_google_notifications.py --check-db     # Ver queries de verificación")
    else:
        run_all_tests()
        print("\n💡 Tip: Ejecuta 'python test_google_notifications.py --check-db' para ver queries de verificación")
