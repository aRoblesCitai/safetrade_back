# Configuración de Webhooks para IAP (Apple + Google)

**Problema:** Los webhooks de Apple StoreKit y Google Pub/Sub necesitan llamar a los endpoints `/dev/apple/notifications` y `/dev/google/notifications`, pero estos endpoints requieren autenticación de Cognito.

**Solución:** Configurar rutas sin autenticación específicamente para webhooks externos.

---

## Opción 1: Crear Rutas Públicas Específicas (Recomendado)

### En template.yaml

Agregar rutas públicas dedicadas para webhooks:

```yaml
# Webhook público para Apple (sin autenticación)
AppleWebhook:
  Type: HttpApi
  Properties:
    ApiId: !Ref Api
    Path: /webhook/apple
    Method: POST
    # Sin Auth - permite llamadas desde App Store Server

# Webhook público para Google (sin autenticación)  
GoogleWebhook:
  Type: HttpApi
  Properties:
    ApiId: !Ref Api
    Path: /webhook/google
    Method: POST
    # Sin Auth - permite llamadas desde Google Pub/Sub
```

### Actualizar app.py

```python
# Rutas duplicadas sin autenticación
@route("POST", r"/webhook/apple")
def handle_apple_webhook(event, qs, params):
    """Webhook público para Apple StoreKit (sin auth)."""
    return handle_apple_notification(event, qs, params)

@route("POST", r"/webhook/google")
def handle_google_webhook(event, qs, params):
    """Webhook público para Google Pub/Sub (sin auth)."""
    return handle_google_notification(event, qs, params)
```

### URLs Finales

- **Apple Store Connect:** `https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/dev/webhook/apple`
- **Google Pub/Sub:** `https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/dev/webhook/google`

---

## Opción 2: Excluir Rutas de Autenticación (Más Simple)

### En template.yaml

Modificar el authorizer para excluir rutas específicas:

```yaml
Api:
  Type: AWS::Serverless::HttpApi
  Properties:
    Auth:
      Authorizers:
        CognitoAuthorizer:
          IdentitySource: $request.header.Authorization
          JwtConfiguration:
            issuer: !Sub https://cognito-idp.${AWS::Region}.amazonaws.com/${CognitoUserPoolId}
            audience:
              - !Ref CognitoAppClientId
      # Rutas que NO requieren autenticación
      DefaultAuthorizer: CognitoAuthorizer
    RouteSettings:
      "POST /dev/apple/notifications":
        AuthorizationType: NONE  # Sin auth para webhook Apple
      "POST /dev/google/notifications":
        AuthorizationType: NONE  # Sin auth para webhook Google
      "POST /dev/purchase-tokens":
        AuthorizationType: NONE  # Sin auth para mapeo de tokens
```

---

## Opción 3: Verificación Manual en Lambda (Más Seguro)

### Verificar firma de Apple

```python
import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.backends import default_backend

def verify_apple_jws(signed_payload):
    """
    Verifica la firma JWS de Apple.
    Las claves públicas están en: https://appleid.apple.com/auth/keys
    """
    try:
        # Decodificar header para obtener kid
        header = jwt.get_unverified_header(signed_payload)
        kid = header['kid']
        
        # Obtener clave pública de Apple (cachear en producción)
        apple_keys = requests.get('https://appleid.apple.com/auth/keys').json()
        
        # Encontrar clave correcta
        key_data = next((k for k in apple_keys['keys'] if k['kid'] == kid), None)
        
        if not key_data:
            raise ValueError(f"Key {kid} not found")
        
        # Convertir JWK a PEM
        public_key = jwt.algorithms.RSAAlgorithm.from_jwk(json.dumps(key_data))
        
        # Verificar firma
        payload = jwt.decode(
            signed_payload,
            public_key,
            algorithms=['ES256'],
            options={"verify_exp": False}  # Apple tokens no expiran
        )
        
        return payload
    except Exception as e:
        print(f"❌ Apple JWS verification failed: {e}")
        return None
```

### Verificar token de Google Pub/Sub

```python
import base64
from google.oauth2 import service_account
from google.auth.transport import requests as google_requests

def verify_pubsub_token(request_headers):
    """
    Verifica que la petición viene de Google Pub/Sub.
    Google envía un token JWT en el header Authorization.
    """
    try:
        auth_header = request_headers.get('Authorization', '')
        
        if not auth_header.startswith('Bearer '):
            return False
        
        token = auth_header.replace('Bearer ', '')
        
        # Verificar token con Google
        # Ref: https://cloud.google.com/pubsub/docs/push#verify_push_requests
        
        request = google_requests.Request()
        id_info = google.oauth2.id_token.verify_oauth2_token(
            token, 
            request,
            audience='https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com'
        )
        
        # Verificar que viene de Pub/Sub
        if id_info.get('email_verified') and 'gserviceaccount.com' in id_info.get('email', ''):
            return True
        
        return False
    except Exception as e:
        print(f"❌ Pub/Sub token verification failed: {e}")
        return False
```

---

## Recomendación

**Para desarrollo:** Usar **Opción 2** (excluir de auth en API Gateway)

**Para producción:** Usar **Opción 1** (rutas públicas dedicadas) + **Opción 3** (verificación manual en Lambda)

---

## Configuración Actual

El sistema actualmente requiere autenticación en todas las rutas. Para habilitar webhooks:

### 1. Elegir Opción 2 (más rápido)

Modificar `template.yaml`:

```yaml
Api:
  Type: AWS::Serverless::HttpApi
  Properties:
    # ... configuración existente ...
    RouteSettings:
      "POST /apple/notifications":
        AuthorizationType: NONE
      "POST /google/notifications":
        AuthorizationType: NONE
      "POST /purchase-tokens":
        AuthorizationType: NONE
```

### 2. Re-deploy

```bash
sam build --parallel
sam deploy --config-file samconfig.toml --config-env default --profile safetrade --no-confirm-changeset
```

### 3. Actualizar URLs en Consolas

- **App Store Connect:** `https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/dev/apple/notifications`
- **Google Cloud Pub/Sub:** `https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/dev/google/notifications`

---

## Testing sin Autenticación

Una vez aplicada la configuración:

```bash
# Test Apple
python test_apple_notifications.py

# Test Google
python test_google_notifications.py
```

Ambos scripts funcionarán sin necesidad de tokens de Cognito.

---

**Última Actualización:** Diciembre 10, 2025  
**Estado:** Documentación - Pendiente Implementación
