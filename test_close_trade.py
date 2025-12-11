"""
Test script para el endpoint PATCH /trade/{id}/close

Este script prueba el cierre manual de un trade por parte del trader.
Automáticamente carga el token de Cognito desde .cognito_token.json

Uso:
    # Con token guardado (recomendado)
    python test_close_trade.py
    
    # Especificar trade_id
    python test_close_trade.py --trade-id 140
    
    # Con precio y notas
    python test_close_trade.py --trade-id 140 --price 1.2345 --notes "Mercado volátil"
"""

import requests
import json
import os
import sys
import argparse
from datetime import datetime

# Configuración
API_BASE_URL = "https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/dev"
CLOSE_TRADE_ENDPOINT = f"{API_BASE_URL}/trade/{{trade_id}}/close"
TOKEN_FILE = ".cognito_token.json"


def load_token():
    """Carga el token desde archivo local."""
    try:
        if not os.path.exists(TOKEN_FILE):
            print(f"❌ No se encontró archivo de token: {TOKEN_FILE}")
            print("   Ejecuta primero: python get_cognito_token.py -u USER -p PASS --save")
            return None
        
        with open(TOKEN_FILE, 'r') as f:
            token_data = json.load(f)
        
        # Verificar si el token ha expirado
        expires_at = datetime.fromisoformat(token_data['expires_at'])
        if datetime.now() >= expires_at:
            print("⚠️  El token guardado ha expirado")
            print("   Ejecuta: python get_cognito_token.py --use-saved")
            return None
        
        time_left = (expires_at - datetime.now()).total_seconds()
        print(f"✅ Token cargado (expira en {int(time_left)} segundos)")
        
        return token_data['id_token']
        
    except Exception as e:
        print(f"⚠️  Error cargando token: {e}")
        return None

def test_close_trade(trade_id, close_price=None, notes=None, auth_token=None):
    """
    Prueba el cierre manual de un trade.
    
    Args:
        trade_id (int): ID del trade a cerrar
        close_price (float, optional): Precio de cierre
        notes (str, optional): Notas sobre el cierre
        auth_token (str, optional): Token de autorización (si se requiere)
    """
    print("="*70)
    print(f"🧪 Test: Cerrar Trade Manualmente")
    print("="*70)
    print(f"Trade ID: {trade_id}")
    if close_price:
        print(f"Close Price: {close_price}")
    if notes:
        print(f"Notes: {notes}")
    
    # Preparar payload
    payload = {}
    if close_price:
        payload['close_price'] = close_price
    if notes:
        payload['notes'] = notes
    
    # Preparar headers
    headers = {"Content-Type": "application/json"}
    if auth_token:
        headers["Authorization"] = f"Bearer {auth_token}"
    
    # Enviar request
    url = CLOSE_TRADE_ENDPOINT.format(trade_id=trade_id)
    print(f"\n📤 Sending PATCH to: {url}")
    print(f"📋 Payload: {json.dumps(payload, indent=2)}")
    
    try:
        response = requests.patch(
            url,
            json=payload,
            headers=headers,
            timeout=10
        )
        
        print(f"\n📥 Response:")
        print(f"   Status Code: {response.status_code}")
        
        if response.text:
            try:
                response_json = response.json()
                print(f"   Body: {json.dumps(response_json, indent=2)}")
            except:
                print(f"   Body (raw): {response.text}")
        
        if response.status_code == 200:
            print("\n✅ SUCCESS - Trade closed successfully")
            return response.json()
        elif response.status_code == 400:
            print("\n⚠️  WARNING - Trade may already be closed or in invalid status")
            return None
        elif response.status_code == 404:
            print("\n❌ FAILED - Trade not found")
            return None
        elif response.status_code == 401:
            print("\n🔒 UNAUTHORIZED - Authentication required")
            return None
        else:
            print(f"\n❌ FAILED - Status: {response.status_code}")
            return None
            
    except requests.exceptions.RequestException as e:
        print(f"\n❌ ERROR: {str(e)}")
        return None

def test_close_already_closed(trade_id, auth_token=None):
    """
    Prueba cerrar un trade que ya está cerrado (debe fallar).
    """
    print("\n" + "="*70)
    print(f"🧪 Test: Intentar Cerrar Trade Ya Cerrado")
    print("="*70)
    print(f"Trade ID: {trade_id}")
    
    headers = {"Content-Type": "application/json"}
    if auth_token:
        headers["Authorization"] = f"Bearer {auth_token}"
    
    url = CLOSE_TRADE_ENDPOINT.format(trade_id=trade_id)
    
    try:
        response = requests.patch(url, json={}, headers=headers, timeout=10)
        
        print(f"\n📥 Response:")
        print(f"   Status Code: {response.status_code}")
        
        if response.text:
            try:
                response_json = response.json()
                print(f"   Body: {json.dumps(response_json, indent=2)}")
            except:
                print(f"   Body (raw): {response.text}")
        
        if response.status_code == 400:
            print("\n✅ EXPECTED - Trade already closed (400 Bad Request)")
        else:
            print(f"\n⚠️  UNEXPECTED - Expected 400, got {response.status_code}")
            
    except requests.exceptions.RequestException as e:
        print(f"\n❌ ERROR: {str(e)}")

