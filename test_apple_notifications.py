"""
Script de prueba para el endpoint de notificaciones de Apple StoreKit 2.

Este script simula diferentes tipos de notificaciones que Apple enviaría
al endpoint /dev/apple/notifications.

Uso:
    python test_apple_notifications.py

Requisitos:
    - pip install requests pyjwt cryptography
"""

import json
import base64
import requests
from datetime import datetime, timezone, timedelta

# Configuración
API_BASE_URL = "https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com"
# Para testing local con SAM: API_BASE_URL = "http://localhost:3000"

def create_mock_jws(payload_data):
    """
    Crea un JWS simulado (NO FIRMADO - solo para testing).
    En producción, Apple envía JWS reales firmados.
    
    Args:
        payload_data (dict): Datos del payload a codificar
    
    Returns:
        str: JWS simulado en formato header.payload.signature
    """
    # Header (simulado)
    header = {
        "alg": "ES256",
        "x5c": ["MOCK_CERTIFICATE"]
    }
    
    # Codificar header y payload en base64
    header_b64 = base64.urlsafe_b64encode(
        json.dumps(header).encode()
    ).decode().rstrip('=')
    
    payload_b64 = base64.urlsafe_b64encode(
        json.dumps(payload_data).encode()
    ).decode().rstrip('=')
    
    # Firma simulada (en testing real, esto vendría de Apple)
    signature = "MOCK_SIGNATURE_FOR_TESTING"
    
    return f"{header_b64}.{payload_b64}.{signature}"


def test_subscribed_notification():
    """
    Simula una notificación SUBSCRIBED (compra inicial de suscripción).
    """
    print("\n" + "="*60)
    print("TEST 1: SUBSCRIBED (Compra Inicial)")
    print("="*60)
    
    # Datos de la transacción
    now = int(datetime.now(timezone.utc).timestamp() * 1000)
    expires = int((datetime.now(timezone.utc) + timedelta(days=30)).timestamp() * 1000)
    
    transaction_info = {
        "originalTransactionId": "1000000123456789",
        "transactionId": "2000000123456789",
        "productId": "com.safetrade.trader5.monthly",
        "purchaseDate": now,
        "expiresDate": expires,
        "appAccountToken": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",  # cognito_sub del usuario
        "type": "Auto-Renewable Subscription",
        "transactionReason": "PURCHASE"
    }
    
    renewal_info = {
        "originalTransactionId": "1000000123456789",
        "autoRenewProductId": "com.safetrade.trader5.monthly",
        "autoRenewStatus": 1,  # 1 = auto-renew ON
        "expirationIntent": None
    }
    
    # Crear JWS simulados
    signed_transaction = create_mock_jws(transaction_info)
    signed_renewal = create_mock_jws(renewal_info)
    
    # Payload completo de la notificación
    notification_payload = {
        "notificationType": "SUBSCRIBED",
        "subtype": "INITIAL_BUY",
        "notificationUUID": "12345678-1234-1234-1234-123456789012",
        "data": {
            "signedTransactionInfo": signed_transaction,
            "signedRenewalInfo": signed_renewal,
            "environment": "Sandbox",
            "status": 1
        },
        "version": "2.0",
        "signedDate": now
    }
    
    # Enviar notificación
    response = requests.post(
        f"{API_BASE_URL}/dev/apple/notifications",
        json=notification_payload,
        headers={"Content-Type": "application/json"}
    )
    
    print(f"Status Code: {response.status_code}")
    print(f"Response: {json.dumps(response.json(), indent=2)}")
    
    return response.status_code == 200


