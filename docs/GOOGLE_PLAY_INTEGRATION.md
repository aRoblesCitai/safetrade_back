# Google Play Billing Integration - Notificaciones en Tiempo Real

## Descripción General

Documentación de la integración con Google Play Billing para procesar notificaciones de suscripciones y compras in-app mediante Real-Time Developer Notifications (RTDN).

**Endpoint:** `POST /google/notifications`

## Arquitectura de Integración

```
Google Play Store
        ↓ (Cloud Pub/Sub)
POST /google/notifications
        ↓
1. Decodificar mensaje Pub/Sub (base64)
        ↓
2. Validación Pydantic (GoogleDeveloperNotification)
        ↓
3. Verificar purchase_token con Google Play API
        ↓
4. Mapeo de Producto (google_product_id → product_id + trader_id)
        ↓
5. Switch por notificationType:
   - SUBSCRIPTION_PURCHASED (4) → Crear access + payment_transaction
   - SUBSCRIPTION_RENEWED (2) → Actualizar expiring_timestamp
   - SUBSCRIPTION_EXPIRED (13) → status_id = 2
   - SUBSCRIPTION_REVOKED (12) → status_id = 3 + reembolso
        ↓
6. Respuesta 200 OK
```

## Tipos de Notificaciones de Google

### Suscripciones (subscriptionNotification.notificationType)

| Código | Nombre | Descripción | Acción en Backend |
|--------|--------|-------------|-------------------|
| 1 | SUBSCRIPTION_RECOVERED | Recuperada de estado on-hold | Actualizar status_id = 1 |
| 2 | SUBSCRIPTION_RENEWED | Renovación automática | UPDATE expiring_timestamp |
| 3 | SUBSCRIPTION_CANCELED | Usuario canceló | Marcar para expiración |
| 4 | SUBSCRIPTION_PURCHASED | Nueva compra | INSERT access |
| 5 | SUBSCRIPTION_ON_HOLD | Pago fallido, en espera | UPDATE status a on-hold |
| 6 | SUBSCRIPTION_IN_GRACE_PERIOD | Periodo de gracia activo | Mantener acceso |
| 7 | SUBSCRIPTION_RESTARTED | Reactivada por usuario | UPDATE status_id = 1 |
| 8 | SUBSCRIPTION_PRICE_CHANGE_CONFIRMED | Cambio de precio aceptado | Log evento |
| 9 | SUBSCRIPTION_DEFERRED | Renovación diferida | UPDATE fecha |
| 10 | SUBSCRIPTION_PAUSED | Pausada por usuario | UPDATE status |
| 11 | SUBSCRIPTION_PAUSE_SCHEDULE_CHANGED | Cambio en pausa programada | Log evento |
| 12 | SUBSCRIPTION_REVOKED | Reembolso/revocación | UPDATE status_id = 3 |
| 13 | SUBSCRIPTION_EXPIRED | Expirada | UPDATE status_id = 2 |

## Configuración en Google Cloud

### 1. Google Cloud Console

#### Crear Proyecto
```bash
# 1. Ir a https://console.cloud.google.com
# 2. Crear nuevo proyecto: "SafeTrade-InAppPurchases"
# 3. Habilitar APIs necesarias
```

#### Habilitar APIs
```bash
gcloud services enable androidpublisher.googleapis.com
gcloud services enable pubsub.googleapis.com
```

#### Crear Topic de Pub/Sub
```bash
# Crear topic
gcloud pubsub topics create safetrade-billing-notifications

# Dar permisos a Google Play para publicar
gcloud pubsub topics add-iam-policy-binding safetrade-billing-notifications \
  --member=serviceAccount:google-play-developer-notifications@system.gserviceaccount.com \
  --role=roles/pubsub.publisher
```

#### Crear Subscription de Pub/Sub (Push)
```bash
gcloud pubsub subscriptions create safetrade-billing-subscription \
  --topic=safetrade-billing-notifications \
  --push-endpoint=https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/google/notifications \
  --ack-deadline=60
```

### 2. Google Play Console

#### Configurar Notificaciones en Tiempo Real
1. Ir a **Google Play Console** → Tu App → **Monetization Setup**
2. En **Real-time developer notifications**, configurar:
   - **Topic name:** `projects/PROJECT_ID/topics/safetrade-billing-notifications`
   - Guardar cambios

#### Enviar Notificación de Test
```bash
# Desde Google Play Console → Monetization Setup → Send test notification
# Esto enviará una notificación de prueba al endpoint
```

### 3. Service Account (Para API de Google Play)

