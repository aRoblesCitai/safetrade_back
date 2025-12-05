# Live-Rates WebSocket - Mapeo de Símbolos

**Fecha de Mapeo:** 5 de diciembre de 2025  
**Total de Instrumentos:** 228  
**Fuente:** WebSocket de Live-Rates (evento `rates`)

## Formato de Datos

Cada tick llega con la siguiente estructura:
```json
{
  "currency": "EURUSD",
  "bid": 1.05234,
  "ask": 1.05236,
  "high": 1.05890,
  "low": 1.04123,
  "open": 1.04567,
  "close": 1.05234,
  "timestamp": 1764949393460
}
```

**Campo clave:** `currency` - Este es el símbolo que debes usar para normalizar y mapear a tu base de datos.

## Categorías de Instrumentos

### Forex (Pares de Divisas)
Los pares forex vienen en formato: `XXXYYY` (sin slash)
- EURUSD, GBPUSD, USDJPY, AUDUSD, USDCAD, USDCHF, NZDUSD
- EURJPY, EURGBP, EURCAD, EURAUD, EURNZD, EURCHF
- GBPJPY, GBPCAD, GBPAUD, GBPNZD, GBPCHF, GBPSGD
- AUDJPY, CADJPY, CHFJPY, NZDJPY
- AUDCAD, AUDNZD, AUDCHF
- CADCHF, NZDCAD, NZDCHF
- EURPLN, EURHUF, TRYJPY, USDTRY, USDHKD, CHFHUF

### Criptomonedas
Formato: `CRYPTOUSD` o `CRYPTO`
- BTCUSD, BTCJPY, ETHUSD, ETH
- DOGEUSD, NEOUSD, EOSUSD, MIOTAUSD

### Índices
Formato variado, a veces con prefijo `_` o sin él
- US_30, US_2000, US_TECH100
- EUROPE_50, GERMANY_40, FRANCE_40, UK_100, SPAIN_35
- JPN225, CHINA_A50, INDIA_50, SINGAPORE_BLUE_CHIP
- WALL_STREET, EUROPE_50, EMBasket (Emerging Markets)
- VOLX (Volatility Index)

### Acciones (Stocks)
**Formato con sufijo de país:**
- `.us` - Estados Unidos (AAPL.us, TSLA.us, AMZN.us, GOOG.us, MSFT.us, etc.)
- `.uk` - Reino Unido (BARC.uk, BATS.uk, HSBA.uk, GLEN.uk, etc.)
- `.de` - Alemania (ADS.de, ALV.de, DBK.de, SAP.de, LHA.de, etc.)
- `.fr` - Francia (BNP.fr, SAN.fr, etc.)

**Formato con prefijo `#`:**
- #TESLA, #GOOGLE, #AMAZON, #APPLE, #MICROSOFT
- #ALIBABA, #NIKE, #GM, #GE, #BOA (Bank of America)
- #COCA-COLA, #MCDONALDS, #PG (Procter & Gamble)
- #BERKSHIRE, #MASTERCARD, #UBER
- #TEVA, #SNAPCHAT, #XLE, #EEM, #EWZ

**Formato con prefijo `_`:**
- _DEUTSCHE_B (Deutsche Bank)
- _TOTAL (Total Energies)
- _ACA.FR (Credit Agricole)
- _SIEMENS, _TESCO.UK, _RIO.UK (Rio Tinto)
- _VK.FR, _BMW.DE, _RWE.DE

### Materias Primas (Commodities)
**Metales:**
- GOLD, SILVER, COPPER, PLATINUM, PALLADIUM

**Energía:**
- OIL_US, OIL_UK, NATURAL_GAS, GASOLINE

**Agrícolas:**
- CORN, CORNF (Corn Futures)
- WHEAT, WHEATF (Wheat Futures)
- SOYBEAN
- COFFEE_C, COCOA, COTTON#2, SUGAR#11

### Bonos
- US_BOND, JAPAN_BOND

## Top 20 Instrumentos Más Activos (por cantidad de ticks)

1. **GOLD** - 120 ticks
2. **SILVER** - 119 ticks
3. **US_TECH100** - 117 ticks
4. **BTCJPY** - 115 ticks
5. **BTCUSD** - 114 ticks
6. **EURCAD** - 105 ticks
7. **#TESLA** - 105 ticks
8. **EURNZD** - 103 ticks
9. **US_2000** - 101 ticks
10. **GBPCAD** - 100 ticks
11. **GBPAUD** - 99 ticks
12. **US_30** - 98 ticks
13. **CHFJPY** - 95 ticks
14. **ETHUSD** - 95 ticks
15. **#GOOGLE** - 95 ticks
16. **GBPNZD** - 95 ticks
17. **GBPJPY** - 94 ticks
18. **ETH** - 92 ticks
19. **EURAUD** - 88 ticks
20. **NZDJPY** - 84 ticks

## Observaciones Importantes

### 1. Duplicados de Criptomonedas
Live-Rates envía **dos símbolos diferentes** para Ethereum:
- `ETHUSD` (95 ticks) - Con sufijo USD
- `ETH` (92 ticks) - Sin sufijo