def test_did_renew_notification():
    """
    Simula una notificación DID_RENEW (renovación automática).
    """
    print("\n" + "="*60)
    print("TEST 2: DID_RENEW (Renovación Automática)")
    print("="*60)
    
    now = int(datetime.now(timezone.utc).timestamp() * 1000)
    new_expires = int((datetime.now(timezone.utc) + timedelta(days=60)).timestamp() * 1000)
    
    transaction_info = {
        "originalTransactionId": "1000000123456789",  # Mismo que SUBSCRIBED
        "transactionId": "3000000123456789",  # Nuevo ID de transacción
        "productId": "com.safetrade.trader5.monthly",
        "purchaseDate": now,
        "expiresDate": new_expires,
        "type": "Auto-Renewable Subscription",
        "transactionReason": "RENEWAL"
    }
    
    renewal_info = {
        "originalTransactionId": "1000000123456789",
        "autoRenewProductId": "com.safetrade.trader5.monthly",
        "autoRenewStatus": 1,
        "expirationIntent": None
    }
    
    signed_transaction = create_mock_jws(transaction_info)
    signed_renewal = create_mock_jws(renewal_info)
    
    notification_payload = {
        "notificationType": "DID_RENEW",
        "subtype": "AUTO_RENEW",
        "notificationUUID": "22345678-2234-2234-2234-223456789012",
        "data": {
            "signedTransactionInfo": signed_transaction,
            "signedRenewalInfo": signed_renewal,
            "environment": "Sandbox",
            "status": 1
        },
        "version": "2.0",
        "signedDate": now
    }
    
    response = requests.post(
        f"{API_BASE_URL}/dev/apple/notifications",
        json=notification_payload,
        headers={"Content-Type": "application/json"}
    )
    
    print(f"Status Code: {response.status_code}")
    print(f"Response: {json.dumps(response.json(), indent=2)}")
    
    return response.status_code == 200


def test_expired_notification():
    """
    Simula una notificación EXPIRED (suscripción expirada).
    """
    print("\n" + "="*60)
    print("TEST 3: EXPIRED (Suscripción Expirada)")
    print("="*60)
    
    now = int(datetime.now(timezone.utc).timestamp() * 1000)
    past_date = int((datetime.now(timezone.utc) - timedelta(days=1)).timestamp() * 1000)
    
    transaction_info = {
        "originalTransactionId": "1000000123456789",
        "transactionId": "4000000123456789",
        "productId": "com.safetrade.trader5.monthly",
        "purchaseDate": past_date,
        "expiresDate": past_date,
        "type": "Auto-Renewable Subscription"
    }
    
    signed_transaction = create_mock_jws(transaction_info)
    
    notification_payload = {
        "notificationType": "EXPIRED",
        "subtype": "VOLUNTARY",
        "notificationUUID": "32345678-3234-3234-3234-323456789012",
        "data": {
            "signedTransactionInfo": signed_transaction,
            "environment": "Sandbox",
            "status": 2
        },
        "version": "2.0",
        "signedDate": now
    }
    
    response = requests.post(
        f"{API_BASE_URL}/dev/apple/notifications",
        json=notification_payload,
        headers={"Content-Type": "application/json"}
    )
    
    print(f"Status Code: {response.status_code}")
    print(f"Response: {json.dumps(response.json(), indent=2)}")
    
    return response.status_code == 200


def test_refund_notification():
    """
    Simula una notificación REFUND (reembolso procesado).
    """
    print("\n" + "="*60)
    print("TEST 4: REFUND (Reembolso)")
    print("="*60)
    
    now = int(datetime.now(timezone.utc).timestamp() * 1000)
    
    transaction_info = {
        "originalTransactionId": "1000000123456789",
        "transactionId": "5000000123456789",
        "productId": "com.safetrade.trader5.monthly",
        "purchaseDate": now,
        "type": "Auto-Renewable Subscription",
        "revocationDate": now,
        "revocationReason": 1  # 1 = customer requested refund
    }
    
    signed_transaction = create_mock_jws(transaction_info)
    
    notification_payload = {
        "notificationType": "REFUND",
        "subtype": None,
        "notificationUUID": "42345678-4234-4234-4234-423456789012",
        "data": {
            "signedTransactionInfo": signed_transaction,
            "environment": "Sandbox",
            "status": 0
        },
        "version": "2.0",
        "signedDate": now
    }
    
    response = requests.post(
        f"{API_BASE_URL}/dev/apple/notifications",
        json=notification_payload,
        headers={"Content-Type": "application/json"}
    )
    
    print(f"Status Code: {response.status_code}")
    print(f"Response: {json.dumps(response.json(), indent=2)}")
    
    return response.status_code == 200