def test_close_nonexistent_trade(auth_token=None):
    """
    Prueba cerrar un trade que no existe (debe devolver 404).
    """
    print("\n" + "="*70)
    print(f"🧪 Test: Intentar Cerrar Trade Inexistente")
    print("="*70)
    
    fake_trade_id = 999999
    print(f"Trade ID: {fake_trade_id} (no existe)")
    
    headers = {"Content-Type": "application/json"}
    if auth_token:
        headers["Authorization"] = f"Bearer {auth_token}"
    
    url = CLOSE_TRADE_ENDPOINT.format(trade_id=fake_trade_id)
    
    try:
        response = requests.patch(url, json={}, headers=headers, timeout=10)
        
        print(f"\n📥 Response:")
        print(f"   Status Code: {response.status_code}")
        
        if response.text:
            try:
                response_json = response.json()
                print(f"   Body: {json.dumps(response_json, indent=2)}")
            except:
                print(f"   Body (raw): {response.text}")
        
        if response.status_code == 404:
            print("\n✅ EXPECTED - Trade not found (404 Not Found)")
        else:
            print(f"\n⚠️  UNEXPECTED - Expected 404, got {response.status_code}")
            
    except requests.exceptions.RequestException as e:
        print(f"\n❌ ERROR: {str(e)}")

def test_close_unauthorized_trade(trade_id, wrong_auth_token):
    """
    Prueba cerrar un trade de otro trader (debe devolver 403 Forbidden).
    """
    print("\n" + "="*70)
    print(f"🧪 Test: Intentar Cerrar Trade de Otro Trader (Security)")
    print("="*70)
    print(f"Trade ID: {trade_id}")
    print("⚠️  Usando token de un usuario diferente al dueño")
    
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {wrong_auth_token}"
    }
    
    url = CLOSE_TRADE_ENDPOINT.format(trade_id=trade_id)
    
    try:
        response = requests.patch(url, json={}, headers=headers, timeout=10)
        
        print(f"\n📥 Response:")
        print(f"   Status Code: {response.status_code}")
        
        if response.text:
            try:
                response_json = response.json()
                print(f"   Body: {json.dumps(response_json, indent=2)}")
            except:
                print(f"   Body (raw): {response.text}")
        
        if response.status_code == 403:
            print("\n✅ EXPECTED - Forbidden: User doesn't own this trade (403)")
            print("   🔒 Security validation working correctly!")
        else:
            print(f"\n⚠️  SECURITY ISSUE - Expected 403, got {response.status_code}")
            print("   🚨 This could be a security vulnerability!")
            
    except requests.exceptions.RequestException as e:
        print(f"\n❌ ERROR: {str(e)}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description='Test PATCH /trade/{id}/close endpoint')
    parser.add_argument('--trade-id', type=int, help='ID del trade a cerrar')
    parser.add_argument('--price', type=float, help='Precio de cierre')
    parser.add_argument('--notes', type=str, help='Notas sobre el cierre')
    parser.add_argument('--token', type=str, help='Token de autenticación (opcional, usa guardado si no se especifica)')
    
    args = parser.parse_args()
    
    print("="*70)
    print("🎮 Close Trade Endpoint - Test Suite")
    print("="*70)
    print(f"🌐 Endpoint: PATCH /trade/{{id}}/close")
    print(f"📍 Base URL: {API_BASE_URL}")
    print("="*70 + "\n")
    
    # Cargar token
    auth_token = args.token or load_token()
    if not auth_token:
        print("❌ No se pudo obtener token de autenticación")
        print("\n💡 Soluciones:")
        print("   1. Ejecuta: python get_cognito_token.py -u USER -p PASS --save")
        print("   2. O usa: --token YOUR_TOKEN")
        sys.exit(1)
    
    if args.trade_id:
        # Test con trade_id específico
        print(f"🎯 Testing con trade_id: {args.trade_id}\n")
        
        result = test_close_trade(
            trade_id=args.trade_id,
            close_price=args.price,
            notes=args.notes,
            auth_token=auth_token
        )
        
        if result:
            # Test: Intentar cerrar el mismo trade nuevamente
            print("\n" + "="*70)
            print("🧪 Test 2: Intentar cerrar trade ya cerrado")
            print("="*70)
            test_close_already_closed(args.trade_id, auth_token)
    else:
        print("⚠️  No se especificó trade_id")
        print("\n💡 Uso:")
        print("   python test_close_trade.py --trade-id 140")
        print("   python test_close_trade.py --trade-id 140 --price 1.2345 --notes 'Razón del cierre'")
    
    # Test 3: Trade inexistente
    print("\n" + "="*70)
    print("🧪 Test 3: Trade Inexistente")
    print("="*70)
    test_close_nonexistent_trade(auth_token)
    
    print("\n" + "="*70)
    print("✅ Tests completados")
    print("="*70)
