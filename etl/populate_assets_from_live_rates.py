"""
Genera SQL para poblar la tabla asset basándose ÚNICAMENTE 
en los instrumentos que Live-Rates envía por WebSocket.

Este script reemplaza la lógica anterior que usaba el endpoint HTTP.
Ahora solo poblamos con los 227 instrumentos activos del WebSocket.
"""

import json
import os

# Cargar instrumentos del WebSocket
script_dir = os.path.dirname(os.path.abspath(__file__))
json_path = os.path.join(script_dir, '..', 'instruments_price_map.json')

with open(json_path, 'r', encoding='utf-8') as f:
    instruments = json.load(f)

# Normalizar y categorizar
categorized = {
    'forex': [],
    'crypto': [],
    'stock': [],
    'index': [],
    'commodity': [],
    'bond': []
}

def generate_display_name(symbol):
    """
    Genera nombre estilizado para mostrar en el frontend.
    
    Ejemplos:
        EURUSD -> EUR/USD
        BTCUSD -> BTC/USD
        GBPJPY -> GBP/JPY
        #TESLA -> Tesla
        AAPL.us -> Apple Inc
        _BMW.DE -> BMW
        GOLD -> Gold
        US_TECH100 -> US Tech 100
    """
    # Metales preciosos (PRIMERO antes de regla de 6 letras)
    if symbol.startswith('XAU'):
        return f"Gold/{symbol[3:]}"
    if symbol.startswith('XAG'):
        return f"Silver/{symbol[3:]}"
    
    # Pares forex (6 letras, sin símbolos especiales)
    if len(symbol) == 6 and symbol.isalpha() and any(curr in symbol for curr in ['USD', 'EUR', 'GBP', 'JPY', 'AUD', 'CAD', 'CHF', 'NZD']):
        return f"{symbol[:3]}/{symbol[3:]}"
    
    # Crypto con USD
    if symbol.endswith('USD') and len(symbol) > 3 and any(crypto in symbol for crypto in ['BTC', 'ETH', 'DOGE', 'NEO', 'XRP', 'LTC', 'BCH', 'DASH', 'XLM', 'EOS', 'MIOTA']):
        return f"{symbol[:-3]}/USD"
    
    # Crypto con JPY o EUR
    if symbol.endswith('JPY') and 'BTC' in symbol:
        return f"{symbol[:-3]}/JPY"
    if symbol.endswith('EUR') and 'BTC' in symbol:
        return f"{symbol[:-3]}/EUR"
    
    # Acciones con #
    if symbol.startswith('#'):
        name = symbol[1:].replace('_', ' ').title()
        return name
    
    # Acciones con _
    if symbol.startswith('_'):
        name = symbol[1:]
        if '.' in name:
            name = name.split('.')[0]
        name = name.replace('_', ' ').title()
        return name
    
    # Acciones con extensión (.us, .de, .uk, .fr)
    if '.' in symbol:
        parts = symbol.split('.')
        return parts[0].upper()
    
    # Índices y otros
    display = symbol.replace('_', ' ').title()
    
    # Casos especiales
    replacements = {
        'Us Tech100': 'US Tech 100',
        'Us 30': 'US 30',
        'Us 2000': 'US 2000',
        'Uk 100': 'UK 100',
        'Natural Gas': 'Natural Gas',
        'Crude Oil': 'Crude Oil',
        'Btc': 'Bitcoin',
        'Eth': 'Ethereum',
    }
    
    for old, new in replacements.items():
        if display == old:
            return new
    
    return display

# Deduplicar: solo eliminar duplicados reales (ETH vs ETHUSD, XRP vs XRPUSD)
# MANTENER pares diferentes (BTCUSD, BTCJPY, BTCEUR son todos distintos)
all_symbols = []
for inst in instruments:
    symbol = inst['symbol']
    normalized = symbol.replace('/', '').replace('-', '').upper()
    
    if normalized == 'UNKNOWN':
        continue
    
    all_symbols.append(normalized)

# Detectar duplicados: si existe 'XXX' y también 'XXXUSD'/'XXXJPY'/'XXXEUR', eliminar 'XXX'
symbols_to_remove = set()
for symbol in all_symbols:
    # Si el símbolo NO termina en USD/JPY/EUR (ej: ETH, XRP, BTC standalone)
    if not any(symbol.endswith(s) for s in ['USD', 'JPY', 'EUR', 'GBP', 'AUD', 'CAD', 'CHF', 'NZD']):
        # Verificar si existe una versión con sufijo
        has_pair = any(f"{symbol}{suffix}" in all_symbols for suffix in ['USD', 'JPY', 'EUR'])
        if has_pair:
            symbols_to_remove.add(symbol)

# Procesar símbolos únicos (sin duplicados)
deduplicated = [s for s in all_symbols if s not in symbols_to_remove]

