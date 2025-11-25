"""
Populate asset table from Live-Rates free endpoint.

This script:
1. Fetches all instruments from https://www.live-rates.com/rates (free)
2. Categorizes them by type (Forex, Crypto, Commodities, Index, Stock)
3. Normalizes symbol names using symbol_utils
4. Inserts into asset table with proper asset_type_id

Database schema:
- asset_type: (1=Crypto, 2=Forex, 3=Stock, 4=Commodities, 5=Index, 6=Others)
- asset: (asset_id, asset_name, asset_type_id, created_at)
"""

import sys
import json
import requests
from symbol_utils import normalize_symbol

# Database connection - you'll need to configure this
# For now, we'll just print SQL statements
DRY_RUN = True  # Set to False to actually execute SQL


def categorize_symbol(symbol: str) -> int:
    """
    Determine asset_type_id based on symbol pattern.
    
    Returns:
        1 = Crypto
        2 = Forex
        3 = Stock
        4 = Commodities
        5 = Index
        6 = Others
    """
    symbol_upper = symbol.upper()
    
    # Crypto (Bitcoin, Ethereum, XRP, etc.)
    crypto_keywords = ['BTC', 'ETH', 'XRP', 'LTC', 'BNB', 'BCH', 'EOS', 'XLM', 
                       'NEO', 'BTG', 'DOGE', 'ADA', 'DOT', 'LINK', 'UNI']
    if any(kw in symbol_upper for kw in crypto_keywords):
        return 1  # Crypto
    
    # Commodities (Oil, Gas, Gold, Silver, Cotton, Coffee, etc.)
    commodity_keywords = ['OIL', 'GAS', 'XAU', 'XAG', 'GOLD', 'SILVER', 
                          'COTTON', 'COFFEE', 'SUGAR', 'WHEAT', 'CORN',
                          'COPPER', 'BRENT', 'CRUDE', 'HEATING']
    if any(kw in symbol_upper for kw in commodity_keywords):
        return 4  # Commodities
    
    # Indices (contain digits, or known index names)
    index_keywords = ['DAX', 'FTSE', 'DOW', 'NASDAQ', 'NIKKEI', 'CAC', 
                      'SMI', 'AEX', 'HSI', 'ASX', 'OMX', 'IBEX', 'MIB',
                      'CHINA', 'JAPAN', 'GERMANY', 'FRANCE', 'EUROPE',
                      'AUSTRALIA', 'SPAIN', 'INDIA', 'BRAZIL', 'MEXICO',
                      'RUSSELL', 'S&P', 'SPX', 'SPI', 'AUS']
    if (any(c.isdigit() for c in symbol_upper) or 
        any(kw in symbol_upper for kw in index_keywords)):
        return 5  # Index
    
    # Stocks (start with # or contain .us, .de, etc.)
    if symbol_upper.startswith('#') or '.US' in symbol_upper or '.DE' in symbol_upper:
        return 3  # Stock
    
    # Known stock names
    stock_keywords = ['AAPL', 'MSFT', 'GOOGL', 'AMZN', 'META', 'TSLA', 
                      'NVDA', 'BOEING', 'NIKE', 'VISA', 'DISNEY', 'NETFLIX',
                      'AMAZON', 'GOOGLE', 'FACEBOOK', 'TWITTER', 'UBER']
    if any(kw in symbol_upper for kw in stock_keywords):
        return 3  # Stock
    
    # Forex (6 letters, no special chars, not crypto)
    normalized = normalize_symbol(symbol)
    if (len(normalized) == 6 and 
        normalized.isalpha() and 
        not any(kw in normalized for kw in crypto_keywords)):
        return 2  # Forex
    
    # Default: Others
    return 6


def fetch_live_rates_symbols(api_key=None):
    """Fetch all symbols from Live-Rates endpoint."""
    try:
        print("📥 Fetching symbols from Live-Rates...")
        
        if api_key:
            # Use paid API endpoint
            url = f'https://www.live-rates.com/api/rates?key={api_key}'
            print(f"   Using API key: {api_key[:4]}...{api_key[-4:]}")
        else:
            # Use free endpoint
            url = 'https://www.live-rates.com/rates'
            print("   Using free endpoint (rate limited)")
        
        response = requests.get(url, timeout=10)
        response.raise_for_status()
        data = response.json()
        
        # Handle both response formats
        if isinstance(data, list):
            # Free endpoint returns array
            symbols = [item['currency'] for item in data]
        elif isinstance(data, dict):
            # Paid endpoint returns dict with 'currency' keys
            symbols = [item['currency'] for item in data.values() if 'currency' in item]
            if not symbols:
                # Or maybe keys are the symbols
                symbols = list(data.keys())
        else:
            print(f"✗ Unexpected response format: {type(data)}")
            sys.exit(1)
        
        print(f"✓ Fetched {len(symbols)} instruments\n")
        return symbols
    
    except requests.RequestException as e:
        print(f"✗ Error fetching data: {e}")
        sys.exit(1)


