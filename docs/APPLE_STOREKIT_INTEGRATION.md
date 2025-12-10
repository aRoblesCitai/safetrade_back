# Integración de Apple StoreKit 2 - Notificaciones de Servidor

## Descripción General

Este documento describe la implementación del endpoint de notificaciones de Apple App Store Server Notifications V2 para manejar eventos de suscripciones y compras in-app.

**Endpoint:** `POST /apple/notifications`

## Arquitectura de Integración

```
Apple App Store Server
        ↓ (Webhook HTTP POST)
POST /apple/notifications
        ↓
1. Validación Pydantic (AppleNotificationPayload)
        ↓
2. Decodificación JWS (signedTransactionInfo, signedRenewalInfo)
        ↓
3. Mapeo de Producto (apple_product_id → product_id + trader_id)
        ↓
4. Switch por notificationType:
   - SUBSCRIBED → Crear access + payment_transaction
   - DID_RENEW → Actualizar expiring_timestamp + payment_transaction
   - EXPIRED → Marcar status_id=2 (Inactive)
   - REFUND → Marcar status_id=3 (Refunded) + payment_transaction negativa
        ↓
5. Respuesta 200 OK
```

## Tablas de Base de Datos Involucradas

### 1. `access` (Tabla Principal)
```sql
CREATE TABLE access (
    access_id SERIAL PRIMARY KEY,
    user_id INT NOT NULL REFERENCES "user"(user_id),
    expiring_timestamp TIMESTAMP NOT NULL,
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW(),
    original_transaction_id VARCHAR(255),  -- Apple originalTransactionId (único)
    platform VARCHAR(50),                  -- "apple", "google", "web"
    auto_renew_status BOOLEAN,             -- true/false según autoRenewStatus de Apple
    status_id INT REFERENCES status(status_id),  -- 1=Active, 2=Expired, 3=Refunded
    product_id INT REFERENCES product(product_id),
    trader_id INT REFERENCES trader(trader_id),
    trade_id INT REFERENCES trade(trade_id)  -- Para compras de single trade
);

CREATE INDEX idx_access_original_trans_id ON access(original_transaction_id);
```

### 2. `product` (Mapeo de Productos)
```sql
CREATE TABLE product (
    product_id SERIAL PRIMARY KEY,
    product_name VARCHAR,
    product_type VARCHAR,  -- "subscription", "consumable", "non_consumable"
    price NUMERIC(10, 2),
    apple_product_id VARCHAR(255),  -- "com.safetrade.trader123.monthly"
    google_product_id VARCHAR(255),
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

-- Ejemplo de registros:
-- product_id=1, apple_product_id="com.safetrade.trader5.monthly", price=9.99
-- product_id=2, apple_product_id="com.safetrade.trader5.yearly", price=99.99
```

### 3. `payment_transaction` (Historial de Transacciones)
```sql
CREATE TABLE payment_transaction (
    transaction_id SERIAL PRIMARY KEY,
    user_id INT NOT NULL REFERENCES "user"(user_id),
    product_id INT NOT NULL REFERENCES product(product_id),
    access_id INT REFERENCES access(access_id),
    status_id INT NOT NULL REFERENCES status(status_id),
    amount NUMERIC(10, 2) NOT NULL,  -- Monto de la transacción (negativo para reembolsos)
    payment_gateway_id VARCHAR,      -- Apple transactionId (único para cada evento)
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_payment_gateway_id ON payment_transaction(payment_gateway_id);
```

### 4. `status` (Estados)
```sql
-- Valores esperados:
-- status_id=1: Active/Completed
-- status_id=2: Expired/Inactive
-- status_id=3: Refunded
-- status_id=4: Pending (opcional)
```

## Schemas Pydantic

### AppleNotificationPayload
```python
class AppleNotificationPayload(BaseModel):
    notificationType: str  # "SUBSCRIBED", "DID_RENEW", "EXPIRED", "REFUND", etc.
    subtype: Optional[str]
    notificationUUID: str  # Identificador único de la notificación
    data: AppleNotificationData
    version: Optional[str]
    signedDate: Optional[int]
```

### AppleNotificationData
```python
class AppleNotificationData(BaseModel):
    signedTransactionInfo: str  # JWS firmado con info de transacción
    signedRenewalInfo: Optional[str]  # JWS firmado con info de renovación
    status: Optional[int]
    environment: Optional[str]  # "Sandbox" o "Production"
```

