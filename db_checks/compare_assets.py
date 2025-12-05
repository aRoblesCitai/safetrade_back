"""
Compara los instrumentos de Live-Rates con la tabla asset en la base de datos.
"""

import json
import psycopg2
import psycopg2.extras
import boto3
from collections import defaultdict

# Obtener credenciales de Secrets Manager
session = boto3.Session(profile_name='safetrade')
sm = session.client('secretsmanager', region_name='us-east-1')
secret_response = sm.get_secret_value(SecretId='safetrade-db-credentials')
db_secret = json.loads(secret_response['SecretString'])

# Cargar instrumentos de Live-Rates
with open('instruments_price_map.json', 'r', encoding='utf-8') as f:
    liverates_instruments = json.load(f)

liverates_symbols = set()
for instrument in liverates_instruments:
    symbol = instrument['symbol']
    # Normalizar (así como lo hace el ingestor)
    normalized = symbol.replace('/', '').replace('-', '').upper()
    liverates_symbols.add(normalized)

print(f"📊 Instrumentos en Live-Rates: {len(liverates_symbols)}")
print(f"   (después de normalizar símbolos)\n")

# Conectar a la base de datos
conn = psycopg2.connect(
    host=db_secret['host'],
    port=int(db_secret.get('port', 5432)),
    dbname=db_secret['dbname'],
    user=db_secret['username'],
    password=db_secret['password']
)

cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)

# Obtener assets de la DB
cur.execute("""
    SELECT 
        a.asset_id,
        a.asset_name,
        at.type_name as asset_type
    FROM asset a
    LEFT JOIN asset_type at ON a.asset_type_id = at.asset_type_id
    ORDER BY a.asset_name
""")

db_assets = cur.fetchall()
db_symbols = set(row['asset_name'] for row in db_assets)

print(f"💾 Assets en la base de datos: {len(db_symbols)}\n")

# Contar por tipo
cur.execute("""
    SELECT 
        at.type_name,
        COUNT(*) as count
    FROM asset a
    LEFT JOIN asset_type at ON a.asset_type_id = at.asset_type_id
    GROUP BY at.type_name
    ORDER BY count DESC
""")

type_counts = cur.fetchall()
print("📈 Assets por tipo:")
for row in type_counts:
    print(f"   {row['type_name']:20} {row['count']:4} assets")

print("\n" + "="*80)

# Comparar
in_liverates_not_in_db = liverates_symbols - db_symbols
in_db_not_in_liverates = db_symbols - liverates_symbols
in_both = liverates_symbols & db_symbols

print(f"\n✅ En ambos (Live-Rates y DB): {len(in_both)}")
print(f"⚠️  En Live-Rates pero NO en DB: {len(in_liverates_not_in_db)}")
print(f"ℹ️  En DB pero NO en Live-Rates: {len(in_db_not_in_liverates)}")

if in_liverates_not_in_db:
    print(f"\n{'='*80}")
    print(f"🔴 FALTANTES EN DB (deberías agregar estos {len(in_liverates_not_in_db)} instrumentos):")
    print(f"{'='*80}")
    
    # Agrupar por categoría
    forex = []
    crypto = []
    stocks = []
    indices = []
    commodities = []
    other = []
    
    for symbol in sorted(in_liverates_not_in_db):
        if any(pair in symbol for pair in ['USD', 'EUR', 'GBP', 'JPY', 'AUD', 'CAD', 'CHF', 'NZD']):
            if symbol.startswith('#') or symbol.startswith('_') or '.' in symbol:
                stocks.append(symbol)
            elif len(symbol) == 6:  # Pares forex típicos
                forex.append(symbol)
            else:
                other.append(symbol)
        elif 'BTC' in symbol or 'ETH' in symbol or 'DOGE' in symbol or 'NEO' in symbol or 'EOS' in symbol or 'MIOTA' in symbol:
            crypto.append(symbol)
        elif any(word in symbol for word in ['GOLD', 'SILVER', 'COPPER', 'OIL', 'GAS', 'COFFEE', 'COCOA', 'CORN', 'WHEAT', 'COTTON', 'SUGAR', 'SOYBEAN', 'PLATINUM', 'PALLADIUM', 'GASOLINE']):
            commodities.append(symbol)
        elif any(word in symbol for word in ['100', '30', '2000', '50', '40', 'TECH', 'WALL', 'JPN', 'CHINA', 'INDIA', 'BASKET', 'VOL']):
            indices.append(symbol)
        elif symbol.startswith('#') or symbol.startswith('_') or '.' in symbol:
            stocks.append(symbol)
        else:
            other.append(symbol)
    
    if forex:
        print(f"\n💱 Forex ({len(forex)}):")
        for i in range(0, len(forex), 5):
            print(f"   {', '.join(forex[i:i+5])}")
    
    if crypto:
        print(f"\n₿ Crypto ({len(crypto)}):")
        for i in range(0, len(crypto), 5):
            print(f"   {', '.join(crypto[i:i+5])}")
    
    if stocks:
        print(f"\n📊 Stocks ({len(stocks)}):")
        for i in range(0, len(stocks), 5):
            print(f"   {', '.join(stocks[i:i+5])}")
    
    if indices:
        print(f"\n📈 Índices ({len(indices)}):")
        for i in range(0, len(indices), 5):
            print(f"   {', '.join(indices[i:i+5])}")
    
    if commodities:
        print(f"\n🌾 Commodities ({len(commodities)}):")
        for i in range(0, len(commodities), 5):
            print(f"   {', '.join(commodities[i:i+5])}")
    
    if other:
        print(f"\n❓ Otros ({len(other)}):")
        for i in range(0, len(other), 5):
            print(f"   {', '.join(other[i:i+5])}")

if in_db_not_in_liverates:
    print(f"\n{'='*80}")
    print(f"ℹ️  EN DB PERO NO EN LIVE-RATES ({len(in_db_not_in_liverates)}):")
    print(f"{'='*80}")
    print("(Estos están en tu DB pero Live-Rates no los envía actualmente)")
    
    # Mostrar los primeros 50
    for symbol in sorted(list(in_db_not_in_liverates)[:50]):
        # Buscar info en DB
        cur.execute("SELECT asset_id, asset_name, asset_type_id FROM asset WHERE asset_name = %s", (symbol,))
        asset = cur.fetchone()
        if asset:
            print(f"   {asset['asset_id']:4} | {asset['asset_name']:20} | Type: {asset['asset_type_id']}")
    
    if len(in_db_not_in_liverates) > 50:
        print(f"\n   ... y {len(in_db_not_in_liverates) - 50} más")

print(f"\n{'='*80}")
print("💡 DUPLICADOS DETECTADOS:")
print(f"{'='*80}")

# Buscar duplicados conocidos
duplicates = [
    ('ETH', 'ETHUSD'),
    ('BTC', 'BTCUSD'),
]

for dup1, dup2 in duplicates:
    if dup1 in db_symbols and dup2 in db_symbols:
        cur.execute("SELECT asset_id, asset_name FROM asset WHERE asset_name IN (%s, %s)", (dup1, dup2))
        assets = cur.fetchall()
        print(f"\n⚠️  {dup1} y {dup2} ambos en DB:")
        for asset in assets:
            print(f"   asset_id={asset['asset_id']} | {asset['asset_name']}")

cur.close()
conn.close()

print(f"\n{'='*80}")
print("✅ Comparación completada")
print(f"{'='*80}")
