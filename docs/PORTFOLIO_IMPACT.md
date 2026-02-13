# Portfolio Impact - Documentación Técnica

## Resumen Ejecutivo

Se implementó la funcionalidad **"Impacto Real en Portafolio"** (portfolio_impact) para SafeTrade, que calcula cuánto crece o decrece la cuenta total del trader basándose en el resultado de cada trade y el porcentaje del portafolio asignado (Stake).

**Modelo de Riesgo:** Isolated Margin (Margen Aislado) - Agresivo

---

## Lógica de Negocio (CRÍTICO)

### Reglas de Cálculo

#### 1. Trade Ganador (Take Profit alcanzado)
```
Portfolio Impact = Stake% × (ROI% / 100)
```

**Ejemplo:**
- Stake asignado: 20% del portafolio
- ROI del trade: +50%
- **Impact:** 20 × (50 / 100) = **+10%** (la cartera total crece 10%)

#### 2. Trade Perdedor (Stop Loss hit)
```
Portfolio Impact = -Stake%
```

**Ejemplo:**
- Stake asignado: 20% del portafolio
- Stop Loss tocado (sin importar cuánto cayó el activo)
- **Impact:** **-20%** (la cartera total decrece 20%)

**⚠️ Regla Especial:** Se asume **pérdida total** del stake asignado cuando toca Stop Loss, simulando liquidación de la posición.

#### 3. Trade Cerrado Manualmente
```
Portfolio Impact = Stake% × (PnL% / 100)
```

**Ejemplo:**
- Stake asignado: 15% del portafolio
- PnL real al cierre: +5.5%
- **Impact:** 15 × (5.5 / 100) = **+0.825%**

#### 4. Trade Activo/Pendiente
```
Portfolio Impact = None (no aplica hasta que se cierre)
```

---

## Implementación Técnica

### 1. Base de Datos

**Archivo:** `sql/add_portfolio_impact.sql`

```sql
ALTER TABLE public.trade
ADD COLUMN IF NOT EXISTS portfolio_impact NUMERIC(9, 4) NULL;
```

**Aplicar migración:**
```bash
psql -h safetrade-db.c43gy0gwqdcl.us-east-1.rds.amazonaws.com \
     -p 5432 -U postgres -d db \
     -f sql/add_portfolio_impact.sql
```

### 2. Función de Cálculo

**Archivo:** `src/utils.py`

**Función:** `compute_portfolio_impact(stake_percent, pnl_percent, status_id, stop_loss_hit)`

**Parámetros:**
- `stake_percent` (int|float|Decimal): Porcentaje del portafolio (1-100)
- `pnl_percent` (Decimal|float): Porcentaje de ganancia/pérdida
- `status_id` (int): Status del trade (1=Win, 2=Loss, 4=Active, 5=Closed)
- `stop_loss_hit` (bool): Si True, fuerza pérdida total del stake

**Retorno:** `Decimal` o `None`

**Uso:**
```python
from utils import compute_portfolio_impact

# Trade ganador
impact = compute_portfolio_impact(
    stake_percent=20,
    pnl_percent=Decimal('50'),
    status_id=1,
    stop_loss_hit=False
)
# Resultado: Decimal('10.0000')

# Stop Loss
impact = compute_portfolio_impact(
    stake_percent=20,
    pnl_percent=Decimal('-30'),  # Ignorado en SL
    status_id=2,
    stop_loss_hit=True
)
# Resultado: Decimal('-20.0000')
```

### 3. Integración en Endpoints

#### Cierre Manual de Trade
**Archivo:** `src/routes/trades.py`  
**Endpoint:** `PATCH /trade/{id}/close`

```python
# Calcular portfolio impact
portfolio_impact = compute_portfolio_impact(
    stake_percent=stake_percent,
    pnl_percent=pnl_percent,
    status_id=5,  # CLOSED
    stop_loss_hit=False
)

# Persistir en BD
UPDATE trade
SET status_id = %s,
    pnl_percent = %s,
    portfolio_impact = %s,
    updated_at = NOW()
WHERE trade_id = %s
```

**Respuesta:**
```json
{
  "trade_id": 89,
  "status_id": 5,
  "pnl_percent": "5.5000",
  "portfolio_impact": "0.8250",
  "close_info": {
    "closed_manually": true,
    "portfolio_impact": "0.8250"
  }
}
```

