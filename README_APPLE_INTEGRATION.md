# Apple StoreKit 2 Integration - Quick Start Guide

## 🚀 Resumen

Implementación completa del endpoint de notificaciones de Apple App Store Server Notifications V2 para gestionar suscripciones y compras in-app.

**Endpoint:** `POST /apple/notifications`  
**Estado:** ✅ Implementado - Listo para testing

---

## 📋 Checklist de Implementación

### Backend (Lambda/API Gateway) ✅
- [x] Schemas Pydantic para validación (`AppleNotificationPayload`, `AppleTransactionInfo`, etc.)
- [x] Decodificación JWS (`_decode_jws_payload`)
- [x] Mapeo de productos Apple → DB (`_get_product_by_apple_id`)
- [x] Handlers para eventos:
  - [x] `SUBSCRIBED` → Crear registro en `access`
  - [x] `DID_RENEW` → Actualizar `expiring_timestamp`
  - [x] `EXPIRED` → Marcar como inactivo
  - [x] `REFUND` → Procesar reembolso
- [x] Registro de transacciones en `payment_transaction`
- [x] Ruta registrada en `template.yaml`
- [x] Documentación completa (`APPLE_STOREKIT_INTEGRATION.md`)
- [x] Script de testing (`test_apple_notifications.py`)
- [x] Script SQL de setup (`setup_apple_products.sql`)

### Base de Datos
- [ ] Ejecutar `sql/setup_apple_products.sql`
- [ ] Verificar productos creados
- [ ] Configurar `trader_id` en canales
- [ ] Crear usuario de prueba

### App Store Connect
- [ ] Crear productos en App Store Connect
- [ ] Configurar webhook URL de notificaciones
- [ ] Configurar Sandbox testers

### App iOS
- [ ] Implementar `appAccountToken` en compras
- [ ] Testing en TestFlight con Sandbox

---

## 🔧 Setup Rápido

### 1. Preparar Base de Datos

```bash
# Conectar a PostgreSQL
psql -h safetrade-db.c43gy0gwqdcl.us-east-1.rds.amazonaws.com -p 5432 -U postgres -d db

# Ejecutar script de setup
\i sql/setup_apple_products.sql

# Verificar productos
SELECT product_id, product_name, price, apple_product_id 
FROM product 
WHERE apple_product_id IS NOT NULL;
```

**Productos Creados:**
- `com.safetrade.trader1.monthly` - $9.99
- `com.safetrade.trader2.monthly` - $14.99
- `com.safetrade.trader1.yearly` - $95.99
- `com.safetrade.single_trade` - $4.99
- Más en `sql/setup_apple_products.sql`

### 2. Configurar Canales y Traders

```sql
-- Asignar trader_id a cada canal
UPDATE channel SET trader_id = 1 WHERE channel_id = 1;
UPDATE channel SET trader_id = 2 WHERE channel_id = 2;
-- etc...

-- Verificar
SELECT channel_id, trader_id FROM channel;
```

### 3. Desplegar Backend

```powershell
# Build y deploy
sam build --parallel
sam deploy --config-file samconfig.toml --config-env default --profile safetrade --no-confirm-changeset

# Verificar deployment
aws cloudformation describe-stacks `
  --stack-name safetrade `
  --profile safetrade `
  --query "Stacks[0].Outputs[?OutputKey=='ApiUrl'].OutputValue" `
  --output text
```

**URL del endpoint:**  
`https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/apple/notifications`

### 4. Configurar App Store Connect

1. **Crear Productos:**
   - Ir a **App Store Connect** → Tu App → **Monetization** → **In-App Purchases**
   - Crear productos con los IDs definidos en la DB:
     - `com.safetrade.trader1.monthly`
     - `com.safetrade.trader1.yearly`
     - etc.

2. **Configurar Notificaciones:**
   - Ir a **App Information** → **App Store Server Notifications**
   - **Production URL:** `https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/apple/notifications`
   - **Sandbox URL:** `https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/apple/notifications`
   - **Version:** V2
   - Guardar cambios

3. **Crear Sandbox Tester:**
   - **Users and Access** → **Sandbox Testers**
   - Crear usuario de prueba con email único

### 5. Implementar en iOS App

**SwiftUI Example:**