Esto puede generar confusión en tu mapeo. **Recomendación:** normalizar ambos al mismo `asset_id`.

### 2. Formato de Acciones Inconsistente
Las acciones tienen **tres formatos diferentes**:
- Con sufijo de país: `AAPL.us`
- Con prefijo hash: `#APPLE`
- Con prefijo underscore: `_BMW.DE`

**Ejemplo:** Deutsche Bank puede aparecer como:
- `DBK.de` (formato con país)
- `_DEUTSCHE_B` (formato con underscore)

### 3. Símbolos Especiales
Algunos símbolos tienen caracteres especiales que pueden causar problemas:
- `COTTON#2` (con hash en el nombre)
- `SUGAR#11` (con hash en el nombre)
- `#AT&T` (con ampersand)

### 4. Caso de ETH en tu Sistema
Basado en logs anteriores:
- Live-Rates envía: `ETHUSD` → tu ingestor mapea a `asset_id=404`
- También envía: `ETH` → tu ingestor mapea a `asset_id=392`

**Tu base de datos tiene:**
- `asset_id=392` - `ETH`
- `asset_id=404` - `ETHUSD`
- `asset_id=410` - `ETH_USD` (no usado por Live-Rates)

## Lista Completa de Símbolos (228 total)

Ordenados alfabéticamente:

```
#ALIBABA, #AMAZON, #APPLE, #AT&T, #BERKSHIRE, #BOA, #COCA-COLA, #EEM, #EWZ
#GE, #GM, #GOOGLE, #MASTERCARD, #MCDONALDS, #MICROSOFT, #NIKE, #PG
#SNAPCHAT, #TEVA, #TESLA, #UBER, #XLE

_ACA.FR, _BMW.DE, _DEUTSCHE_B, _RIO.UK, _RWE.DE, _SIEMENS, _TESCO.UK
_TOTAL, _VK.FR

AAPL.us, ADS.de, ALV.de, AMZN.us, AUD.SA, AUDCAD, AUDCHF, AUDJPY, AUDNZD
AUDUSD, BABA.us, BAC.us, BARC.uk, BATS.uk, BNP.fr, BTCJPY, BTCUSD, BYND.us

CADCHF, CADJPY, CHFHUF, CHFJPY, CHINA_A50, COCOA, COFFEE_C, COPPER, CORN
CORNF, COTTON#2

DBK.de, DIS.us, DOGEUSD, EMBasket, EOSUSD, ETH, ETHUSD, EURAUD, EURCAD
EURCHF, EURGBP, EURHUF, EURJPY, EURNZD, EURPLN, EURUSD, EUROPE_50, FRANCE_40

GASOLINE, GBPAUD, GBPCAD, GBPCHF, GBPJPY, GBPNZD, GBPSGD, GBPUSD, GERMANY_40
GLEN.uk, GOOG.us, GOLD, HSBA.uk, INDIA_50, INTC.us, JAPAN_BOND, JD.us
JPN225, JPM.us, LHA.de

MIOTAUSD, MSFT.us, NATURAL_GAS, NEOUSD, NFLX.us, NZDCAD, NZDCHF, NZDJPY
NZDUSD, NVDA.us, OIL_UK, OIL_US, PALLADIUM, PFE.us, PLATINUM, SAN.fr
SAP.de, SILVER, SINGAPORE_BLUE_CHIP, SOYBEAN, SPAIN_35, SUGAR#11, T.us

TRYJPY, TSLA.us, UBER.us, UK_100, US_2000, US_30, US_BOND, US_TECH100
USDCAD, USDCHF, USDHKD, USDJPY, USDTRY, VOLX, WALL_STREET, WHEAT, WHEATF
XOM.us, ZM.us
```

## Recomendaciones para tu Sistema

### 1. Normalización de Símbolos
Tu función `normalize_symbol()` actual:
```python
def normalize_symbol(symbol: str) -> str:
    return symbol.replace('/', '').replace('-', '').upper()
```

**Esto funciona bien** porque Live-Rates ya envía símbolos sin slash (`EURUSD` no `EUR/USD`).

### 2. Mapeo de Duplicados
Considera crear alias en tu tabla `asset`:
```sql
-- Ejemplo: Mapear ambas variantes de ETH al mismo ID
INSERT INTO asset_alias (asset_id, alias_symbol) VALUES
(404, 'ETH'),      -- ETH y ETHUSD apuntan al mismo asset
(404, 'ETHUSD');
```

### 3. Actualización de Asset Table
Deberías poblar tu tabla `asset` con estos 228 símbolos. Usa el script:
```bash
python etl/populate_assets_from_live_rates.py
```

### 4. Categorización
Considera agregar una columna `category` a tu tabla `asset`:
- `forex`, `crypto`, `stock`, `index`, `commodity`, `bond`

Esto facilitará filtrar instrumentos en el frontend.

## Archivo JSON Completo

Los datos completos están en: `instruments_price_map.json`

Cada entrada contiene:
- `symbol`: Nombre del símbolo tal como lo envía Live-Rates
- `price_count`: Cantidad de ticks recibidos en 60 segundos
- `sample_prices`: Array con las primeras 2 muestras de precio

**Usa este archivo para validar tu mapeo de `asset_id`.**