#### Crear Service Account
```bash
# 1. Ir a Google Cloud Console → IAM & Admin → Service Accounts
# 2. Crear service account: "safetrade-play-api"
# 3. Descargar JSON key
# 4. Guardar en AWS Secrets Manager o S3
```

#### Dar permisos en Google Play Console
1. Ir a **Users and Permissions** → **Invite new users**
2. Agregar el email del service account
3. Asignar permisos: **View financial data**, **View app information and download bulk reports**

## Mapeo de Productos

### Convención de Nombres

**Google Play:**
- `trader1_monthly` → Trader 1 suscripción mensual
- `trader1_yearly` → Trader 1 suscripción anual
- `single_trade` → Compra única de trade

**Mapeo en DB:**
```sql
SELECT 
    p.product_id,
    p.product_name,
    p.price,
    p.google_product_id,
    c.trader_id
FROM product p
LEFT JOIN channel c ON c.channel_id::text = 
    REGEXP_REPLACE(p.google_product_id, '^trader(\d+)_.*$', '\1')
WHERE p.google_product_id = 'trader5_monthly';
```

## Estructura de Notificaciones

### Pub/Sub Message (Lo que recibe el endpoint)
```json
{
  "message": {
    "data": "eyJ2ZXJzaW9uIjoiMS4wIiwicGFja2FnZU5hbWUiOi...",  // base64
    "messageId": "123456789012",
    "publishTime": "2024-01-10T14:30:00.123Z",
    "attributes": {
      "key": "value"
    }
  },
  "subscription": "projects/PROJECT_ID/subscriptions/safetrade-billing-subscription"
}
```

### DeveloperNotification (Decodificado del data)
```json
{
  "version": "1.0",
  "packageName": "com.safetrade.app",
  "eventTimeMillis": "1702300000000",
  "subscriptionNotification": {
    "version": "1.0",
    "notificationType": 4,
    "purchaseToken": "abcdefghijklmnopqrstuvwxyz1234567890",
    "subscriptionId": "trader5_monthly"
  }
}
```

### Purchase Data (Desde Google Play API)
```json
{
  "kind": "androidpublisher#subscriptionPurchase",
  "startTimeMillis": "1702300000000",
  "expiryTimeMillis": "1704892000000",
  "autoRenewing": true,
  "priceCurrencyCode": "USD",
  "priceAmountMicros": "29990000",
  "countryCode": "US",
  "developerPayload": "",
  "paymentState": 1,
  "orderId": "GPA.1234-5678-9012-34567"
}
```

## Implementación en Android

### build.gradle (Module: app)
```gradle
dependencies {
    // Google Play Billing Library
    implementation 'com.android.billingclient:billing:6.1.0'
    
    // Kotlin coroutines (si usas Kotlin)
    implementation 'org.jetbrains.kotlinx:kotlinx-coroutines-android:1.7.3'
}
```