def generate_display_name(symbol: str) -> str:
    """
    Generate user-friendly display name.
    
    Examples:
        EUR_USD → EUR/USD
        BTC_USD → BTC/USD
        _DEUTSCHE_B → Deutsche Bank
        _BMW.DE → BMW
        NATURAL_GAS → Natural Gas
        COTTON#2 → Cotton #2
        FTSE100 → FTSE100
    """
    # Remove leading underscore for stocks
    display = symbol.lstrip('_')
    
    # Remove file extensions (.DE, .US, .FR, etc.)
    if '.' in display:
        display = display.split('.')[0]
    
    # Special replacements for known abbreviations
    replacements = {
        '_B': ' Bank',
        '_IT': '',
        '_SAN': ' Sanpaolo',
        'DEUTSCHE': 'Deutsche Bank',
        'UNICREDITO': 'UniCredit',
    }
    
    for old, new in replacements.items():
        if old in display:
            display = display.replace(old, new)
            break
    
    # Handle forex/crypto pairs (XXX_YYY → XXX/YYY)
    # Only if it's a 7-char string with underscore in middle
    if len(display) == 7 and display[3] == '_' and display.replace('_', '').isalpha():
        return f"{display[:3]}/{display[4:]}"
    
    # Replace remaining underscores with spaces
    display = display.replace('_', ' ')
    
    # Title case for multi-word names (but not for forex pairs or indices)
    if ' ' in display and not any(c in display for c in ['/', '#']) and not display[0].isdigit():
        display = display.title()
    
    return display


def generate_insert_sql(symbol: str) -> tuple:
    """
    Generate SQL INSERT statement for a symbol.
    
    Returns:
        (asset_name, display_name, asset_type_id, sql_statement)
    """
    asset_name = symbol  # Keep original Live-Rates format
    display_name = generate_display_name(symbol)
    asset_type_id = categorize_symbol(symbol)
    
    sql = f"INSERT INTO asset (asset_name, asset_display_name, asset_type_id) VALUES ('{asset_name}', '{display_name}', {asset_type_id});"
    
    return (asset_name, display_name, asset_type_id, sql)


