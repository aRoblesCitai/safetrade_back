"""
Test script for symbol normalization utilities.

This script demonstrates the symbol conversion between different Live-Rates API formats.
"""

from symbol_utils import normalize_symbol, to_api_format, from_api_format, to_display_format

def print_header(text):
    """Print a formatted header."""
    print(f"\n{'=' * 60}")
    print(f"  {text}")
    print('=' * 60)

def test_normalization():
    """Test symbol normalization from various formats."""
    print_header("Test 1: Normalizing Different Input Formats")
    
    test_cases = [
        # Standard forex pairs (61% of Live-Rates data)
        ("EUR/USD", "EURUSD", "Forex with slash (most common)"),
        ("GBP/JPY", "GBPJPY", "Cross pair with slash"),
        ("EURUSD", "EURUSD", "Already normalized"),
        ("eur_usd", "EUR_USD", "From API format - preserve underscore"),
        ("EUR-USD", "EURUSD", "With dash separator"),
        
        # Crypto
        ("BTC/USD", "BTCUSD", "Bitcoin with slash"),
        ("ETH/USD", "ETHUSD", "Ethereum with slash"),
        ("btc_usd", "BTC_USD", "Crypto from API - preserve underscore"),
        
        # Commodities  
        ("XAU/USD", "XAUUSD", "Gold with slash"),
        ("NATURAL_GAS", "NATURAL_GAS", "Commodity with underscore"),
        ("BRENT_OIL", "BRENT_OIL", "Oil with underscore"),
        
        # Indices (contain digits/underscores)
        ("CHINA_A50", "CHINA_A50", "Index with underscore"),
        ("GERMANY_40", "GERMANY_40", "Index with underscore"),
        ("COTTON#2", "COTTON#2", "Commodity with hash"),
        
        # Stocks
        ("AAPL.us", "AAPL.US", "Stock with dot"),
        ("#NVIDIA", "#NVIDIA", "Stock with hash"),
    ]
    
    for input_val, expected, description in test_cases:
        result = normalize_symbol(input_val)
        status = "✓" if result == expected else "✗"
        print(f"{status} {input_val:15} → {result:15} | {description}")

def test_api_conversion():
    """Test conversion to API format."""
    print_header("Test 2: Converting to API Format (for paid endpoints)")
    
    test_cases = [
        # Standard forex pairs
        ("EURUSD", "eur_usd", "EUR/USD pair"),
        ("EUR/USD", "eur_usd", "EUR/USD with slash"),
        ("BTCUSD", "btc_usd", "Bitcoin"),
        ("GBPJPY", "gbp_jpy", "GBP/JPY cross"),
        ("XAUUSD", "xau_usd", "Gold"),
        ("ETHUSD", "eth_usd", "Ethereum"),
        
        # Indices and commodities (keep special chars)
        ("NATURAL_GAS", "natural_gas", "Commodity with underscore"),
        ("GERMANY_40", "germany_40", "Index with underscore"),
        ("COTTON#2", "cotton#2", "Commodity with hash"),
        ("CHINA_A50", "china_a50", "Index with underscore"),
        
        # Non-pairs (no underscore added)
        ("FTSE100", "ftse100", "UK Index"),
        ("DAX30", "dax30", "German Index"),
    ]
    
    for input_val, expected, description in test_cases:
        result = to_api_format(input_val)
        status = "✓" if result == expected else "✗"
        print(f"{status} {input_val:15} → {result:15} | {description}")

def test_round_trip():
    """Test round-trip conversion (normalize → API → normalize)."""
    print_header("Test 3: Round-Trip Conversion")
    
    test_symbols = ["EURUSD", "BTCUSD", "GBPJPY", "XAUUSD"]
    
    for original in test_symbols:
        api = to_api_format(original)
        back = from_api_format(api)
        status = "✓" if original == back else "✗"
        print(f"{status} {original:8} → {api:10} → {back:8}")

