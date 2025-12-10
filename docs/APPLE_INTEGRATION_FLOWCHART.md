# Diagrama de Flujo - Apple StoreKit 2 Integration

## Flujo Completo de Compra y Notificaciones

```
┌─────────────────────────────────────────────────────────────────────┐
│                        USUARIO EN APP iOS                           │
│                                                                     │
│  1. Usuario inicia compra de suscripción                           │
│     ↓                                                               │
│  2. App llama StoreKit 2:                                          │
│     product.purchase(options: [                                     │
│       .appAccountToken(UUID(uuidString: cognitoSub)!)              │
│     ])                                                              │
│     ↓                                                               │
│  3. Apple procesa pago                                             │
└─────────────────────────────────────────────────────────────────────┘
                              ↓
┌─────────────────────────────────────────────────────────────────────┐
│                     APPLE APP STORE SERVER                          │
│                                                                     │
│  4. Pago exitoso → Genera notificación SUBSCRIBED                  │
│     {                                                               │
│       "notificationType": "SUBSCRIBED",                            │
│       "data": {                                                     │
│         "signedTransactionInfo": "eyJhbGc...",  // JWS firmado     │
│         "signedRenewalInfo": "eyJhbGc..."      // JWS firmado     │
│       }                                                             │
│     }                                                               │
│     ↓                                                               │
│  5. HTTP POST webhook → https://api.safetrade.com/apple/notifications│
└─────────────────────────────────────────────────────────────────────┘
                              ↓
┌─────────────────────────────────────────────────────────────────────┐
│              AWS API GATEWAY + LAMBDA (CrudFunction)                │
│                                                                     │
│  6. Recibe POST /apple/notifications                               │
│     ↓                                                               │
│  7. Validación Pydantic (AppleNotificationPayload)                 │
│     ✓ notificationType presente                                    │
│     ✓ data.signedTransactionInfo presente                          │
│     ↓                                                               │
│  8. Decodificar JWS (_decode_jws_payload)                          │
│     Input:  "eyJhbGc...header.payload.signature"                   │
│     Output: {                                                       │
│       "originalTransactionId": "1000000123456789",                 │
│       "transactionId": "2000000123456789",                         │
│       "productId": "com.safetrade.trader5.monthly",                │
│       "expiresDate": 1704892000000,                                │
│       "appAccountToken": "a1b2c3d4-...-ef1234567890"  // cognito_sub│
│     }                                                               │
│     ↓                                                               │
│  9. Mapear Producto (_get_product_by_apple_id)                     │
│     Query: SELECT * FROM product                                    │
│            WHERE apple_product_id = 'com.safetrade.trader5.monthly'│
│     Result: {product_id: 5, trader_id: 2, price: 29.99}           │
│     ↓                                                               │
│ 10. Obtener user_id (_get_user_id_by_cognito_sub)                  │
│     Query: SELECT user_id FROM "user"                              │
│            WHERE cognito_sub = 'a1b2c3d4-...'                      │
│     Result: user_id = 42                                           │
│     ↓                                                               │
│ 11. Switch por notificationType                                     │
└─────────────────────────────────────────────────────────────────────┘
          ↓                ↓              ↓            ↓
    SUBSCRIBED        DID_RENEW       EXPIRED       REFUND
          ↓                ↓              ↓            ↓
┌──────────────┐  ┌──────────────┐ ┌──────────┐ ┌──────────┐
│ CREATE       │  │ UPDATE       │ │ UPDATE   │ │ UPDATE   │
│ access       │  │ access       │ │ access   │ │ access   │
│              │  │              │ │          │ │          │
│ INSERT INTO  │  │ UPDATE access│ │ UPDATE   │ │ UPDATE   │
│ access (     │  │ SET          │ │ access   │ │ access   │
│   user_id,   │  │   expiring_  │ │ SET      │ │ SET      │
│   original_  │  │   timestamp, │ │   status │ │   status │
│   transaction│  │   auto_renew │ │   = 2    │ │   = 3    │
│   _id,       │  │ WHERE        │ │ (Expired)│ │ (Refund) │
│   expiring_  │  │   original_  │ │          │ │          │
│   timestamp, │  │   transaction│ │          │ │          │
│   platform,  │  │   _id = xxx  │ │          │ │          │
│   status_id, │  │              │ │          │ │          │
│   product_id,│  │ ↓            │ │ ↓        │ │ ↓        │
│   trader_id  │  │ INSERT INTO  │ │ No new   │ │ INSERT   │
│ )            │  │ payment_     │ │ payment_ │ │ payment_ │
│              │  │ transaction  │ │ transact │ │ transact │
│ ↓            │  │ (renewal)    │ │          │ │ (refund, │
│ INSERT INTO  │  │              │ │          │ │ negative)│
│ payment_     │  │              │ │          │ │          │
│ transaction  │  │              │ │          │ │          │
│ (initial)    │  │              │ │          │ │          │
└──────────────┘  └──────────────┘ └──────────┘ └──────────┘
        ↓                ↓              ↓            ↓
┌─────────────────────────────────────────────────────────────────────┐
│                    RESPUESTA A APPLE                                │
│                                                                     │
│  200 OK                                                             │
│  {                                                                  │
│    "message": "Notification SUBSCRIBED processed successfully",    │
│    "notification_uuid": "12345...",                                │
│    "original_transaction_id": "1000000123456789",                  │
│    "product": "Trader 5 - Monthly Subscription"                    │
│  }                                                                  │
│                                                                     │
│  (Apple espera 200 OK en <20 segundos)                             │
└─────────────────────────────────────────────────────────────────────┘
```

