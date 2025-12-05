"""
Script para probar POST /messages con imagen adjunta.
Requiere un JWT token válido y channel_id existente.
"""
import requests
import base64
import json

# Configuración
API_URL = "https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com"
JWT_TOKEN = "YOUR_JWT_TOKEN_HERE"  # Reemplazar con token válido
CHANNEL_ID = 6

# Crear una imagen PNG simple (1x1 pixel rojo)
def create_test_image_base64():
    """Genera una imagen PNG pequeña en base64."""
    # PNG de 1x1 pixel rojo
    tiny_png_hex = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf"
        b"\xc0\x00\x00\x00\x00\xff\xff\x03\x00\x00\x05\x00\x01'\x0e\xfc\x00"
        b"\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    return base64.b64encode(tiny_png_hex).decode('utf-8')

def test_post_message_with_image():
    """Envía un mensaje con imagen al API."""
    
    # Preparar imagen
    image_base64 = create_test_image_base64()
    image_data = f"data:image/png;base64,{image_base64}"
    
    # Payload
    payload = {
        "channel_id": CHANNEL_ID,
        "content": "Test message with attached image",
        "image": image_data
    }
    
    # Headers
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {JWT_TOKEN}"
    }
    
    print("="*70)
    print("Testing POST /messages with image upload")
    print("="*70)
    print(f"\nEndpoint: {API_URL}/messages")
    print(f"Channel ID: {CHANNEL_ID}")
    print(f"Image size (base64): {len(image_data)} characters")
    print(f"Image size (bytes): {len(base64.b64decode(image_base64))} bytes")
    
    # Enviar request
    print("\nSending request...")
    response = requests.post(
        f"{API_URL}/messages",
        headers=headers,
        json=payload
    )
    
    print(f"\nStatus Code: {response.status_code}")
    print("="*70)
    
    if response.status_code == 201:
        data = response.json()
        print("✅ SUCCESS - Message created!")
        print(json.dumps(data, indent=2))
        
        if 'image_url' in data:
            print("\n" + "="*70)
            print(f"Image URL: {data['image_url']}")
            print("Testing image accessibility...")
            
            # Verificar que la imagen sea accesible
            img_response = requests.get(data['image_url'])
            if img_response.status_code == 200:
                print(f"✅ Image is publicly accessible ({len(img_response.content)} bytes)")
            else:
                print(f"❌ Image not accessible: {img_response.status_code}")
    else:
        print("❌ ERROR")
        print(response.text)

def test_post_message_text_only():
    """Envía un mensaje solo con texto (sin imagen)."""
    payload = {
        "channel_id": CHANNEL_ID,
        "content": "Test message without image"
    }
    
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {JWT_TOKEN}"
    }
    
    print("\n" + "="*70)
    print("Testing POST /messages (text only)")
    print("="*70)
    
    response = requests.post(
        f"{API_URL}/messages",
        headers=headers,
        json=payload
    )
    
    print(f"Status Code: {response.status_code}")
    if response.status_code == 201:
        print("✅ SUCCESS - Text-only message created!")
        print(json.dumps(response.json(), indent=2))
    else:
        print("❌ ERROR")
        print(response.text)

def test_validation_errors():
    """Prueba validaciones del schema."""
    
    print("\n" + "="*70)
    print("Testing Schema Validations")
    print("="*70)
    
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {JWT_TOKEN}"
    }
    
    # Test 1: Sin content ni image (debe fallar)
    print("\n1. Testing: No content and no image (should fail)")
    response = requests.post(
        f"{API_URL}/messages",
        headers=headers,
        json={"channel_id": CHANNEL_ID}
    )
    print(f"   Status: {response.status_code}")
    print(f"   Response: {response.text[:100]}")
    
    # Test 2: Solo imagen (debe pasar)
    print("\n2. Testing: Image only (should pass)")
    image_base64 = create_test_image_base64()
    response = requests.post(
        f"{API_URL}/messages",
        headers=headers,
        json={
            "channel_id": CHANNEL_ID,
            "image": f"data:image/png;base64,{image_base64}"
        }
    )
    print(f"   Status: {response.status_code}")
    if response.status_code == 201:
        print(f"   ✅ Image-only message created!")
    else:
        print(f"   Response: {response.text[:100]}")

if __name__ == "__main__":
    if JWT_TOKEN == "YOUR_JWT_TOKEN_HERE":
        print("⚠️  ERROR: Debes configurar JWT_TOKEN en el script")
        print("\nPara obtener un token:")
        print("1. Inicia sesión en la app")
        print("2. Copia el JWT token del header Authorization")
        print("3. Reemplaza JWT_TOKEN en este script")
        print("\nAlternativamente, usa Postman con:")
        print(f"  POST {API_URL}/messages")
        print("  Headers: Authorization: Bearer <token>")
        print("  Body: {{")
        print("    \"channel_id\": 6,")
        print("    \"content\": \"Test\",")
        print(f"    \"image\": \"data:image/png;base64,{create_test_image_base64()}\"")
        print("  }}")
    else:
        test_post_message_with_image()
        test_post_message_text_only()
        test_validation_errors()