#### Cierre Automático (SQ/TP via Lambda)
**Archivo:** `src/qualification/consumer/handler.py`  
**Función:** `handle_sl_hit()`, `handle_tp_reached()`

```python
# Calcular impact basado en resultado
portfolio_impact = compute_portfolio_impact(
    stake_percent=stake,
    pnl_percent=pnl_percent,
    status_id=new_status,
    stop_loss_hit=(new_status == STATUS_LOSS)
)

# Actualizar trade
UPDATE trade 
SET status_id = %s,
    pnl_percent = %s,
    portfolio_impact = %s,
    qualified_at = COALESCE(qualified_at, NOW())
WHERE trade_id = %s
```

---

## Testing

### Script de Prueba Automático

**Archivo:** `test_portfolio_impact.py`

```bash
# Ejecutar tests unitarios
python test_portfolio_impact.py
```

**Escenarios de prueba:**
- ✅ Trade ganador: 20% stake, +50% ROI → +10% impact
- ✅ Trade perdedor (SL): 20% stake → -20% impact
- ✅ Trade cerrado manual: 15% stake, +5.5% ROI → +0.825% impact
- ✅ Trade activo: None (no aplica)
- ✅ Múltiples pérdidas con SL (diferentes magnitudes)

### Script de Calificación de Trades Pasados

**Archivo:** `qualify_past_trades.py`

```bash
# Calificar trades pasados con portfolio_impact
python qualify_past_trades.py --trader-id 2 --limit 10

# Modo simulación (dry-run)
python qualify_past_trades.py --dry-run --trader-id 2
```

**Actualización automática:**
- Calcula PnL% realista (70% ganan, 30% pierden)
- Calcula portfolio_impact correspondiente
- Persiste ambos valores en la BD

---

## Ejemplos de Uso

### Escenario 1: Trader Agresivo
```
Stake: 30% del portafolio
Bitcoin sube 40% → TP alcanzado
Portfolio Impact: 30 × (40/100) = +12%

Portafolio antes: $10,000
Portafolio después: $11,200
```

### Escenario 2: Stop Loss (Pérdida Total)
```
Stake: 15% del portafolio
Toca Stop Loss (activo cayó 50%)
Portfolio Impact: -15% (pérdida total del stake)

Portafolio antes: $10,000
Portafolio después: $8,500

⚠️ No importa que el activo haya caído 50%,
   asumimos liquidación total del 15% asignado.
```

### Escenario 3: Múltiples Trades
```
Trade 1: 10% stake, +20% ROI → +2.0% impact
Trade 2: 15% stake, +10% ROI → +1.5% impact
Trade 3: 20% stake, SL hit   → -20.0% impact

Impacto Total: -16.5%

Portafolio inicial: $10,000
Portafolio final: $8,350
```

---

## Flujo de Datos

### 1. Creación de Trade
```
POST /trade
├─ Campos requeridos: stake (1-100)
└─ portfolio_impact: NULL (aún no cerrado)
```

### 2. Trade Activo
```
Status: 4 (ACTIVE)
portfolio_impact: NULL
```

### 3. Cierre de Trade

#### A. Cierre Manual
```
PATCH /trade/{id}/close
├─ Calcula pnl_percent basado en close_price
├─ Calcula portfolio_impact = stake × (pnl/100)
└─ UPDATE trade SET status_id=5, portfolio_impact=...
```

#### B. Take Profit Alcanzado
```
Lambda QualificationConsumer
├─ Event: TP_REACHED
├─ Calcula pnl_percent real
├─ Calcula portfolio_impact = stake × (pnl/100)
└─ UPDATE trade SET status_id=1, portfolio_impact=...
```

#### C. Stop Loss Hit
```
Lambda QualificationConsumer
├─ Event: SL_HIT
├─ portfolio_impact = -stake (pérdida total)
└─ UPDATE trade SET status_id=2, portfolio_impact=...
```

### 4. Respuesta al Cliente
```json
{
  "trade_id": 89,
  "stake": 20,
  "pnl_percent": "50.00",
  "portfolio_impact": "10.0000",
  "status_id": 1,
  "status_name": "WIN"
}
```

---

## Status IDs