## Estados de la Tabla `access`

```
status_id │ status_name │ Descripción
──────────┼─────────────┼──────────────────────────────────────────
    1     │ Active      │ Suscripción activa, usuario tiene acceso
    2     │ Expired     │ Suscripción expirada, sin renovación
    3     │ Refunded    │ Reembolso procesado, acceso revocado
    4     │ Pending     │ Pago pendiente (opcional)
```

## Mapeo de Productos

```
┌──────────────────────────────────────────┐
│       App Store Connect (Apple)          │
│                                          │
│  Product ID: com.safetrade.trader5.monthly
│  Display Name: "Trader 5 Monthly"        │
│  Price: $29.99                           │
└──────────────────────────────────────────┘
                 ↓ (Webhook notificación)
┌──────────────────────────────────────────┐
│         Tabla product (SafeTrade)        │
│                                          │
│  product_id: 5                           │
│  apple_product_id: com.safetrade.trader5.monthly
│  product_name: "Trader 5 - Monthly"      │
│  price: 29.99                            │
│  product_type: "subscription"            │
└──────────────────────────────────────────┘
                 ↓ (JOIN con channel)
┌──────────────────────────────────────────┐
│         Tabla channel (SafeTrade)        │
│                                          │
│  channel_id: 5                           │
│  trader_id: 2                            │
│  channel_name: "Trader 5 Signals"        │
└──────────────────────────────────────────┘
```

## Ciclo de Vida de una Suscripción

```
┌──────────────┐
│ Usuario no   │
│ suscrito     │
└──────────────┘
        ↓ Compra inicial en iOS
┌──────────────┐      Webhook SUBSCRIBED
│ Apple Store  │ ───────────────────────→ INSERT INTO access
│ procesa pago │                          (status_id = 1, Active)
└──────────────┘
        ↓ Auto-renovación mensual
┌──────────────┐      Webhook DID_RENEW
│ Renovación   │ ───────────────────────→ UPDATE access.expiring_timestamp
│ automática   │                          INSERT payment_transaction
└──────────────┘
        ↓ Usuario cancela o pago falla
┌──────────────┐      Webhook EXPIRED
│ Suscripción  │ ───────────────────────→ UPDATE access.status_id = 2
│ expira       │                          (Expired)
└──────────────┘
        ↓ (Opcional) Reembolso
┌──────────────┐      Webhook REFUND
│ Apple hace   │ ───────────────────────→ UPDATE access.status_id = 3
│ reembolso    │                          INSERT payment_transaction (negativo)
└──────────────┘
```

