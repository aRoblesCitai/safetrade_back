# Live-Rates.com - Investigación de Endpoints

## 📊 Resumen del Servicio

**Live-Rates.com** proporciona datos de Forex en tiempo real con 150+ instrumentos (Forex, Commodities, Stocks, Indexes).

---

## 🔌 Tipos de API Disponibles

### 1. REST API (Delayed - Free)
- **URL:** `https://www.live-rates.com/rates`
- **Formato:** JSON o XML
- **Actualización:** Cada segundo
- **Limitación:** Máximo 2 requests por hora (gratis)
- **Uso:** Datos con delay (no real-time puro)

### 2. REST API (Real-time - Pago)
- **URL Base:** `https://www.live-rates.com/api/`
- **Requiere:** API Key (suscripción de pago)
- **Precio:** Desde €20/mes (3 años) hasta €50/mes (1 mes)

### 3. Streaming API (WebSocket - Pago)
- **URL:** `wss://wss.live-rates.com/`
- **Tecnología:** Socket.IO
- **Ventaja:** Push automático, no necesitas hacer polling
- **Trial:** 2 minutos gratis con key `'trial'`

---

## 📋 Endpoints REST API Disponibles

### **A. Listar Todos los Instrumentos Disponibles**
```
GET https://www.live-rates.com/api/rates?key={YOUR_KEY}
```

**Respuesta:**
```json
[
  {
    "currency": "eur_usd",
    "updated": "1491871388834"
  },
  {
    "currency": "eur_gbp",
    "updated": "1491871388834"
  },
  {
    "currency": "btcusd",
    "updated": "1491871388834"
  }
  // ... más instrumentos
]
```

**Campos:**
- `currency`: Nombre del instrumento (EURUSD, BTCUSD, etc.)
- `updated`: Timestamp de última actualización

---

### **B. Obtener Precio de Instrumentos Específicos**
```
GET https://www.live-rates.com/api/price?key={YOUR_KEY}&rate={SYMBOLS}
```

**Ejemplo:**
```
GET https://www.live-rates.com/api/price?key=12345&rate=eur_usd,eur_gbp,btcusd
```

**Respuesta:**
```json
[
  {
    "currency": "eur_usd",
    "rate": "1.05956",
    "timestamp": "1491871388834"
  },
  {
    "currency": "eur_gbp",
    "rate": "0.90271",
    "timestamp": "1491871388834"
  },
  {
    "currency": "btcusd",
    "rate": "89023.95",
    "timestamp": "1491871388834"
  }
]
```

**Campos:**
- `currency`: Símbolo del instrumento
- `rate`: Precio actual
- `timestamp`: Momento de la cotización

---

### **C. Obtener Todos los Rates (Gratis, con Delay)**
```
GET https://www.live-rates.com/rates
```

**Respuesta (JSON):**
```json
[
  {
    "currency": "USDCAD",
    "bid": "1.40599",
    "ask": "1.40617",
    "high": "1.40631",
    "low": "1.39845",
    "open": "1.3985",
    "close": "1.40599",
    "timestamp": "1763573700050"
  },
  {
    "currency": "EURGBP",
    "bid": "0.88259",
    "ask": "0.88271",
    "high": "0.88395",
    "low": "0.88072",
    "open": "0.88078",
    "close": "0.88259",
    "timestamp": "1763573697020"
  },
  {
    "currency": "BTCUSD",
    "bid": "89023.95",
    "ask": "89095.21",
    "high": "92909.64",
    "low": "88983.66",
    "open": "92877.38",
    "close": "89023.95",
    "timestamp": "1763573699112"
  }
]
```

**Campos OHLC:**
- `bid`: Precio de compra
- `ask`: Precio de venta
- `high`: Máximo del día
- `low`: Mínimo del día
- `open`: Precio de apertura
- `close`: Precio de cierre
- `timestamp`: Unix timestamp en milisegundos

---

## 🌐 Streaming API (WebSocket)

### **Conexión**
```python
import socketio

sio = socketio.Client(ssl_verify=False)

@sio.event
def connect():
    # Suscribirse a instrumentos específicos
    instruments = ['EURUSD', 'USDJPY', 'BTCUSD', 'ETHUSD']
    sio.emit('instruments', instruments)
    
    # Trial: 2 minutos gratis
    sio.emit('key', 'trial')
    # Producción: usar tu API key real
    # sio.emit('key', 'YOUR_API_KEY')

@sio.event
def rates(data):
    print(f"Rate update: {data}")

sio.connect('https://wss.live-rates.com/', transports=['websocket'])
sio.wait()
```

---

## 🎯 ¿Qué Endpoint Usar para Obtener la Lista de Assets?

### **Opción 1: REST API - Lista Completa (Recomendado para Setup)**
```python
import requests

# Gratis (con delay)
response = requests.get('https://www.live-rates.com/rates')
instruments = response.json()

# Extraer solo los nombres
asset_names = [item['currency'] for item in instruments]
print(f"Total instrumentos: {len(asset_names)}")
print(f"Ejemplos: {asset_names[:10]}")
```

**Ventaja:** Obtienes la lista completa de 150+ instrumentos disponibles
**Desventaja:** Datos con delay (actualiza cada segundo, pero no es push)

---