### BillingManager.kt (Kotlin)
```kotlin
import com.android.billingclient.api.*
import kotlinx.coroutines.flow.MutableStateFlow

class BillingManager(
    private val context: Context,
    private val cognitoSub: String
) {
    private lateinit var billingClient: BillingClient
    private val purchaseUpdatesFlow = MutableStateFlow<List<Purchase>>(emptyList())
    
    fun init() {
        billingClient = BillingClient.newBuilder(context)
            .setListener { billingResult, purchases ->
                if (billingResult.responseCode == BillingClient.BillingResponseCode.OK && purchases != null) {
                    handlePurchases(purchases)
                }
            }
            .enablePendingPurchases()
            .build()
        
        billingClient.startConnection(object : BillingClientStateListener {
            override fun onBillingSetupFinished(billingResult: BillingResult) {
                if (billingResult.responseCode == BillingClient.BillingResponseCode.OK) {
                    println("✅ Billing client connected")
                    queryProducts()
                }
            }
            
            override fun onBillingServiceDisconnected() {
                println("⚠️ Billing service disconnected, retrying...")
                // Reintentar conexión
            }
        })
    }
    
    suspend fun queryProducts() {
        val productList = listOf(
            QueryProductDetailsParams.Product.newBuilder()
                .setProductId("trader1_monthly")
                .setProductType(BillingClient.ProductType.SUBS)
                .build(),
            QueryProductDetailsParams.Product.newBuilder()
                .setProductId("trader1_yearly")
                .setProductType(BillingClient.ProductType.SUBS)
                .build()
        )
        
        val params = QueryProductDetailsParams.newBuilder()
            .setProductList(productList)
            .build()
        
        val productDetailsResult = billingClient.queryProductDetails(params)
        
        if (productDetailsResult.billingResult.responseCode == BillingClient.BillingResponseCode.OK) {
            val products = productDetailsResult.productDetailsList ?: emptyList()
            println("Found ${products.size} products")
        }
    }
    
    fun launchPurchaseFlow(
        activity: Activity,
        productDetails: ProductDetails
    ) {
        val offerToken = productDetails.subscriptionOfferDetails?.firstOrNull()?.offerToken ?: ""
        
        val productDetailsParamsList = listOf(
            BillingFlowParams.ProductDetailsParams.newBuilder()
                .setProductDetails(productDetails)
                .setOfferToken(offerToken)
                .build()
        )
        
        val billingFlowParams = BillingFlowParams.newBuilder()
            .setProductDetailsParamsList(productDetailsParamsList)
            // CRÍTICO: Enviar obfuscatedAccountId para identificar al usuario
            .setObfuscatedAccountId(cognitoSub)
            .build()
        
        val billingResult = billingClient.launchBillingFlow(activity, billingFlowParams)
        
        if (billingResult.responseCode != BillingClient.BillingResponseCode.OK) {
            println("❌ Error launching billing flow: ${billingResult.debugMessage}")
        }
    }
    
    private fun handlePurchases(purchases: List<Purchase>) {
        for (purchase in purchases) {
            if (purchase.purchaseState == Purchase.PurchaseState.PURCHASED) {
                if (!purchase.isAcknowledged) {
                    acknowledgePurchase(purchase)
                }
                
                // IMPORTANTE: Enviar purchase_token a tu backend
                sendPurchaseTokenToBackend(purchase.purchaseToken, cognitoSub)
            }
        }
    }
    
    private fun acknowledgePurchase(purchase: Purchase) {
        val acknowledgePurchaseParams = AcknowledgePurchaseParams.newBuilder()
            .setPurchaseToken(purchase.purchaseToken)
            .build()
        
        billingClient.acknowledgePurchase(acknowledgePurchaseParams) { billingResult ->
            if (billingResult.responseCode == BillingClient.BillingResponseCode.OK) {
                println("✅ Purchase acknowledged")
            }
        }
    }
    
    private fun sendPurchaseTokenToBackend(purchaseToken: String, cognitoSub: String) {
        // Llamar a tu API para mapear purchase_token → user_id
        // POST https://api.safetrade.com/purchase-tokens
        // Body: { "purchase_token": "...", "cognito_sub": "...", "platform": "google" }
    }
}
```

### MainActivity.kt
```kotlin
class MainActivity : ComponentActivity() {
    private lateinit var billingManager: BillingManager
    
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        
        // Obtener cognito_sub del usuario autenticado
        val cognitoSub = "a1b2c3d4-e5f6-7890-abcd-ef1234567890"
        
        billingManager = BillingManager(this, cognitoSub)
        billingManager.init()
        
        setContent {
            SubscriptionScreen(billingManager)
        }
    }
}
```

## Verificación de Purchase Token con Google API

### Implementar en Lambda (Opcional - Función Separada)

```python
from google.oauth2 import service_account
from googleapiclient.discovery import build
import boto3
import json

def get_google_credentials():
    """Obtiene credenciales del service account desde Secrets Manager."""
    secret_name = "google-play-service-account"
    region = "us-east-1"
    
    session = boto3.session.Session()
    client = session.client(service_name='secretsmanager', region_name=region)
    
    secret_value = client.get_secret_value(SecretId=secret_name)
    secret_dict = json.loads(secret_value['SecretString'])
    
    credentials = service_account.Credentials.from_service_account_info(
        secret_dict,
        scopes=['https://www.googleapis.com/auth/androidpublisher']
    )
    
    return credentials

def verify_subscription_purchase(package_name, subscription_id, purchase_token):
    """Verifica una compra de suscripción con la API de Google Play."""
    credentials = get_google_credentials()
    service = build('androidpublisher', 'v3', credentials=credentials)
    
    try:
        result = service.purchases().subscriptions().get(
            packageName=package_name,
            subscriptionId=subscription_id,
            token=purchase_token
        ).execute()
        
        return result
    except Exception as e:
        print(f"Error verifying purchase: {e}")
        return None
```

## Endpoint Adicional: Mapear Purchase Token → User ID

Como Google no envía identificador del usuario en las notificaciones (solo purchase_token), necesitas un endpoint adicional:

### POST /purchase-tokens
```python
@route("POST", r"/purchase-tokens")
def register_purchase_token(event, qs, params):
    """
    Registra un purchase_token de Google Play con el user_id.
    
    La app Android debe llamar este endpoint INMEDIATAMENTE después
    de una compra exitosa para mapear el token con el usuario.
    
    Body:
    {
      "purchase_token": "abcdefgh...",
      "cognito_sub": "a1b2c3d4-...",
      "platform": "google",
      "product_id": "trader5_monthly"
    }
    """
    body = parse_body(event)
    
    purchase_token = body.get('purchase_token')
    cognito_sub = body.get('cognito_sub')
    platform = body.get('platform', 'google')
    product_id_google = body.get('product_id')
    
    if not all([purchase_token, cognito_sub, product_id_google]):
        return resp(400, {"message": "Missing required fields"})
    
    # Obtener user_id
    user = fetch_one(
        "SELECT user_id FROM public.\"user\" WHERE cognito_sub = %s;",
        (cognito_sub,)
    )
    
    if not user:
        return resp(404, {"message": "User not found"})
    
    # Guardar mapeo en tabla temporal
    execute(
        """
        INSERT INTO purchase_token_mapping (purchase_token, user_id, platform, product_id_google, created_at)
        VALUES (%s, %s, %s, %s, NOW())
        ON CONFLICT (purchase_token) DO UPDATE
        SET user_id = EXCLUDED.user_id, updated_at = NOW();
        """,
        (purchase_token, user['user_id'], platform, product_id_google)
    )
    
    return resp(201, {
        "message": "Purchase token registered",
        "purchase_token": purchase_token[:20] + "...",
        "user_id": user['user_id']
    })
```

### Crear Tabla purchase_token_mapping
```sql
CREATE TABLE purchase_token_mapping (
    purchase_token VARCHAR(500) PRIMARY KEY,
    user_id INT NOT NULL REFERENCES "user"(user_id),
    platform VARCHAR(20) NOT NULL,
    product_id_google VARCHAR(255),
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_purchase_token_user ON purchase_token_mapping(user_id);
```

## Testing

### 1. Notificación de Test desde Google Play Console
```bash
# Google Play Console → Monetization Setup → Send test notification
# Verificar logs en CloudWatch
aws logs tail /aws/lambda/safetrade-CrudFunction-... --follow
```

### 2. Simular con curl
```bash
# Crear payload base64
echo '{
  "version": "1.0",
  "packageName": "com.safetrade.app",
  "eventTimeMillis": "1702300000000",
  "subscriptionNotification": {
    "version": "1.0",
    "notificationType": 4,
    "purchaseToken": "test_token_123456",
    "subscriptionId": "trader5_monthly"
  }
}' | base64

# Enviar a endpoint
curl -X POST https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/google/notifications \
  -H "Content-Type: application/json" \
  -d '{
    "message": {
      "data": "<base64_payload>",
      "messageId": "test-123",
      "publishTime": "2024-01-10T14:30:00Z"
    },
    "subscription": "projects/PROJECT_ID/subscriptions/test"
  }'
```

## Troubleshooting

### Problema: "Cannot determine user_id for SUBSCRIPTION_PURCHASED"
**Causa:** No existe mapeo purchase_token → user_id.

**Solución:**
1. Implementar endpoint POST /purchase-tokens
2. La app Android debe llamarlo después de cada compra
3. Agregar ruta en template.yaml

### Problema: "Failed to verify purchase token"
**Causa:** Service account no tiene permisos o credenciales incorrectas.

**Solución:**
1. Verificar service account en Google Cloud Console
2. Dar permisos en Google Play Console
3. Verificar que el JSON key está en Secrets Manager

### Problema: Pub/Sub no entrega notificaciones
**Causa:** Push endpoint no responde 200 OK o autenticación falla.

**Solución:**
1. Verificar que el endpoint está desplegado
2. Probar con curl manualmente
3. Revisar logs de Pub/Sub en Google Cloud Console

## Referencias

- [Google Play Billing Library](https://developer.android.com/google/play/billing)
- [Real-Time Developer Notifications](https://developer.android.com/google/play/billing/rtdn-reference)
- [Google Play Developer API](https://developers.google.com/android-publisher)
- [Cloud Pub/Sub Push Subscriptions](https://cloud.google.com/pubsub/docs/push)

---

**Última Actualización:** Diciembre 10, 2025  
**Estado:** ✅ Implementado - Requiere configuración de Google Cloud  
**Autor:** Backend Senior - SafeTrade Team