### AppleTransactionInfo (decodificado del JWS)
```python
class AppleTransactionInfo(BaseModel):
    originalTransactionId: str  # ID único de la suscripción original
    transactionId: str          # ID único de esta transacción específica
    productId: str              # "com.safetrade.trader5.monthly"
    purchaseDate: Optional[int] # Timestamp en milisegundos
    expiresDate: Optional[int]  # Timestamp en milisegundos
    transactionReason: Optional[str]
    type: Optional[str]
```

## Eventos Soportados

### 1. SUBSCRIBED (Compra Inicial)
**Descripción:** Usuario compra una suscripción por primera vez.

**Lógica:**
1. Decodificar `signedTransactionInfo` y `signedRenewalInfo`
2. Mapear `productId` de Apple → `product_id` interno
3. Convertir `expiresDate` (milisegundos) → `expiring_timestamp`
4. Crear registro en `access`:
   ```sql
   INSERT INTO access (
       user_id, expiring_timestamp, original_transaction_id, 
       platform, auto_renew_status, status_id, product_id, trader_id
   ) VALUES (...);
   ```
5. Crear registro en `payment_transaction` con el monto del producto

**Nota Importante:** 
- Para SUBSCRIBED necesitas el `user_id`. Apple puede enviar `appAccountToken` en el payload de la compra, que debes configurar desde tu app iOS.
- Recomendación: Usa `cognito_sub` como `appAccountToken` al hacer la compra en iOS.

### 2. DID_RENEW (Renovación Automática)
**Descripción:** Suscripción se renueva automáticamente.

**Lógica:**
1. Buscar registro en `access` por `original_transaction_id`
2. Actualizar `expiring_timestamp` con nueva fecha de expiración
3. Actualizar `auto_renew_status` según `autoRenewStatus` del `signedRenewalInfo`
4. Crear registro en `payment_transaction` para la renovación

```sql
UPDATE access
SET expiring_timestamp = %s,
    auto_renew_status = %s,
    updated_at = NOW()
WHERE original_transaction_id = %s;
```

### 3. EXPIRED (Suscripción Expirada)
**Descripción:** Suscripción expiró sin renovarse (usuario canceló o pago falló).

**Lógica:**
1. Buscar registro en `access` por `original_transaction_id`
2. Actualizar `status_id` a 2 (Inactive/Expired)

```sql
UPDATE access
SET status_id = 2,
    updated_at = NOW()
WHERE original_transaction_id = %s;
```

### 4. REFUND (Reembolso)
**Descripción:** Apple procesó un reembolso para la compra.

**Lógica:**
1. Buscar registro en `access` por `original_transaction_id`
2. Actualizar `status_id` a 3 (Refunded)
3. Crear registro en `payment_transaction` con monto negativo

```sql
UPDATE access
SET status_id = 3,
    updated_at = NOW()
WHERE original_transaction_id = %s;

INSERT INTO payment_transaction (...)
VALUES (user_id, product_id, access_id, 3, -9.99, transaction_id, NOW(), NOW());
```

## Funciones Helper

### `_decode_jws_payload(jws_token: str) -> dict`
**Propósito:** Decodificar el payload JWS de Apple sin verificar la firma (desarrollo).

**Implementación:**
```python
def _decode_jws_payload(jws_token):
    # JWS formato: header.payload.signature
    parts = jws_token.split('.')
    payload_b64 = parts[1]
    
    # Añadir padding si necesario
    padding = len(payload_b64) % 4
    if padding:
        payload_b64 += '=' * (4 - padding)
    
    # Decodificar base64
    payload_bytes = base64.urlsafe_b64decode(payload_b64)
    return json.loads(payload_bytes.decode('utf-8'))
```