def main():
    """Main execution."""
    print("=" * 70)
    print("  Live-Rates Asset Population Script")
    print("=" * 70)
    print()
    
    # API key (use environment variable or hardcode)
    API_KEY = '01b38f5805'  # Your API key
    
    # Fetch symbols
    symbols = fetch_live_rates_symbols(api_key=API_KEY)
    
    # Categorize and generate SQL
    print("📊 Categorizing symbols...")
    print()
    
    results = []
    type_counts = {1: 0, 2: 0, 3: 0, 4: 0, 5: 0, 6: 0}
    type_names = {
        1: "Crypto",
        2: "Forex", 
        3: "Stock",
        4: "Commodities",
        5: "Index",
        6: "Others"
    }
    
    for symbol in symbols:
        asset_name, display_name, asset_type_id, sql = generate_insert_sql(symbol)
        results.append({
            'original': symbol,
            'asset_name': asset_name,
            'display_name': display_name,
            'type_id': asset_type_id,
            'type_name': type_names[asset_type_id],
            'sql': sql
        })
        type_counts[asset_type_id] += 1
    
    # Display summary
    print("=" * 70)
    print("  Categorization Summary")
    print("=" * 70)
    for type_id in sorted(type_counts.keys()):
        count = type_counts[type_id]
        percentage = (count / len(symbols)) * 100
        bar = "█" * int(percentage / 2)
        print(f"{type_names[type_id]:15} (ID {type_id}): {count:3d} ({percentage:5.1f}%) {bar}")
    
    print(f"\n{'Total:':15} {len(symbols)} instruments")
    
    # Show samples by category
    print("\n" + "=" * 70)
    print("  Sample Instruments by Category")
    print("=" * 70)
    
    for type_id in sorted(type_counts.keys()):
        if type_counts[type_id] == 0:
            continue
            
        samples = [r for r in results if r['type_id'] == type_id][:5]
        print(f"\n{type_names[type_id]} ({type_counts[type_id]} total):")
        for s in samples:
            print(f"  {s['asset_name']:20} → {s['display_name']:25}")
        if len([r for r in results if r['type_id'] == type_id]) > 5:
            remaining = len([r for r in results if r['type_id'] == type_id]) - 5
            print(f"  ... and {remaining} more")
    
    # Generate SQL file
    print("\n" + "=" * 70)
    print("  Generating SQL Script")
    print("=" * 70)
    
    sql_filename = 'populate_assets.sql'
    
    with open(sql_filename, 'w', encoding='utf-8') as f:
        f.write("-- Populate asset table from Live-Rates\n")
        f.write("-- Generated automatically\n")
        f.write(f"-- Total instruments: {len(symbols)}\n")
        f.write("-- \n")
        f.write("-- asset_type_id mapping:\n")
        for type_id, name in type_names.items():
            f.write(f"--   {type_id} = {name}\n")
        f.write("\n")
        
        # Group by type for better organization
        for type_id in sorted(type_counts.keys()):
            if type_counts[type_id] == 0:
                continue
            
            f.write(f"\n-- {type_names[type_id]} ({type_counts[type_id]} instruments)\n")
            
            type_results = [r for r in results if r['type_id'] == type_id]
            for r in type_results:
                f.write(f"{r['sql']}\n")
    
    print(f"✓ SQL script written to: {sql_filename}")
    print(f"  Total statements: {len(results)}")
    
    # Generate Python execution script (for reference)
    py_filename = 'execute_populate_assets.py'
    
    with open(py_filename, 'w', encoding='utf-8') as f:
        f.write('"""\n')
        f.write('Execute asset population script.\n')
        f.write('\n')
        f.write('WARNING: This will insert data into your database.\n')
        f.write('Make sure to review populate_assets.sql first.\n')
        f.write('"""\n\n')
        f.write('import sys\n')
        f.write('import os\n')
        f.write('sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))\n\n')
        f.write('from db import execute, fetch_all\n\n')
        f.write('def main():\n')
        f.write('    """Execute all INSERT statements."""\n')
        f.write('    print("Populating asset table...")\n')
        f.write('    \n')
        f.write('    statements = []\n')
        
        for r in results:
            # Escape single quotes in display names
            display_escaped = r['display_name'].replace("'", "''")
            asset_escaped = r['asset_name'].replace("'", "''")
            f.write(f'    statements.append(("{asset_escaped}", "{display_escaped}", {r["type_id"]}))\n')
        
        f.write('\n')
        f.write('    # Use ON CONFLICT to avoid duplicates\n')
        f.write('    sql = """\n')
        f.write('        INSERT INTO asset (asset_name, asset_display_name, asset_type_id)\n')
        f.write('        VALUES (%s, %s, %s)\n')
        f.write('        ON CONFLICT (asset_name) DO NOTHING\n')
        f.write('    """\n')
        f.write('    \n')
        f.write('    inserted = 0\n')
        f.write('    for asset_name, display_name, asset_type_id in statements:\n')
        f.write('        result = execute(sql, (asset_name, display_name, asset_type_id))\n')
        f.write('        if result:\n')
        f.write('            inserted += 1\n')
        f.write('            if inserted % 50 == 0:\n')
        f.write('                print(f"  Inserted {inserted} assets...")\n')
        f.write('    \n')
        f.write(f'    print(f"\\n✓ Inserted {{inserted}} / {len(results)} assets")\n')
        f.write('    \n')
        f.write('    # Verify\n')
        f.write('    counts = fetch_all("""\n')
        f.write('        SELECT at.type_name, COUNT(*) as count\n')
        f.write('        FROM asset a\n')
        f.write('        JOIN asset_type at ON a.asset_type_id = at.asset_type_id\n')
        f.write('        GROUP BY at.type_name\n')
        f.write('        ORDER BY at.asset_type_id\n')
        f.write('    """)\n')
        f.write('    \n')
        f.write('    print("\\nAssets by type:")\n')
        f.write('    for row in counts:\n')
        f.write('        print(f"  {row[\'type_name\']:15}: {row[\'count\']:3d}")\n')
        f.write('\n')
        f.write('if __name__ == "__main__":\n')
        f.write('    main()\n')
    
    print(f"✓ Python script written to: {py_filename}")
    
    print("\n" + "=" * 70)
    print("  Next Steps")
    print("=" * 70)
    print(f"\n1. Review the SQL file:")
    print(f"   code {sql_filename}")
    print(f"\n2. Execute using psql:")
    print(f"   psql -h safetrade-db.c43gy0gwqdcl.us-east-1.rds.amazonaws.com \\")
    print(f"        -p 5432 -U postgres -d db -f {sql_filename}")
    print(f"\n3. Or execute using Python (with src/db.py):")
    print(f"   python {py_filename}")
    print()


if __name__ == "__main__":
    main()