```swift
import StoreKit

struct SubscriptionView: View {
    @State private var products: [Product] = []
    let cognitoSub: String  // Del usuario autenticado
    
    var body: some View {
        List(products, id: \.id) { product in
            Button(action: {
                Task {
                    await purchase(product: product)
                }
            }) {
                VStack(alignment: .leading) {
                    Text(product.displayName)
                    Text(product.displayPrice)
                        .foregroundColor(.gray)
                }
            }
        }
        .task {
            await loadProducts()
        }
    }
    
    func loadProducts() async {
        do {
            products = try await Product.products(for: [
                "com.safetrade.trader1.monthly",
                "com.safetrade.trader1.yearly"
            ])
        } catch {
            print("Failed to load products: \(error)")
        }
    }
    
    func purchase(product: Product) async {
        do {
            // IMPORTANTE: Configurar appAccountToken con cognito_sub
            let result = try await product.purchase(
                options: [
                    .appAccountToken(UUID(uuidString: cognitoSub)!)
                ]
            )
            
            switch result {
            case .success(let verification):
                print("✅ Purchase successful")
                // Verificar la transacción
                switch verification {
                case .verified(let transaction):
                    print("Transaction verified: \(transaction.id)")
                    await transaction.finish()
                case .unverified(let transaction, let error):
                    print("Transaction unverified: \(error)")
                }
                
            case .userCancelled:
                print("User cancelled purchase")
                
            case .pending:
                print("Purchase pending")
                
            @unknown default:
                break
            }
        } catch {
            print("Purchase failed: \(error)")
        }
    }
}
```

**Key Points:**
- ✅ Usar `appAccountToken(UUID(uuidString: cognitoSub)!)` en TODAS las compras
- ✅ Esto permite identificar al usuario en notificaciones SUBSCRIBED
- ✅ Llamar `transaction.finish()` después de verificar

---

## 🧪 Testing

### Opción 1: Script Python (Testing Manual)

```bash
# Instalar dependencias
pip install requests

# Ejecutar tests
python test_apple_notifications.py
```

**Tests Incluidos:**
1. ✅ SUBSCRIBED - Compra inicial
2. ✅ DID_RENEW - Renovación automática
3. ✅ EXPIRED - Suscripción expirada
4. ✅ REFUND - Reembolso procesado
5. ✅ Invalid Product - Producto no encontrado

### Opción 2: Testing Real con Sandbox

```bash
# 1. Build y deploy (si no lo has hecho)
sam build --parallel
sam deploy --config-file samconfig.toml --config-env default --profile safetrade --no-confirm-changeset

# 2. Monitorear logs en tiempo real
aws logs tail /aws/lambda/safetrade-CrudFunction-6Wn0KFhJMPzV `
  --since 5m `
  --profile safetrade `
  --follow

# 3. Hacer compra desde TestFlight con Sandbox tester

# 4. Verificar en la DB
psql -h safetrade-db.c43gy0gwqdcl.us-east-1.rds.amazonaws.com -p 5432 -U postgres -d db -c "
SELECT 
    a.access_id, 
    a.user_id, 
    a.original_transaction_id, 
    a.platform, 
    a.expiring_timestamp,
    p.product_name,
    s.status_name
FROM access a
JOIN product p ON p.product_id = a.product_id
JOIN status s ON s.status_id = a.status_id
WHERE a.platform = 'apple'
ORDER BY a.created_at DESC
LIMIT 5;
"
```

### Opción 3: Postman

```json
POST https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/apple/notifications
Content-Type: application/json

{
  "notificationType": "SUBSCRIBED",
  "subtype": "INITIAL_BUY",
  "notificationUUID": "test-uuid-12345",
  "data": {
    "signedTransactionInfo": "eyJhbGc...MOCK_JWS",
    "environment": "Sandbox",
    "status": 1
  },
  "version": "2.0",
  "signedDate": 1702300000000
}
```

---

## 📊 Monitoreo

### CloudWatch Logs

```bash
# Ver logs recientes
aws logs tail /aws/lambda/safetrade-CrudFunction-6Wn0KFhJMPzV --since 10m --profile safetrade

# Filtrar solo notificaciones de Apple
aws logs filter-log-events `
  --log-group-name /aws/lambda/safetrade-CrudFunction-6Wn0KFhJMPzV `
  --filter-pattern "Apple Notification" `
  --profile safetrade

# Buscar errores
aws logs filter-log-events `
  --log-group-name /aws/lambda/safetrade-CrudFunction-6Wn0KFhJMPzV `
  --filter-pattern "ERROR" `
  --profile safetrade