for normalized in deduplicated:
    # Generar display name
    display_name = generate_display_name(normalized)
    
    # Categorización (ORDEN IMPORTA: crypto/metales antes de forex)
    # 1. Bonds
    if normalized.endswith('BOND') or normalized == 'BUND':
        categorized['bond'].append((normalized, display_name))
    # 2. Crypto (antes de forex para evitar que se categoricen como forex)
    elif any(crypto in normalized for crypto in ['BTC', 'ETH', 'DOGE', 'NEO', 'XRP', 'LTC', 'BCH', 'DASH', 'XLM', 'EOS', 'MIOTA']):
        categorized['crypto'].append((normalized, display_name))
    # 3. Metales y commodities (antes de forex)
    elif normalized.startswith('XAU') or normalized.startswith('XAG'):
        categorized['commodity'].append((normalized, display_name))
    # 4. Otros commodities
    elif any(x in normalized for x in ['GOLD', 'SILVER', 'COPPER', 'PLATINUM', 'PALLADIUM', 
                                        'OIL', 'GAS', 'NATURAL_GAS', 'GASOLINE',
                                        'CORN', 'WHEAT', 'COFFEE', 'COCOA', 'COTTON', 'SUGAR', 'SOYBEAN']):
        categorized['commodity'].append((normalized, display_name))
    # 5. Indices
    elif any(x in normalized for x in ['100', '30', '2000', '50', '40', 'TECH', 'WALL', 'STREET',
                                        'JPN', 'JAPAN', 'CHINA', 'INDIA', 'EUROPE', 'GERMANY', 
                                        'FRANCE', 'SPAIN', 'UK_100', 'SINGAPORE', 'BASKET', 'VOL']):
        categorized['index'].append((normalized, display_name))
    # 6. Stocks
    elif normalized.startswith('#') or normalized.startswith('_') or '.' in normalized:
        categorized['stock'].append((normalized, display_name))
    # 7. Forex (pares de divisas - al final para no capturar crypto/metales)
    elif any(curr in normalized for curr in ['USD', 'EUR', 'GBP', 'JPY', 'AUD', 'CAD', 'CHF', 'NZD', 'HKD', 'SGD', 'TRY', 'PLN', 'HUF', 'CNY', 'DKK', 'NOK', 'SEK', 'MXN', 'ZAR']):
        categorized['forex'].append((normalized, display_name))
    # 8. Default a forex
    else:
        categorized['forex'].append((normalized, display_name))

# Asset type IDs (de tu DB actual)
type_ids = {
    'crypto': 1,
    'forex': 2,
    'stock': 3,
    'commodity': 4,
    'index': 5,
    'bond': 6
}

# Generar SQL
sql_lines = []
sql_lines.append("-- ================================================================")
sql_lines.append("-- REPOBLACIÓN DE TABLA ASSET")
sql_lines.append("-- Basado en instrumentos activos del WebSocket de Live-Rates")
sql_lines.append(f"-- Total: {sum(len(set(v)) for v in categorized.values())} instrumentos")
sql_lines.append("-- Fecha: 2025-12-05")
sql_lines.append("-- ================================================================\n")

sql_lines.append("BEGIN;\n")

sql_lines.append("-- Guardar referencia de assets antiguos por si necesitas migrar datos")
sql_lines.append("CREATE TABLE IF NOT EXISTS asset_backup_20251205 AS SELECT * FROM asset;\n")

sql_lines.append("-- Limpiar tabla asset (CASCADE eliminará referencias en trades si existen)")
sql_lines.append("TRUNCATE TABLE asset CASCADE;\n")

sql_lines.append("-- Resetear secuencia de asset_id")
sql_lines.append("ALTER SEQUENCE asset_asset_id_seq RESTART WITH 1;\n")

asset_id = 1

for category, symbols in categorized.items():
    if not symbols:
        continue
    
    # Eliminar duplicados manteniendo la tupla (symbol, display_name)
    symbols_dict = {s[0]: s[1] for s in symbols}
    symbols_sorted = sorted(symbols_dict.items())  # Ordenar por símbolo
    
    sql_lines.append(f"\n-- {category.upper()} ({len(symbols_sorted)} instrumentos)")
    sql_lines.append("INSERT INTO asset (asset_name, asset_display_name, asset_type_id) VALUES")
    
    values = []
    for symbol, display_name in symbols_sorted:
        # Escapar comillas simples en display_name
        display_escaped = display_name.replace("'", "''")
        values.append(f"    ('{symbol}', '{display_escaped}', {type_ids[category]})")
    
    sql_lines.append(',\n'.join(values) + ';')
    
    asset_id += len(symbols_sorted)

sql_lines.append("\n-- Verificar inserción")
sql_lines.append("SELECT asset_type_id, COUNT(*) FROM asset GROUP BY asset_type_id ORDER BY asset_type_id;")
sql_lines.append("\nCOMMIT;")

# Escribir SQL
output_file = os.path.join(script_dir, '..', 'sql', 'populate_assets.sql')
with open(output_file, 'w', encoding='utf-8') as f:
    f.write('\n'.join(sql_lines))

print("✅ SQL generado exitosamente\n")
print(f"📄 Archivo: {output_file}\n")
print("📊 Resumen de instrumentos:")
for category, symbols in categorized.items():
    unique_count = len(set(s[0] for s in symbols))
    print(f"   {category.upper():15} {unique_count:3} instrumentos")
total = sum(len(set(s[0] for s in v)) for v in categorized.values())
print(f"\n   {'TOTAL':15} {total:3} instrumentos")

# Mostrar algunos ejemplos
print("\n💡 Ejemplos de display names:")
examples = []
for category, symbols in categorized.items():
    if symbols:
        examples.extend(list(set(s for s in symbols))[:2])
for symbol, display_name in examples[:10]:
    print(f"   {symbol:20} → {display_name}")
    print(f"   {category.upper():15} {unique_count:3} instrumentos")

total = sum(len(set(v)) for v in categorized.values())
print(f"\n   {'TOTAL':15} {total:3} instrumentos")

print("\n⚠️  IMPORTANTE:")
print("   1. Se creará un backup en 'asset_backup_20251205'")
print("   2. TRUNCATE CASCADE eliminará referencias en trades si existen")
print("   3. Revisa el SQL antes de ejecutar")
print(f"\n💡 Para ejecutar:")
print(f"   psql -h safetrade-db.c43gy0gwqdcl.us-east-1.rds.amazonaws.com -U postgres -d db -f {output_file}")
