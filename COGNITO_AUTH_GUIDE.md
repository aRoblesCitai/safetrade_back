# 🔐 Guía de Autenticación con AWS Cognito

Esta guía explica cómo obtener tokens de Cognito para testing de la API SafeTrade.

## 📋 Requisitos

```bash
pip install boto3 requests
```

Asegúrate de tener configurado el perfil AWS `safetrade`:
```bash
aws configure --profile safetrade
```

## 🎯 Uso Rápido

### 1. Obtener Token de Cognito

**Primera vez (crear usuario y guardar credenciales):**
```bash
python get_cognito_token.py --create-user -u tu@email.com -p TuPassword123! --save
```

**Autenticación con usuario existente:**
```bash
python get_cognito_token.py -u tu@email.com -p TuPassword123! --save
```

**Usar credenciales guardadas:**
```bash
python get_cognito_token.py --use-saved
```

**Ver token guardado:**
```bash
python get_cognito_token.py --show-saved
```

### 2. Probar Endpoint de Close Trade

**Con token automático (recomendado):**
```bash
# Cerrar trade específico
python test_close_trade.py --trade-id 140

# Con precio y notas
python test_close_trade.py --trade-id 140 --price 1.2345 --notes "Mercado volátil"
```

**Con token manual:**
```bash
python test_close_trade.py --trade-id 140 --token "eyJraWQiOiJ..."
```

## 📁 Archivos Generados

Estos archivos se crean automáticamente y contienen información sensible (no commitear):

- `.cognito_credentials.json` - Credenciales guardadas (username/password)
- `.cognito_token.json` - Token de autenticación activo

Ya están en `.gitignore`.

## 🔑 Información de Cognito

**User Pool ID:** `us-east-1_yQDvL33XE`  
**App Client ID:** `7a6hj8ne1l5d1e68dpd49hn9m4`  
**Region:** `us-east-1`  
**Profile:** `safetrade`

## 📖 Ejemplos Completos

### Flujo Completo: Crear Usuario y Cerrar Trade

```bash
# 1. Crear usuario y obtener token
python get_cognito_token.py --create-user -u trader@example.com -p MyPass123! --save

# 2. Usar token para cerrar un trade
python test_close_trade.py --trade-id 140 --notes "Cerrando por análisis de mercado"

# 3. Reutilizar token guardado (siguiente vez)
python test_close_trade.py --trade-id 141
```

### Usar Token con curl

```bash
# 1. Obtener token
python get_cognito_token.py --show-saved

# 2. Copiar el IdToken y usar con curl
curl -X PATCH \
  "https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/dev/trade/140/close" \
  -H "Authorization: Bearer eyJraWQiOiJ..." \
  -H "Content-Type: application/json" \
  -d '{"close_price": 1.2345, "notes": "Manual close"}'
```

### Usar Token con Python

```python
import requests
import json

# Cargar token guardado
with open('.cognito_token.json', 'r') as f:
    token_data = json.load(f)

headers = {
    "Authorization": f"Bearer {token_data['id_token']}",
    "Content-Type": "application/json"
}

# Cerrar trade
response = requests.patch(
    "https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/dev/trade/140/close",
    headers=headers,
    json={
        "close_price": 1.2345,
        "notes": "Cerrando manualmente"
    }
)

print(response.status_code)
print(response.json())
```

## 🧪 Testing de Seguridad

### Verificar que solo el owner puede cerrar trades:

```bash
# 1. Crear dos usuarios diferentes
python get_cognito_token.py --create-user -u trader1@example.com -p Pass123! --save

# 2. Obtener token de trader1 y guardar
python get_cognito_token.py --use-saved > trader1_token.txt

# 3. Crear trader2 y obtener su token
python get_cognito_token.py --create-user -u trader2@example.com -p Pass123! --save

# 4. Intentar cerrar trade de trader1 con token de trader2 (debe fallar con 403)
python test_close_trade.py --trade-id 140 --token "$(cat trader1_token.txt)"
```

## ⚠️ Troubleshooting

### Error: "UserNotFoundException"
```bash
# Solución: Crear el usuario primero
python get_cognito_token.py --create-user -u tu@email.com -p TuPassword123!
```

### Error: "Token expirado"
```bash
# Solución: Re-autenticarse
python get_cognito_token.py --use-saved
```

### Error: "403 Forbidden" al cerrar trade
```bash
# Causa: El usuario no es dueño del trade
# Solución: Usar un trade_id que pertenezca al canal del usuario autenticado
```

### Error: "No hay token guardado"
```bash
# Solución: Autenticarse primero con --save
python get_cognito_token.py -u tu@email.com -p TuPassword123! --save
```

## 📊 Estados de Respuesta

| Código | Significado | Acción |
|--------|-------------|--------|
| 200 | Trade cerrado exitosamente | ✅ |
| 400 | Trade ya cerrado o status inválido | Verificar status_id |
| 401 | No autenticado | Obtener token válido |
| 403 | No eres dueño del trade | Usar trade propio |
| 404 | Trade no encontrado | Verificar trade_id |

## 🔍 Comandos Útiles

**Ver usuarios en Cognito:**
```bash
aws cognito-idp list-users --user-pool-id us-east-1_yQDvL33XE --profile safetrade
```

**Eliminar usuario de Cognito:**
```bash
aws cognito-idp admin-delete-user \
  --user-pool-id us-east-1_yQDvL33XE \
  --username tu@email.com \
  --profile safetrade
```

**Buscar trades activos en DB:**
```sql
SELECT t.trade_id, t.channel_id, c.trader_id, s.status_name, t.created_at
FROM trade t
LEFT JOIN channel c ON t.channel_id = c.channel_id
LEFT JOIN status s ON t.status_id = s.status_id
WHERE t.status_id = 1
ORDER BY t.created_at DESC
LIMIT 10;
```

## 📝 Notas

- Los tokens expiran en **1 hora** por defecto
- Las credenciales se guardan localmente en archivos JSON
- El script verifica automáticamente si el token ha expirado
- Puedes tener múltiples usuarios, pero solo uno activo a la vez
- Para cambiar de usuario, simplemente ejecuta `get_cognito_token.py` con diferentes credenciales y `--save`
