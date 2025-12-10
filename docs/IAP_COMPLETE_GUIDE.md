# In-App Purchases - Guía de Implementación Completa
## Apple StoreKit 2 + Google Play Billing

**Última Actualización:** Diciembre 10, 2025  
**Estado:** ✅ Código Completo - Requiere Configuración Externa

---

## 📋 Tabla de Contenidos

1. [Descripción General](#descripción-general)
2. [Arquitectura Unificada](#arquitectura-unificada)
3. [Base de Datos](#base-de-datos)
4. [Endpoints API](#endpoints-api)
5. [Implementación iOS](#implementación-ios)
6. [Implementación Android](#implementación-android)
7. [Testing](#testing)
8. [Deployment](#deployment)
9. [Troubleshooting](#troubleshooting)

---

## Descripción General

Sistema completo de in-app purchases (IAP) para SafeTrade que soporta:

- ✅ **Suscripciones** (Apple + Google)
- ✅ **Compras únicas** (consumables/non-consumables)
- ✅ **Renovaciones automáticas**
- ✅ **Reembolsos y revocaciones**
- ✅ **Notificaciones en tiempo real**
- ✅ **Webhook handlers**

### Productos Disponibles

| Producto | Precio | Apple Product ID | Google Product ID |
|----------|--------|------------------|-------------------|
| Trader 1 - Monthly | $9.99 | com.safetrade.trader1.monthly | trader1_monthly |
| Trader 1 - Yearly | $99.99 | com.safetrade.trader1.yearly | trader1_yearly |
| Trader 2 - Monthly | $19.99 | com.safetrade.trader2.monthly | trader2_monthly |
| Trader 2 - Yearly | $199.99 | com.safetrade.trader2.yearly | trader2_yearly |
| Trader 3 - Monthly | $29.99 | com.safetrade.trader3.monthly | trader3_monthly |
| Trader 3 - Yearly | $299.99 | com.safetrade.trader3.yearly | trader3_yearly |
| Trader 4 - Monthly | $39.99 | com.safetrade.trader4.monthly | trader4_monthly |
| Trader 4 - Yearly | $399.99 | com.safetrade.trader4.yearly | trader4_yearly |
| Trader 5 - Monthly | $49.99 | com.safetrade.trader5.monthly | trader5_monthly |
| Trader 5 - Yearly | $499.99 | com.safetrade.trader5.yearly | trader5_yearly |
| Single Trade | $0.99 | com.safetrade.single_trade | single_trade |

---

## Arquitectura Unificada

```
┌─────────────────────────────────────────────────────────────────┐
│                       Mobile Clients                            │
│  ┌──────────────────────┐      ┌──────────────────────┐        │
│  │   iOS (StoreKit 2)   │      │  Android (Billing)   │        │
│  │                      │      │                      │        │
│  │  1. Purchase         │      │  1. Purchase         │        │
│  │  2. Set appAccount   │      │  2. Set obfuscated   │        │
│  │     Token (cognito)  │      │     AccountId        │        │
│  │  3. Get transaction  │      │  3. Get purchaseToken│        │
│  │  4. Acknowledge      │      │  4. Acknowledge      │        │
│  └──────────────────────┘      └──────────────────────┘        │
│           │                              │                      │
│           │                              │                      │
│           │                              └─────────────┐        │
│           │                                            │        │
└───────────┼────────────────────────────────────────────┼────────┘
            │                                            │
            │                                            │
            │                                            ▼
            │                              POST /purchase-tokens
            │                              (Register token → user)
            │                                            │
            ▼                                            ▼
┌───────────────────────────────────────────────────────────────────┐
│                      Store Servers                                │
│  ┌──────────────────────┐      ┌──────────────────────┐          │
│  │   App Store Server   │      │  Google Play Server  │          │
│  │                      │      │                      │          │
│  │  Send notification   │      │  Publish to Pub/Sub  │          │
│  │  (JWS signed)        │      │  (base64 encoded)    │          │
│  └──────────────────────┘      └──────────────────────┘          │
│           │                              │                        │
│           │                              │                        │
│           ▼                              ▼                        │
│  POST /apple/notifications   POST /google/notifications          │
│           │                              │                        │
└───────────┼──────────────────────────────┼────────────────────────┘
            │                              │
            │                              │
            ▼                              ▼
┌───────────────────────────────────────────────────────────────────┐
│                   AWS Lambda (CrudFunction)                       │
│                                                                   │
│  ┌─────────────────────────────────────────────────────────────┐ │
│  │ Apple Handler                  Google Handler              │ │
│  │ ─────────────                  ──────────────              │ │
│  │ 1. Decode JWS                  1. Decode Pub/Sub base64   │ │
│  │ 2. Validate Pydantic           2. Validate Pydantic       │ │
│  │ 3. Get originalTransactionId   3. Get purchaseToken       │ │
│  │ 4. Map to product_id           4. Map to user_id          │ │
│  │ 5. Get user from appAccount    5. Verify with Google API  │ │
│  │ 6. Process event               6. Process event           │ │
│  └─────────────────────────────────────────────────────────────┘ │
│           │                              │                        │
│           └──────────────┬───────────────┘                        │
│                          │                                        │
│                          ▼                                        │
│           ┌──────────────────────────────┐                        │
│           │   Unified Event Handlers     │                        │
│           │  ─────────────────────────   │                        │
│           │  - PURCHASED → INSERT access │                        │
│           │  - RENEWED → UPDATE expiry   │                        │
│           │  - EXPIRED → status_id = 2   │                        │
│           │  - REVOKED → status_id = 3   │                        │
│           └──────────────────────────────┘                        │
│                          │                                        │
│                          ▼                                        │
│              ┌────────────────────────┐                           │
│              │  PostgreSQL Database   │                           │
│              │  ─────────────────────│                           │
│              │  - access              │                           │
│              │  - payment_transaction │                           │
│              │  - purchase_token_map  │                           │
│              └────────────────────────┘                           │
└───────────────────────────────────────────────────────────────────┘
```

---

## Base de Datos

### Tablas Principales

#### 1. `product` - Catálogo de productos
```sql
CREATE TABLE product (
    product_id SERIAL PRIMARY KEY,
    product_name VARCHAR(255) NOT NULL,
    price DECIMAL(10, 2) NOT NULL,
    apple_product_id VARCHAR(255) UNIQUE,  -- "com.safetrade.trader1.monthly"
    google_product_id VARCHAR(255),         -- "trader1_monthly"
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);
```

#### 2. `access` - Suscripciones activas
```sql
CREATE TABLE access (
    access_id SERIAL PRIMARY KEY,
    user_id INT NOT NULL REFERENCES "user"(user_id),
    trader_id INT NOT NULL REFERENCES channel(channel_id),
    product_id INT NOT NULL REFERENCES product(product_id),
    original_transaction_id VARCHAR(500) NOT NULL,  -- Apple: originalTransactionId
                                                     -- Google: purchaseToken
    platform VARCHAR(20) NOT NULL,  -- "apple" o "google"
    status_id INT NOT NULL REFERENCES status(status_id),
    expiring_timestamp TIMESTAMP,
    auto_renew_status BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_access_transaction ON access(original_transaction_id);
CREATE INDEX idx_access_user ON access(user_id);
CREATE INDEX idx_access_platform ON access(platform);
```

#### 3. `payment_transaction` - Historial de transacciones
```sql
CREATE TABLE payment_transaction (
    payment_transaction_id SERIAL PRIMARY KEY,
    user_id INT NOT NULL REFERENCES "user"(user_id),
    payment_gateway_id VARCHAR(500) NOT NULL,  -- Apple: transactionId
                                                -- Google: orderId
    amount DECIMAL(10, 2) NOT NULL,
    status_id INT NOT NULL REFERENCES status(status_id),
    created_at TIMESTAMP DEFAULT NOW()
);
```

#### 4. `purchase_token_mapping` - Mapeo Google Play
```sql
CREATE TABLE purchase_token_mapping (
    purchase_token VARCHAR(500) PRIMARY KEY,
    user_id INT NOT NULL REFERENCES "user"(user_id),
    platform VARCHAR(20) NOT NULL DEFAULT 'google',
    product_id_google VARCHAR(255),
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_purchase_token_user ON purchase_token_mapping(user_id);
```

### Inicialización

```bash
# Ejecutar script de setup
psql -h safetrade-db.c43gy0gwqdcl.us-east-1.rds.amazonaws.com \
     -p 5432 \
     -U postgres \
     -d db \
     -f sql/setup_apple_products.sql
```

---

## Endpoints API

### 1. Apple StoreKit 2 Notifications

**POST /apple/notifications**

Recibe notificaciones de App Store Server Notifications V2.

**Request Body:**
```json
{
  "notificationType": "SUBSCRIBED",
  "data": {
    "signedTransactionInfo": "eyJhbGciOiJFUzI1NiIsIng1...",
    "signedRenewalInfo": "eyJhbGciOiJFUzI1NiIsIng1..."
  }
}
```

**Notification Types:**
- `SUBSCRIBED` → Nueva suscripción
- `DID_RENEW` → Renovación automática
- `EXPIRED` → Suscripción expirada
- `REFUND` → Reembolso emitido

**Response:**
```json
{
  "message": "Apple notification SUBSCRIBED processed successfully",
  "originalTransactionId": "200001234567890",
  "product": "Trader 5 - Monthly Subscription"
}
```

### 2. Google Play Billing Notifications

**POST /google/notifications**

Recibe notificaciones de Google Play Real-Time Developer Notifications vía Cloud Pub/Sub.

**Request Body (Pub/Sub):**
```json
{
  "message": {
    "data": "eyJ2ZXJzaW9uIjoiMS4wIiwicGFja2FnZU5hbWUi...",
    "messageId": "123456789",
    "publishTime": "2024-01-10T14:30:00Z"
  }
}
```

**Notification Types (código entero):**
- `4` = SUBSCRIPTION_PURCHASED
- `2` = SUBSCRIPTION_RENEWED
- `13` = SUBSCRIPTION_EXPIRED
- `12` = SUBSCRIPTION_REVOKED

**Response:**
```json
{
  "message": "Google notification type 2 processed successfully",
  "purchaseToken": "abcdefghijklmnop...",
  "product": "Trader 5 - Monthly Subscription"
}
```

### 3. Purchase Token Mapping

**POST /purchase-tokens**

Registra mapeo purchase_token → user_id (solo Google Play).

**Request Body:**
```json
{
  "purchase_token": "abcdefghijklmnopqrstuvwxyz1234567890",
  "cognito_sub": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
  "platform": "google",
  "product_id": "trader5_monthly"
}
```

**Response:**
```json
{
  "message": "Purchase token registered successfully",
  "purchase_token": "abcdefghijklmnop...",
  "user_id": 42,
  "username": "johndoe"
}
```

**GET /purchase-tokens/{purchase_token}**

Consulta mapeo existente.

**Response:**
```json
{
  "purchase_token": "abcdefghijklmnop...",
  "user_id": 42,
  "username": "johndoe",
  "email": "john@example.com",
  "platform": "google",
  "product_id": "trader5_monthly"
}
```

---

## Implementación iOS

Ver documentación completa: [docs/APPLE_STOREKIT_INTEGRATION.md](./APPLE_STOREKIT_INTEGRATION.md)

### Quick Start

```swift
import StoreKit

class SubscriptionManager: ObservableObject {
    func purchase(productId: String, cognitoSub: String) async throws {
        guard let product = try await Product.products(for: [productId]).first else {
            throw PurchaseError.productNotFound
        }
        
        let result = try await product.purchase(
            options: [
                .appAccountToken(UUID(uuidString: cognitoSub)!)
            ]
        )
        
        switch result {
        case .success(let verification):
            let transaction = try checkVerified(verification)
            await transaction.finish()
            print("✅ Purchase successful: \(transaction.id)")
        case .userCancelled:
            print("❌ User cancelled")
        case .pending:
            print("⏳ Purchase pending")
        }
    }
}
```

---

## Implementación Android

Ver documentación completa: [docs/GOOGLE_PLAY_INTEGRATION.md](./GOOGLE_PLAY_INTEGRATION.md)

### Quick Start

```kotlin
class BillingManager(
    private val context: Context,
    private val cognitoSub: String
) {
    fun launchPurchaseFlow(activity: Activity, productDetails: ProductDetails) {
        val offerToken = productDetails.subscriptionOfferDetails?.firstOrNull()?.offerToken ?: ""
        
        val billingFlowParams = BillingFlowParams.newBuilder()
            .setProductDetailsParamsList(listOf(
                BillingFlowParams.ProductDetailsParams.newBuilder()
                    .setProductDetails(productDetails)
                    .setOfferToken(offerToken)
                    .build()
            ))
            .setObfuscatedAccountId(cognitoSub)  // CRÍTICO
            .build()
        
        billingClient.launchBillingFlow(activity, billingFlowParams)
    }
    
    private fun handlePurchases(purchases: List<Purchase>) {
        for (purchase in purchases) {
            if (purchase.purchaseState == Purchase.PurchaseState.PURCHASED) {
                // IMPORTANTE: Registrar token inmediatamente
                registerPurchaseToken(purchase.purchaseToken, cognitoSub)
                acknowledgePurchase(purchase)
            }
        }
    }
    
    private fun registerPurchaseToken(token: String, cognitoSub: String) {
        // POST https://api.safetrade.com/purchase-tokens
        val request = mapOf(
            "purchase_token" to token,
            "cognito_sub" to cognitoSub,
            "platform" to "google"
        )
        apiService.registerPurchaseToken(request)
    }
}
```

---

## Testing

### Apple - Sandbox Testing

```bash
# Enviar notificación de prueba
python test_apple_notifications.py
```

Ver: [test_apple_notifications.py](../test_apple_notifications.py)

### Google - Pub/Sub Testing

```bash
# Enviar notificación de prueba
python test_google_notifications.py

# Test con mapeo de usuario
python test_google_notifications.py --new-purchase

# Ver queries de verificación
python test_google_notifications.py --check-db
```

Ver: [test_google_notifications.py](../test_google_notifications.py)

### Verificación en Base de Datos

```sql
-- Todas las suscripciones activas
SELECT 
    a.access_id,
    a.platform,
    a.original_transaction_id,
    s.status_name,
    a.expiring_timestamp,
    a.auto_renew_status,
    p.product_name,
    u.username
FROM access a
LEFT JOIN status s ON a.status_id = s.status_id
LEFT JOIN product p ON a.product_id = p.product_id
LEFT JOIN "user" u ON a.user_id = u.user_id
WHERE s.status_name = 'Active'
ORDER BY a.created_at DESC;

-- Transacciones de pago recientes
SELECT 
    pt.payment_transaction_id,
    pt.payment_gateway_id,
    pt.amount,
    s.status_name,
    u.username,
    pt.created_at
FROM payment_transaction pt
LEFT JOIN status s ON pt.status_id = s.status_id
LEFT JOIN "user" u ON pt.user_id = u.user_id
ORDER BY pt.created_at DESC
LIMIT 20;
```

---

## Deployment

### 1. Build y Deploy

```powershell
# Clean build
Remove-Item -Recurse -Force .aws-sam\build -ErrorAction SilentlyContinue
sam build --parallel

# Deploy
sam deploy --config-file samconfig.toml --config-env default --profile safetrade --no-confirm-changeset
```

### 2. Configuración Apple (App Store Connect)

1. **App Store Connect** → Tu App → **App Information**
2. En **Server Notifications**, configurar:
   - URL: `https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/apple/notifications`
   - Guardar cambios

### 3. Configuración Google (Cloud Console + Play Console)

#### 3.1 Google Cloud Console

```bash
# Crear topic de Pub/Sub
gcloud pubsub topics create safetrade-billing-notifications

# Dar permisos a Google Play
gcloud pubsub topics add-iam-policy-binding safetrade-billing-notifications \
  --member=serviceAccount:google-play-developer-notifications@system.gserviceaccount.com \
  --role=roles/pubsub.publisher

# Crear subscription push
gcloud pubsub subscriptions create safetrade-billing-subscription \
  --topic=safetrade-billing-notifications \
  --push-endpoint=https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/google/notifications \
  --ack-deadline=60
```

#### 3.2 Google Play Console

1. **Google Play Console** → Tu App → **Monetization Setup**
2. En **Real-time developer notifications**, configurar:
   - **Topic name:** `projects/PROJECT_ID/topics/safetrade-billing-notifications`
   - Guardar cambios

### 4. Crear Service Account (Google Play API)

```bash
# 1. Google Cloud Console → IAM & Admin → Service Accounts
# 2. Crear: "safetrade-play-api"
# 3. Descargar JSON key
# 4. Guardar en AWS Secrets Manager

aws secretsmanager create-secret \
  --name google-play-service-account \
  --secret-string file://service-account-key.json \
  --profile safetrade
```

### 5. Logs y Monitoreo

```powershell
# CrudFunction logs (IAP processing)
aws logs tail /aws/lambda/safetrade-CrudFunction-6Wn0KFhJMPzV --since 10m --profile safetrade --follow

# Filtrar solo Apple
aws logs filter-pattern /aws/lambda/safetrade-CrudFunction-6Wn0KFhJMPzV --filter-pattern "APPLE" --since 10m --profile safetrade

# Filtrar solo Google
aws logs filter-pattern /aws/lambda/safetrade-CrudFunction-6Wn0KFhJMPzV --filter-pattern "GOOGLE" --since 10m --profile safetrade
```

---

## Troubleshooting

### Apple Issues

#### "signedTransactionInfo failed to decode"
**Causa:** JWS mal formado o no es base64 válido.

**Solución:**
1. Verificar que el payload tiene 3 partes: `header.payload.signature`
2. Decodificar manualmente en https://jwt.io
3. Revisar logs de CloudWatch para ver el JWS exacto

#### "User not found with cognito_sub"
**Causa:** `appAccountToken` no coincide con ningún usuario.

**Solución:**
1. Verificar que iOS está enviando `appAccountToken` en la compra
2. Revisar que el UUID coincide con `cognito_sub` en la tabla `user`
3. Probar con Sandbox tester en TestFlight

### Google Issues

#### "Cannot determine user_id for SUBSCRIPTION_PURCHASED"
**Causa:** No existe mapeo `purchase_token` → `user_id`.

**Solución:**
1. La app Android debe llamar `POST /purchase-tokens` inmediatamente después de la compra
2. Verificar que la llamada se hace ANTES de que llegue la notificación de Google
3. Como alternativa, usar `obfuscatedAccountId` en la compra (similar a Apple)

#### "Failed to verify purchase token"
**Causa:** Service account no tiene permisos o credenciales incorrectas.

**Solución:**
1. Verificar service account en Google Cloud Console
2. Dar permisos en Google Play Console: **Users and Permissions**
3. Verificar que el JSON key está en Secrets Manager

#### "Pub/Sub not delivering notifications"
**Causa:** Push endpoint no responde 200 OK.

**Solución:**
1. Verificar que el endpoint `/google/notifications` está desplegado
2. Probar manualmente con curl
3. Revisar logs de Pub/Sub en Google Cloud Console → Logging

### Database Issues

#### "Duplicate key violation on access"
**Causa:** Intentando insertar la misma transacción dos veces.

**Solución:**
- Ya existe `ON CONFLICT (original_transaction_id) DO NOTHING`
- Revisar logs para identificar duplicados

#### "Foreign key violation on product_id"
**Causa:** Producto no existe en DB.

**Solución:**
```bash
# Ejecutar setup script
psql -h safetrade-db.c43gy0gwqdcl.us-east-1.rds.amazonaws.com \
     -p 5432 \
     -U postgres \
     -d db \
     -f sql/setup_apple_products.sql
```

---

## Referencias

### Documentación Oficial

- [Apple StoreKit 2](https://developer.apple.com/documentation/storekit)
- [Apple Server Notifications V2](https://developer.apple.com/documentation/appstoreservernotifications)
- [Google Play Billing](https://developer.android.com/google/play/billing)
- [Google RTDN](https://developer.android.com/google/play/billing/rtdn-reference)
- [Google Play Developer API](https://developers.google.com/android-publisher)

### Documentación del Proyecto

- [APPLE_STOREKIT_INTEGRATION.md](./APPLE_STOREKIT_INTEGRATION.md) - Guía completa de Apple
- [GOOGLE_PLAY_INTEGRATION.md](./GOOGLE_PLAY_INTEGRATION.md) - Guía completa de Google
- [APPLE_INTEGRATION_FLOWCHART.md](./APPLE_INTEGRATION_FLOWCHART.md) - Diagramas de flujo
- [test_apple_notifications.py](../test_apple_notifications.py) - Script de testing Apple
- [test_google_notifications.py](../test_google_notifications.py) - Script de testing Google

---

**Autor:** Backend Senior - SafeTrade Team  
**Versión:** 1.0  
**Última Actualización:** Diciembre 10, 2025
