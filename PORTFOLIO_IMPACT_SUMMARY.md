# Portfolio Impact - Resumen de Implementación

**Fecha:** 18 de diciembre de 2025  
**Funcionalidad:** Impacto Real en Portafolio (portfolio_impact)  
**Modelo de Riesgo:** Isolated Margin (Margen Aislado)

---

## ✅ Implementación Completa

### 📊 Archivos Creados

1. **`sql/add_portfolio_impact.sql`**
   - Migración de base de datos
   - Añade columna `portfolio_impact NUMERIC(9,4)` a tabla `trade`

2. **`src/utils.py`** (función añadida)
   - `compute_portfolio_impact(stake_percent, pnl_percent, status_id, stop_loss_hit)`
   - Implementa las 3 reglas de negocio:
     * Trade Ganador: `impact = stake% × (pnl% / 100)`
     * Trade Perdedor (SL): `impact = -stake%` (pérdida total)
     * Trade Cerrado: `impact = stake% × (pnl% / 100)`

3. **`test_portfolio_impact.py`**
   - Suite de tests unitarios (7 escenarios)
   - Ejemplos prácticos de uso
   - ✅ **Todos los tests pasan correctamente**

4. **`docs/PORTFOLIO_IMPACT.md`**
   - Documentación técnica completa
   - Reglas de negocio
   - Ejemplos de queries SQL
   - Guía de deployment

---

## 🔧 Archivos Modificados

1. **`src/routes/trades.py`**
   - Importa `compute_portfolio_impact`
   - Endpoint `PATCH /trade/{id}/close`:
     * Calcula `portfolio_impact` al cerrar trade manualmente
     * Persiste en BD junto con `pnl_percent`
     * Retorna en response `close_info.portfolio_impact`

2. **`src/qualification/consumer/handler.py`**
   - Importa `compute_portfolio_impact`
   - Función `handle_sl_hit()`:
     * Calcula `portfolio_impact` con regla de pérdida total
     * Persiste en UPDATE automático
   - Función `handle_tp_reached()` (indirecta):
     * Usa lógica de ganador proporcional

3. **`qualify_past_trades.py`**
   - Añade función `compute_portfolio_impact()`
   - Actualiza SELECT para incluir `stake`
   - Calcula y persiste `portfolio_impact` al calificar trades

---

## 📐 Reglas de Negocio Implementadas

### 1. Trade Ganador (Take Profit)
```python
impact = stake_percent * (pnl_percent / 100)
```
**Ejemplo:** 20% stake, +50% ROI → **+10% portfolio impact**

### 2. Trade Perdedor (Stop Loss)
```python
impact = -stake_percent  # Pérdida total
```
**Ejemplo:** 20% stake, SL hit → **-20% portfolio impact**  
⚠️ **Regla Especial:** No importa cuánto cayó el activo, asumimos liquidación total del stake.

### 3. Trade Cerrado Manualmente
```python
impact = stake_percent * (pnl_percent / 100)
```
**Ejemplo:** 15% stake, +5.5% ROI → **+0.825% portfolio impact**

### 4. Trade Activo
```python
impact = None  # No aplica hasta el cierre
```

---

## 🧪 Testing (7 Escenarios Validados)

```bash
python test_portfolio_impact.py
```

### Resultados
- ✅ Test 1: Trade Ganador (TP) → `10.0000%`
- ✅ Test 2: Stop Loss Hit → `-20.0000%` (pérdida total)
- ✅ Test 3: Cierre Manual → `0.8250%`
- ✅ Test 4: Trade Activo → `None`
- ✅ Test 5: SL con caída 80% → `-25.0000%` (ignora magnitud)
- ✅ Test 6: Ganancia pequeña → `0.2300%`
- ✅ Test 7: Pérdida pequeña → `-1.0500%`

**Status:** ✅ Todos los tests pasan correctamente

---

## 🚀 Deployment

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

### 3. Calificar Trades Pasados (Opcional)
```bash
# Simular primero
python qualify_past_trades.py --dry-run --trader-id 2 --limit 10

# Aplicar cambios
python qualify_past_trades.py --trader-id 2 --limit 10
```

---

## 📈 Ejemplo Práctico

### Trader con 3 Trades

**Portafolio Inicial:** $10,000

| Trade | Stake | Resultado | PnL% | Impact | Portafolio |
|-------|-------|-----------|------|--------|------------|
| 1 | 10% | TP alcanzado | +20% | +2.0% | $10,200 |
| 2 | 15% | TP alcanzado | +10% | +1.5% | $10,353 |
| 3 | 20% | SL hit | -50% | **-20%** | $8,282 |

**Impacto Total:** -16.5%  
**Portafolio Final:** $8,350

⚠️ **Nota:** Trade 3 tocó SL, pérdida total del 20% asignado (no importa que cayó 50%).

---

## 🔍 Verificación

### Query: Trades con Portfolio Impact
```sql
SELECT 
    t.trade_id,
    t.stake,
    t.pnl_percent,
    t.portfolio_impact,
    s.status_name,
    u.nickname
FROM trade t
LEFT JOIN status s ON t.status_id = s.status_id
LEFT JOIN channel ch ON t.channel_id = ch.channel_id
LEFT JOIN trader tr ON ch.trader_id = tr.trader_id
LEFT JOIN "user" u ON tr.user_id = u.user_id
WHERE t.portfolio_impact IS NOT NULL
ORDER BY t.updated_at DESC
LIMIT 20;
```

### Query: Impacto Total por Trader
```sql
SELECT 
    u.nickname,
    COUNT(*) as trades,
    SUM(t.portfolio_impact) as total_impact,
    AVG(t.portfolio_impact) as avg_impact
FROM trade t
LEFT JOIN channel ch ON t.channel_id = ch.channel_id
LEFT JOIN trader tr ON ch.trader_id = tr.trader_id
LEFT JOIN "user" u ON tr.user_id = u.user_id
WHERE t.portfolio_impact IS NOT NULL
GROUP BY u.nickname
ORDER BY total_impact DESC;
```

---

## 📚 Documentación

- **Técnica Completa:** `docs/PORTFOLIO_IMPACT.md`
- **Tests:** `test_portfolio_impact.py`
- **Migración SQL:** `sql/add_portfolio_impact.sql`

---

## ✅ Checklist de Implementación

- [x] Migración SQL creada (`add_portfolio_impact.sql`)
- [x] Función de cálculo implementada (`utils.compute_portfolio_impact()`)
- [x] Integrado en cierre manual (`PATCH /trade/{id}/close`)
- [x] Integrado en cierre automático SL/TP (`QualificationConsumer`)
- [x] Script de calificación actualizado (`qualify_past_trades.py`)
- [x] Suite de tests completa (`test_portfolio_impact.py`)
- [x] Documentación técnica (`docs/PORTFOLIO_IMPACT.md`)
- [x] Tests ejecutados exitosamente (7/7 ✅)

---

## 🎯 Status: READY FOR DEPLOYMENT

La funcionalidad está **100% implementada y testeada**, lista para deployment a producción.

**Próximos pasos:**
1. Aplicar migración SQL en base de datos
2. Deployar código actualizado con SAM
3. Opcional: Calificar trades históricos con `qualify_past_trades.py`
4. Verificar en producción con queries SQL

---

**Implementado por:** AI Agent  
**Fecha:** 18 de diciembre de 2025  
**Modelo:** Isolated Margin (Margen Aislado)