## Estructura de Datos en la DB

```sql
-- Ejemplo de registro en access (SUBSCRIBED)
access_id: 123
user_id: 42
original_transaction_id: "1000000123456789"  ← Único para toda la suscripción
platform: "apple"
expiring_timestamp: 2024-02-10 14:30:00
auto_renew_status: true
status_id: 1 (Active)
product_id: 5
trader_id: 2
created_at: 2024-01-10 14:30:00
updated_at: 2024-01-10 14:30:00

-- payment_transaction para compra inicial
transaction_id: 1
user_id: 42
product_id: 5
access_id: 123
status_id: 1
amount: 29.99
payment_gateway_id: "2000000123456789"  ← transactionId único de Apple
created_at: 2024-01-10 14:30:00

-- payment_transaction para renovación (DID_RENEW)
transaction_id: 2
user_id: 42
product_id: 5
access_id: 123
status_id: 1
amount: 29.99
payment_gateway_id: "3000000123456789"  ← Nuevo transactionId
created_at: 2024-02-10 14:30:00

-- payment_transaction para reembolso (REFUND)
transaction_id: 3
user_id: 42
product_id: 5
access_id: 123
status_id: 3
amount: -29.99  ← Negativo para reembolso
payment_gateway_id: "5000000123456789"
created_at: 2024-02-15 10:00:00
```

## Decodificación JWS (Simplificada)

```
Input JWS de Apple:
"eyJhbGciOiJFUzI1NiIsIng1YyI6WyJNSUlD..."  ← header (base64)
    .
"eyJvcmlnaW5hbFRyYW5zYWN0aW9uSWQiOiIx..."  ← payload (base64)
    .
"MEUCIQDxyz..."                            ← signature

Decodificación del payload (paso 2):
1. Split por '.' → parts = [header, payload, signature]
2. Extraer parts[1] (payload)
3. Añadir padding si necesario
4. base64.urlsafe_b64decode(payload)
5. json.loads() → Diccionario Python

Output (payload decodificado):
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

## Timeline de Eventos (Ejemplo Real)

```
Día 1 - 10:00 AM
  ├─ Usuario compra suscripción en iOS
  ├─ Apple procesa pago: $29.99
  ├─ Apple envía SUBSCRIBED webhook (dentro de 30 mins)
  └─ Backend: INSERT access, INSERT payment_transaction

Día 30 - 10:00 AM (Auto-renovación)
  ├─ Apple intenta cobrar $29.99
  ├─ Pago exitoso
  ├─ Apple envía DID_RENEW webhook
  └─ Backend: UPDATE expiring_timestamp = Día 60, INSERT payment_transaction

Día 60 - 10:00 AM (Usuario canceló)
  ├─ No hay pago (usuario canceló antes)
  ├─ Apple envía EXPIRED webhook
  └─ Backend: UPDATE status_id = 2 (Expired)

Día 65 - 2:00 PM (Reembolso por soporte)
  ├─ Apple procesa reembolso de $29.99
  ├─ Apple envía REFUND webhook
  └─ Backend: UPDATE status_id = 3, INSERT payment_transaction (-29.99)
```

---

**Notas Importantes:**

1. **originalTransactionId** se mantiene constante durante toda la vida de la suscripción
2. **transactionId** es único para cada evento (compra inicial, cada renovación, reembolso)
3. **appAccountToken** debe configurarse en iOS para identificar al usuario en SUBSCRIBED
4. Apple puede tardar hasta 30 minutos en enviar notificaciones de Sandbox
5. En producción, DEBES verificar la firma JWS usando certificados de Apple

---

**Referencias:**
- 📖 Documentación completa: `docs/APPLE_STOREKIT_INTEGRATION.md`
- 🧪 Script de testing: `test_apple_notifications.py`
- 🗄️ Setup de DB: `sql/setup_apple_products.sql`