**⚠️ PRODUCCIÓN:** Debes verificar la firma usando las claves públicas de Apple. Ver: [Apple Documentation - Verify JWS](https://developer.apple.com/documentation/appstoreservernotifications/jwsdecodedheader)

### `_get_product_by_apple_id(apple_product_id: str) -> dict`
**Propósito:** Mapear `apple_product_id` → `product_id` + `trader_id`

**Query:**
```sql
SELECT 
    p.product_id,
    p.product_name,
    p.price,
    p.product_type,
    p.apple_product_id,
    c.trader_id
FROM product p
LEFT JOIN channel c ON c.channel_id::text = 
    REGEXP_REPLACE(p.apple_product_id, '^.*\.trader(\d+).*$', '\1')
WHERE p.apple_product_id = %s
LIMIT 1;
```

**Convención de Nombres:**
- `com.safetrade.trader123.monthly` → extrae `123` como `channel_id`
- JOIN con `channel` para obtener `trader_id`

### `_create_payment_transaction(...)`
**Propósito:** Registrar cada evento de pago/renovación/reembolso.

**Parámetros:**
- `user_id`: ID del usuario
- `product_id`: ID del producto interno
- `access_id`: ID del access relacionado
- `transaction_id_gateway`: `transactionId` de Apple (único)
- `amount`: Monto (negativo para reembolsos)
- `status_id`: 1=Completed, 3=Refunded

## Configuración en Apple

### 1. App Store Connect
1. Ir a **App Store Connect** → Tu App → **App Information**
2. En **App Store Server Notifications**, configurar:
   - **Production Server URL:** `https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/apple/notifications`
   - **Sandbox Server URL:** `https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/apple/notifications`
   - **Version:** V2

### 2. En tu App iOS (Swift)
```swift
import StoreKit

// Al iniciar compra, configurar appAccountToken con cognito_sub
let product: Product = ...  // Producto de StoreKit 2

do {
    let result = try await product.purchase(
        options: [
            .appAccountToken(UUID(uuidString: cognitoSub)!)
        ]
    )
    
    switch result {
    case .success(let verification):
        // Compra exitosa
        print("Purchase successful")
    case .userCancelled:
        print("User cancelled")
    case .pending:
        print("Purchase pending")
    @unknown default:
        break
    }
} catch {
    print("Purchase failed: \(error)")
}
```

**Importante:** 
- `appAccountToken` debe ser el `cognito_sub` del usuario
- Esto permite identificar al usuario en SUBSCRIBED sin depender de otros métodos

### 3. Productos en App Store Connect
Crear productos con IDs que sigan la convención:
- `com.safetrade.trader5.monthly` (Suscripción mensual)
- `com.safetrade.trader5.yearly` (Suscripción anual)
- `com.safetrade.trader5.single_trade_123` (Compra única de un trade)

Luego, insertar en tu DB:
```sql
INSERT INTO product (product_name, product_type, price, apple_product_id)
VALUES 
('Trader 5 - Monthly', 'subscription', 9.99, 'com.safetrade.trader5.monthly'),
('Trader 5 - Yearly', 'subscription', 99.99, 'com.safetrade.trader5.yearly');
```

## Testing

### 1. Sandbox Testing (Recomendado)
1. Crear usuario de prueba en **App Store Connect** → **Users and Access** → **Sandbox Testers**
2. En tu app iOS, iniciar sesión con el usuario sandbox
3. Hacer una compra de prueba
4. Apple enviará notificaciones SUBSCRIBED al endpoint
5. Verificar logs en CloudWatch:
   ```bash
   aws logs tail /aws/lambda/safetrade-CrudFunction-... --since 10m --profile safetrade --follow
   ```

### 2. Payload de Ejemplo (Para Testing Manual)
```json
{
  "notificationType": "SUBSCRIBED",
  "subtype": "INITIAL_BUY",
  "notificationUUID": "12345678-1234-1234-1234-123456789012",
  "data": {
    "signedTransactionInfo": "eyJhbGc...",  // JWS firmado
    "signedRenewalInfo": "eyJhbGc...",      // JWS firmado
    "environment": "Sandbox",
    "status": 1
  },
  "version": "2.0",
  "signedDate": 1702300000000
}
```

**Decodificación del JWS (signedTransactionInfo):**
```json
{
  "originalTransactionId": "1000000123456789",
  "transactionId": "2000000123456789",
  "productId": "com.safetrade.trader5.monthly",
  "purchaseDate": 1702300000000,
  "expiresDate": 1704892000000,
  "appAccountToken": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
  "type": "Auto-Renewable Subscription"
}
```

### 3. Postman Collection
Crear request en Postman:
- **Method:** POST
- **URL:** `https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/apple/notifications`
- **Headers:** `Content-Type: application/json`
- **Body (raw JSON):** Ver payload de ejemplo arriba

### 4. Script de Testing Python
```python
import requests
import json

# Payload simplificado (en producción, Apple enviará JWS reales)
payload = {
    "notificationType": "SUBSCRIBED",
    "notificationUUID": "test-uuid-12345",
    "data": {
        "signedTransactionInfo": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
        "environment": "Sandbox"
    },
    "version": "2.0"
}

response = requests.post(
    "https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/apple/notifications",
    json=payload,
    headers={"Content-Type": "application/json"}
)

print(f"Status: {response.status_code}")
print(f"Response: {response.json()}")
```

## Monitoreo y Logs

### CloudWatch Logs
```bash
# Ver logs recientes
aws logs tail /aws/lambda/safetrade-CrudFunction-6Wn0KFhJMPzV \
  --since 10m \
  --profile safetrade \
  --follow

# Buscar errores específicos
aws logs filter-pattern /aws/lambda/safetrade-CrudFunction-6Wn0KFhJMPzV \
  --filter-pattern "ERROR" \
  --start-time $(date -u -d '1 hour ago' +%s)000 \
  --profile safetrade
```

### Logs Esperados
```
✅ Exitosos:
📬 Apple Notification received: type=SUBSCRIBED, uuid=12345...
✅ SUBSCRIBED: Created access_id=123 for user_id=456
✅ DID_RENEW: Updated access for original_tx=1000000..., new expiry=2024-01-10

⚠️ Advertencias:
⚠️ Product not found for apple_product_id: com.safetrade.trader999.monthly
⚠️ DID_RENEW: Access not found for original_tx=1000000...

❌ Errores:
❌ Error handling SUBSCRIBED event: duplicate key value violates unique constraint
```

## Mejoras Futuras

### 1. Verificación de Firma JWS ✅
Implementar verificación criptográfica usando las claves públicas de Apple:
```python
from cryptography.x509 import load_pem_x509_certificate
from cryptography.hazmat.backends import default_backend
import jwt

def verify_jws_signature(jws_token):
    # Obtener certificado de Apple
    apple_root_cert = get_apple_root_certificate()
    
    # Verificar firma
    decoded = jwt.decode(
        jws_token,
        apple_root_cert.public_key(),
        algorithms=["ES256"]
    )
    return decoded
```

### 2. Manejo de Más Eventos
- `DID_CHANGE_RENEWAL_STATUS`: Usuario cambió auto-renovación
- `GRACE_PERIOD_EXPIRED`: Periodo de gracia expiró
- `PRICE_INCREASE`: Cambio de precio pendiente de aceptación
- `OFFER_REDEEMED`: Usuario canjeó código promocional

### 3. Validación de Duplicados
Evitar procesar la misma notificación dos veces:
```python
# Registrar notification_uuid en tabla de control
def is_notification_processed(notification_uuid):
    result = fetch_one(
        "SELECT 1 FROM apple_notifications_log WHERE notification_uuid = %s",
        (notification_uuid,)
    )
    return result is not None

def mark_notification_processed(notification_uuid, notification_type):
    execute(
        "INSERT INTO apple_notifications_log (notification_uuid, notification_type, processed_at) VALUES (%s, %s, NOW())",
        (notification_uuid, notification_type)
    )
```

### 4. Notificaciones al Usuario
Enviar notificaciones push cuando:
- Suscripción se renueva exitosamente
- Suscripción expira (recordatorio para renovar)
- Reembolso procesado

### 5. Webhook de Respaldo
Apple recomienda responder en <20 segundos. Si tu lógica es compleja:
1. Endpoint recibe notificación → Guarda en SQS → Responde 200 OK
2. Lambda separado procesa desde SQS de forma asíncrona

## Troubleshooting

### Problema: "Product not found for apple_product_id"
**Causa:** El `apple_product_id` en la notificación no existe en tu tabla `product`.

**Solución:**
```sql
-- Verificar productos configurados
SELECT product_id, product_name, apple_product_id FROM product;

-- Insertar producto faltante
INSERT INTO product (product_name, product_type, price, apple_product_id)
VALUES ('Trader 5 - Monthly', 'subscription', 9.99, 'com.safetrade.trader5.monthly');
```

### Problema: "Cannot determine user_id for SUBSCRIBED event"
**Causa:** Apple no está enviando `appAccountToken` o no coincide con `cognito_sub`.

**Solución:**
1. Verificar que en iOS estás configurando `appAccountToken`:
   ```swift
   .appAccountToken(UUID(uuidString: cognitoSub)!)
   ```
2. Verificar que el `cognito_sub` existe en tu tabla `user`

### Problema: Notificaciones duplicadas
**Causa:** Apple puede reenviar notificaciones si no reciben 200 OK rápido.

**Solución:**
- Implementar tabla `apple_notifications_log` con `notification_uuid` UNIQUE
- Verificar al inicio del handler si ya fue procesada

## Referencias

- [Apple - App Store Server Notifications V2](https://developer.apple.com/documentation/appstoreservernotifications)
- [Apple - JWS Verification](https://developer.apple.com/documentation/appstoreservernotifications/jwsdecodedheader)
- [StoreKit 2 Documentation](https://developer.apple.com/documentation/storekit)
- [Pydantic Documentation](https://docs.pydantic.dev/)

---

**Última Actualización:** Diciembre 10, 2025  
**Estado:** ✅ Implementado - Listo para testing en Sandbox  
**Autor:** Backend Senior - SafeTrade Team