| status_id | Nombre | portfolio_impact |
|-----------|--------|------------------|
| 1 | WIN | `stake × (pnl / 100)` |
| 2 | LOSS | `-stake` (pérdida total) |
| 3 | IN_PROGRESS | `NULL` |
| 4 | ACTIVE | `NULL` |
| 5 | CLOSED | `stake × (pnl / 100)` |

---

## Validaciones y Edge Cases

### Validaciones
- ✅ `stake_percent` no puede ser NULL o 0
- ✅ `pnl_percent` puede ser NULL para trades activos
- ✅ `status_id` determina si aplica el cálculo
- ✅ Precisión: NUMERIC(9,4) → hasta ±99999.9999%

### Edge Cases Manejados
- Trade activo → `portfolio_impact = NULL`
- Stake = 0 → `portfolio_impact = NULL`
- PnL = None en trade cerrado → `portfolio_impact = NULL`
- Stop Loss con cualquier magnitud de caída → `-stake%` (regla fija)

---

## Deployment

### 1. Aplicar Migración SQL
```bash
psql -h safetrade-db.c43gy0gwqdcl.us-east-1.rds.amazonaws.com \
     -p 5432 -U postgres -d db \
     -f sql/add_portfolio_impact.sql
```

### 2. Build y Deploy Lambda
```powershell
Remove-Item -Recurse -Force .aws-sam\build -ErrorAction SilentlyContinue
sam build --parallel
sam deploy --config-file samconfig.toml --config-env default --profile safetrade --no-confirm-changeset
```

### 3. Verificar Deployment
```bash
# Ver logs de CrudFunction
aws logs tail /aws/lambda/safetrade-CrudFunction-6Wn0KFhJMPzV --since 5m --profile safetrade --follow

# Ver logs de QualificationConsumer
aws logs tail /aws/lambda/safetrade-QualificationConsumer --since 5m --profile safetrade --follow
```

### 4. Calificar Trades Pasados (Opcional)
```bash
# Simular primero
python qualify_past_trades.py --dry-run --limit 10

# Aplicar cambios
python qualify_past_trades.py --limit 10
```

---

## Queries Útiles

### Ver trades con portfolio_impact
```sql
SELECT 
    t.trade_id,
    t.stake,
    t.pnl_percent,
    t.portfolio_impact,
    s.status_name,
    u.nickname as trader
FROM trade t
LEFT JOIN status s ON t.status_id = s.status_id
LEFT JOIN channel ch ON t.channel_id = ch.channel_id
LEFT JOIN trader tr ON ch.trader_id = tr.trader_id
LEFT JOIN "user" u ON tr.user_id = u.user_id
WHERE t.portfolio_impact IS NOT NULL
ORDER BY t.updated_at DESC
LIMIT 20;
```

### Sumar impacto total por trader
```sql
SELECT 
    u.nickname,
    COUNT(*) as total_trades,
    SUM(t.portfolio_impact) as cumulative_impact,
    AVG(t.portfolio_impact) as avg_impact
FROM trade t
LEFT JOIN channel ch ON t.channel_id = ch.channel_id
LEFT JOIN trader tr ON ch.trader_id = tr.trader_id
LEFT JOIN "user" u ON tr.user_id = u.user_id
WHERE t.portfolio_impact IS NOT NULL
GROUP BY u.nickname
ORDER BY cumulative_impact DESC;
```

---

## Changelog

### 2025-12-18
- ✅ Creada migración SQL `add_portfolio_impact.sql`
- ✅ Implementada función `compute_portfolio_impact()` en `utils.py`
- ✅ Integrado en `PATCH /trade/{id}/close` (cierre manual)
- ✅ Integrado en `QualificationConsumer` (SL/TP automático)
- ✅ Actualizado script `qualify_past_trades.py`
- ✅ Creado script de testing `test_portfolio_impact.py`
- ✅ Documentación completa

---

## Referencias

**Archivos modificados:**
- `sql/add_portfolio_impact.sql` (nuevo)
- `src/utils.py` (función añadida)
- `src/routes/trades.py` (integración close_trade)
- `src/qualification/consumer/handler.py` (integración SL/TP)
- `qualify_past_trades.py` (actualizado)
- `test_portfolio_impact.py` (nuevo)
- `docs/PORTFOLIO_IMPACT.md` (este archivo)

**Contacto:** Implementación completa por AI Agent  
**Fecha:** 18 de diciembre de 2025