def test_invalid_product():
    """
    Simula una notificación con un producto que no existe en la DB.
    """
    print("\n" + "="*60)
    print("TEST 5: Invalid Product (Producto No Existe)")
    print("="*60)
    
    now = int(datetime.now(timezone.utc).timestamp() * 1000)
    expires = int((datetime.now(timezone.utc) + timedelta(days=30)).timestamp() * 1000)
    
    transaction_info = {
        "originalTransactionId": "9000000123456789",
        "transactionId": "9100000123456789",
        "productId": "com.safetrade.trader999.monthly",  # Producto inexistente
        "purchaseDate": now,
        "expiresDate": expires,
        "appAccountToken": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
        "type": "Auto-Renewable Subscription"
    }
    
    signed_transaction = create_mock_jws(transaction_info)
    
    notification_payload = {
        "notificationType": "SUBSCRIBED",
        "subtype": "INITIAL_BUY",
        "notificationUUID": "52345678-5234-5234-5234-523456789012",
        "data": {
            "signedTransactionInfo": signed_transaction,
            "environment": "Sandbox",
            "status": 1
        },
        "version": "2.0",
        "signedDate": now
    }
    
    response = requests.post(
        f"{API_BASE_URL}/dev/apple/notifications",
        json=notification_payload,
        headers={"Content-Type": "application/json"}
    )
    
    print(f"Status Code: {response.status_code}")
    print(f"Response: {json.dumps(response.json(), indent=2)}")
    
    # Esperamos 404 para producto no encontrado
    return response.status_code == 404


def main():
    """
    Ejecuta todos los tests.
    """
    print("╔" + "="*58 + "╗")
    print("║  Apple StoreKit 2 Notifications - Test Suite           ║")
    print("║  Endpoint: /dev/apple/notifications                    ║")
    print("╚" + "="*58 + "╝")
    
    results = {
        "SUBSCRIBED": False,
        "DID_RENEW": False,
        "EXPIRED": False,
        "REFUND": False,
        "Invalid Product": False
    }
    
    try:
        results["SUBSCRIBED"] = test_subscribed_notification()
    except Exception as e:
        print(f"❌ Error en test SUBSCRIBED: {e}")
    
    try:
        results["DID_RENEW"] = test_did_renew_notification()
    except Exception as e:
        print(f"❌ Error en test DID_RENEW: {e}")
    
    try:
        results["EXPIRED"] = test_expired_notification()
    except Exception as e:
        print(f"❌ Error en test EXPIRED: {e}")
    
    try:
        results["REFUND"] = test_refund_notification()
    except Exception as e:
        print(f"❌ Error en test REFUND: {e}")
    
    try:
        results["Invalid Product"] = test_invalid_product()
    except Exception as e:
        print(f"❌ Error en test Invalid Product: {e}")
    
    # Resumen
    print("\n" + "="*60)
    print("RESUMEN DE TESTS")
    print("="*60)
    
    for test_name, passed in results.items():
        status = "✅ PASSED" if passed else "❌ FAILED"
        print(f"{test_name:20s}: {status}")
    
    total_passed = sum(results.values())
    total_tests = len(results)
    
    print("\n" + f"Total: {total_passed}/{total_tests} tests passed")
    
    if total_passed == total_tests:
        print("\n🎉 ¡Todos los tests pasaron exitosamente!")
    else:
        print("\n⚠️ Algunos tests fallaron. Revisa los logs de CloudWatch.")


if __name__ == "__main__":
    main()