```

### Logs Esperados (Exitosos)

```
📬 Apple Notification received: type=SUBSCRIBED, uuid=12345...
✅ SUBSCRIBED: Created access_id=123 for user_id=456

📬 Apple Notification received: type=DID_RENEW, uuid=67890...
✅ DID_RENEW: Updated access for original_tx=1000000..., new expiry=2024-02-10 14:30:00+00

📬 Apple Notification received: type=EXPIRED, uuid=abcde...
✅ EXPIRED: Deactivated subscription for original_tx=1000000...
```

### Queries de Verificación

```sql
-- Verificar suscripciones activas
SELECT 
    u.email,
    p.product_name,
    a.platform,
    a.expiring_timestamp,
    a.auto_renew_status,
    s.status_name
FROM access a
JOIN public."user" u ON u.user_id = a.user_id
JOIN product p ON p.product_id = a.product_id
JOIN status s ON s.status_id = a.status_id
WHERE a.platform = 'apple'
AND a.status_id = 1  -- Active
ORDER BY a.expiring_timestamp DESC;

-- Verificar historial de transacciones
SELECT 
    pt.transaction_id,
    u.email,
    p.product_name,
    pt.amount,
    s.status_name,
    pt.payment_gateway_id,
    pt.created_at
FROM payment_transaction pt
JOIN public."user" u ON u.user_id = pt.user_id
JOIN product p ON p.product_id = pt.product_id
JOIN status s ON s.status_id = pt.status_id
WHERE pt.payment_gateway_id LIKE '2%'  -- Apple transaction IDs
ORDER BY pt.created_at DESC
LIMIT 10;

-- Verificar notificaciones procesadas (si creaste la tabla de log)
SELECT 
    notification_type,
    original_transaction_id,
    product_id,
    processed_at
FROM apple_notifications_log
ORDER BY processed_at DESC
LIMIT 10;
```

---

## 🛠️ Troubleshooting

### Problema: "Product not found for apple_product_id"

**Causa:** El producto no existe en la DB.

**Solución:**
```sql
-- Verificar productos
SELECT product_id, apple_product_id FROM product WHERE apple_product_id IS NOT NULL;

-- Insertar producto faltante
INSERT INTO product (product_name, product_type, price, apple_product_id)
VALUES ('Trader X - Monthly', 'subscription', 19.99, 'com.safetrade.traderX.monthly');
```

### Problema: "Cannot determine user_id for SUBSCRIBED event"

**Causa:** `appAccountToken` no está configurado en iOS o no coincide con `cognito_sub`.

**Solución:**
```swift
// En iOS, configurar appAccountToken al comprar:
.appAccountToken(UUID(uuidString: cognitoSub)!)

// Verificar que cognito_sub existe en DB:
SELECT user_id, cognito_sub FROM public."user" WHERE cognito_sub = 'xxx';
```

### Problema: Apple no envía notificaciones

**Causa:** URL del webhook mal configurada o respuesta != 200.

**Solución:**
1. Verificar URL en App Store Connect
2. Hacer compra de prueba en Sandbox
3. Verificar logs de CloudWatch
4. Apple puede tardar hasta 30 minutos en enviar notificaciones de Sandbox

---

## 📚 Recursos Adicionales

- 📖 **Documentación Completa:** `docs/APPLE_STOREKIT_INTEGRATION.md`
- 🧪 **Script de Testing:** `test_apple_notifications.py`
- 🗄️ **Setup DB:** `sql/setup_apple_products.sql`
- 🍎 **Apple Docs:** [App Store Server Notifications V2](https://developer.apple.com/documentation/appstoreservernotifications)
- 🔐 **JWS Verification:** [Apple JWS Documentation](https://developer.apple.com/documentation/appstoreservernotifications/jwsdecodedheader)

---

## ✅ Next Steps

1. **Ejecutar `sql/setup_apple_products.sql`** en la DB de desarrollo
2. **Deploy del backend** con `sam deploy`
3. **Configurar productos** en App Store Connect
4. **Testing con Sandbox** usando TestFlight
5. **Implementar verificación de firma JWS** para producción (ver docs)
6. **Configurar notificaciones al usuario** (push notifications cuando renueva/expira)

---

**Última Actualización:** Diciembre 10, 2025  
**Estado:** ✅ Implementación completa  
**Autor:** Backend Senior - SafeTrade Team  
**Version:** 1.0.0