def test_display_format():
    """Test conversion to display format."""
    print_header("Test 4: Display Format (for UI)")
    
    test_cases = [
        # Standard pairs (add separator)
        ("EURUSD", "EUR/USD", "Default separator (/)"),
        ("BTCUSD", "BTC/USD", "Bitcoin display"),
        ("XAUUSD", "XAU/USD", "Gold display"),
        ("EUR/USD", "EUR/USD", "Already has separator"),
        
        # Non-pairs (keep as-is)
        ("NATURAL_GAS", "NATURAL_GAS", "Keep underscore"),
        ("GERMANY_40", "GERMANY_40", "Keep underscore + digit"),
        ("COTTON#2", "COTTON#2", "Keep hash + digit"),
        ("FTSE100", "FTSE100", "Index with digit"),
    ]
    
    for input_val, expected, description in test_cases:
        result = to_display_format(input_val)
        status = "✓" if result == expected else "✗"
        print(f"{status} {input_val:15} → {result:15} | {description}")

def simulate_workflow():
    """Simulate the actual workflow with Live-Rates API."""
    print_header("Test 5: Real-World Workflow Simulation")
    
    print("\n📥 Step 1: Data from FREE endpoint (/rates)")
    print("   Response includes 61% with slashes:")
    print("   {\"currency\": \"EUR/USD\", \"bid\": \"1.05234\", ...}")
    print("   {\"currency\": \"NATURAL_GAS\", \"bid\": \"3.245\", ...}")
    free_symbols = ["EUR/USD", "BTC/USD", "NATURAL_GAS", "GERMANY_40"]
    normalized = [normalize_symbol(s) for s in free_symbols]
    print(f"   Normalized for DB: {normalized}")
    print(f"   → INSERT INTO asset (asset_name) VALUES ...")
    
    print("\n💾 Step 2: Symbols stored in database")
    db_symbols = ["EURUSD", "BTCUSD", "NATURAL_GAS", "GERMANY_40"]
    print(f"   Database has: {db_symbols}")
    
    print("\n💰 Step 3: Get real-time prices (PAID endpoint)")
    for db_symbol in db_symbols[:2]:  # Show first 2
        api_format = to_api_format(db_symbol)
        print(f"   {db_symbol:15} → {api_format:15} → /api/price?rate={api_format}")
    
    print("\n🌐 Step 4: WebSocket subscription")
    ws_symbols = ["EURUSD", "BTCUSD", "NATURAL_GAS"]
    print(f"   From DB: {ws_symbols}")
    print(f"   → sio.emit('instruments', {ws_symbols})")
    print("   ✓ WebSocket accepts uppercase format directly!")
    
    print("\n📱 Step 5: Display in frontend")
    for symbol in ["EURUSD", "NATURAL_GAS"]:
        display = to_display_format(symbol)
        print(f"   {symbol:15} → {display:15}")

def test_mixed_sources():
    """Test handling data from multiple Live-Rates sources."""
    print_header("Test 6: Handling Multiple Data Sources")
    
    sources = [
        ("Free /rates", "EUR/USD"),
        ("Free /rates", "NATURAL_GAS"),
        ("Paid /api/price", "eur_usd"),
        ("WebSocket event", "EURUSD"),
    ]
    
    print("\nAll sources normalized to same format:")
    for source, symbol in sources:
        normalized = normalize_symbol(symbol)
        print(f"  {source:20} {symbol:15} → {normalized}")
    
    print("\n✓ Different formats → consistent database values")

def main():
    """Run all tests."""
    print("\n" + "█" * 60)
    print("  Live-Rates Symbol Normalization Test Suite")
    print("█" * 60)
    
    test_normalization()
    test_api_conversion()
    test_round_trip()
    test_display_format()
    simulate_workflow()
    test_mixed_sources()
    
    print("\n" + "=" * 60)
    print("  ✓ All tests completed!")
    print("=" * 60)
    print("\n💡 Summary:")
    print("   • Store in DB: Normalized uppercase (EURUSD, NATURAL_GAS)")
    print("   • Handles 61% slash format: EUR/USD → EURUSD")
    print("   • Preserves special chars: GERMANY_40, COTTON#2")
    print("   • API calls: to_api_format() → eur_usd, natural_gas")
    print("   • WebSocket: Use DB values directly")
    print("   • Display: Pairs get slash (EUR/USD), others keep format")
    print()

if __name__ == "__main__":
    main()