### **Opción 2: REST API con Key (Real-time)**
```python
import requests

API_KEY = 'tu_api_key_aqui'
response = requests.get(f'https://www.live-rates.com/api/rates?key={API_KEY}')
instruments = response.json()

# Estructura: [{"currency": "eur_usd", "updated": "timestamp"}, ...]
```

**Ventaja:** Datos real-time, sin delay
**Desventaja:** Requiere suscripción de pago

---

### **Opción 3: Hardcodear Lista Común (Para MVP)**
```python
# Instrumentos más comunes basados en la documentación
COMMON_INSTRUMENTS = [
    # Forex Majors
    'EURUSD', 'USDJPY', 'GBPUSD', 'USDCHF', 'USDCAD', 'AUDUSD', 'NZDUSD',
    'EURGBP', 'EURJPY', 'EURCHF',
    
    # Crypto
    'BTCUSD', 'ETHUSD', 'XRPUSD', 'LTCUSD',
    
    # Commodities
    'XAUUSD',  # Gold
    'XAGUSD',  # Silver
    'USOIL',   # Crude Oil
    
    # Indexes
    'SPX500', 'NAS100', 'US30'
]
```

**Ventaja:** No depende de API calls, rápido para MVP
**Desventaja:** Lista limitada, puede quedar desactualizada

---

## 💡 Recomendación para tu App

### **Fase 1: Setup Inicial (Poblar DB)**
Usa el endpoint gratis para obtener la lista completa:

```python
import requests
import psycopg2

# 1. Obtener lista de instrumentos
response = requests.get('https://www.live-rates.com/rates')
instruments = response.json()

# 2. Insertar en tu tabla `asset`
conn = psycopg2.connect(...)
cur = conn.cursor()

for item in instruments:
    cur.execute("""
        INSERT INTO asset (asset_name, asset_type_id)
        VALUES (%s, %s)
        ON CONFLICT (asset_name) DO NOTHING
    """, (item['currency'], 1))  # asset_type_id=1 para Forex/Crypto

conn.commit()
```

---

### **Fase 2: Real-time Updates (Para Trades)**
Usa Streaming API para obtener precios en tiempo real:

```python
import socketio

sio = socketio.Client()

@sio.event
def connect():
    # Obtener solo instrumentos que tus traders usan
    active_instruments = get_active_instruments_from_db()
    sio.emit('instruments', active_instruments)
    sio.emit('key', 'trial')  # Cambiar a API key en producción

@sio.event
def rates(data):
    # Actualizar precios en cache/Redis
    # O usar para mostrar en UI en tiempo real
    update_live_prices(data)

sio.connect('https://wss.live-rates.com/', transports=['websocket'])
```

---

## 📊 Comparación de Métodos

| Método | Endpoint | Costo | Actualización | Uso Recomendado |
|--------|----------|-------|---------------|-----------------|
| **REST Free** | `/rates` | Gratis | 1s delay | Setup inicial DB |
| **REST Paid** | `/api/rates?key=X` | €20-50/mes | Real-time | Polling manual |
| **WebSocket** | `wss://wss.live-rates.com` | €20-50/mes | Push real-time | Precios live en UI |

---

## 🚀 Plan de Implementación

### **Paso 1: Poblar Asset Table (Una vez)**
```python
# Script: populate_assets.py
import requests
from db import execute

response = requests.get('https://www.live-rates.com/rates')
instruments = response.json()

for item in instruments:
    asset_type = determine_asset_type(item['currency'])
    execute("""
        INSERT INTO asset (asset_name, asset_type_id)
        VALUES (%s, %s)
        ON CONFLICT (asset_name) DO NOTHING
    """, (item['currency'], asset_type))
```

### **Paso 2: Endpoint para Listar Assets**
```python
# En src/app.py
@route("GET", r"/assets")
def list_assets(event, qs, params):
    """Get all available trading assets."""
    asset_type = qs.get("asset_type_id")
    
    if asset_type:
        rows = fetch_all(
            "SELECT * FROM asset WHERE asset_type_id = %s ORDER BY asset_name",
            (int(asset_type),)
        )
    else:
        rows = fetch_all("SELECT * FROM asset ORDER BY asset_name")
    
    return resp(200, {"items": rows})
```

### **Paso 3: Integrar WebSocket (Opcional - Para Live Prices)**
```python
# Servicio separado o Lambda background
# Actualiza Redis/DynamoDB con precios actuales
# El frontend puede consultar estos precios cached
```

---

## ✅ Resumen Ejecutivo

**Para obtener la lista de assets disponibles:**

1. **Método Simple (Gratis):** 
   - `GET https://www.live-rates.com/rates`
   - Devuelve 150+ instrumentos con OHLC data
   - Úsalo para poblar tu tabla `asset` una vez

2. **Método Pro (Pago):**
   - `GET https://www.live-rates.com/api/rates?key=YOUR_KEY`
   - Mismo contenido, pero real-time sin delay

3. **Para tu DB:**
   - Crea un script que llame al endpoint gratis
   - Parse el JSON
   - INSERT INTO asset (asset_name, asset_type_id)
   - Ejecutar una sola vez o diariamente para updates

**Siguiente paso:** ¿Quieres que cree el script de population de assets o prefieres enfocarnos en otra parte?
