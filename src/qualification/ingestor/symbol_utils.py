"""
Live-Rates Symbol Normalization Utilities

Handles conversion between different symbol formats used by Live-Rates API:
- Public endpoint: EURUSD, BTCUSD (uppercase, no separator)
- API endpoint: eur_usd, btc_usd (lowercase with underscore)
- WebSocket: EURUSD (uppercase, no separator)
"""

def normalize_symbol(symbol: str) -> str:
    """
    Normalize symbol to standard format (uppercase, remove slashes/dashes).
    
    This is the format stored in the database.
    
    IMPORTANT: Preserves underscores, hashes, and dots (needed for indices, 
    commodities, and stocks like NATURAL_GAS, COTTON#2, AAPL.us)
    
    Examples:
        EUR/USD → EURUSD (remove slash)
        EURUSD → EURUSD (already normalized)
        eur_usd → EUR_USD (preserve underscore, used in indices)
        EUR-USD → EURUSD (remove dash)
        NATURAL_GAS → NATURAL_GAS (preserve underscore)
        GERMANY_40 → GERMANY_40 (preserve underscore + digit)
        COTTON#2 → COTTON#2 (preserve hash + digit)
        AAPL.us → AAPL.US (preserve dot)
    
    Args:
        symbol: Symbol in any format
        
    Returns:
        Normalized symbol (uppercase, slashes/dashes removed, underscores/hashes/dots preserved)
    """
    # Convert to uppercase
    result = symbol.upper()
    
    # Remove only slashes and regular dashes (but NOT underscores, hashes, dots)
    result = result.replace('/', '').replace('-', '')
    
    return result


def to_api_format(symbol: str) -> str:
    """
    Convert symbol to Live-Rates API format (lowercase with underscore).
    
    Used when calling /api/price or /api/rates endpoints.
    
    Examples:
        EURUSD → eur_usd
        EUR/USD → eur_usd
        BTCUSD → btc_usd
        XAUUSD → xau_usd
        GERMANY_40 → germany_40 (already has underscore)
        CHINA_A50 → china_a50 (already has underscore)
    
    Args:
        symbol: Symbol in any format
        
    Returns:
        Symbol in API format (lowercase with underscore)
    """
    normalized = normalize_symbol(symbol)
    
    # If it already has underscores or special chars, just lowercase it
    # Examples: GERMANY_40, NATURAL_GAS, COTTON#2
    if '_' in normalized or '#' in normalized or not normalized.isalnum():
        return normalized.lower()
    
    # Standard forex pairs are 6 characters (3 + 3)
    # Examples: EURUSD → eur_usd, BTCUSD → btc_usd
    if len(normalized) == 6 and normalized.isalpha():
        return f"{normalized[:3].lower()}_{normalized[3:].lower()}"
    
    # For everything else (indices, stocks, etc.), just lowercase
    # Examples: FTSE100 → ftse100, AAPL → aapl
    return normalized.lower()


def from_api_format(api_symbol: str) -> str:
    """
    Convert from API format to normalized format.
    
    For standard 6-char forex pairs with underscore, removes it.
    For everything else (indices, commodities), preserves underscores.
    
    Examples:
        eur_usd → EURUSD (standard forex pair)
        btc_usd → BTCUSD (crypto pair)
        natural_gas → NATURAL_GAS (commodity - keeps underscore)
        germany_40 → GERMANY_40 (index - keeps underscore)
        
    Args:
        api_symbol: Symbol in API format (lowercase with underscore)
        
    Returns:
        Normalized symbol (uppercase, conditional underscore removal)
    """
    upper = api_symbol.upper()
    
    # Check if it's a standard 6-char alphabetic pair with one underscore
    # Examples: eur_usd, btc_usd, xau_usd
    if len(upper) == 7 and upper[3] == '_' and upper.replace('_', '').isalpha():
        return upper.replace('_', '')  # Remove underscore for forex/crypto pairs
    
    # For everything else, keep underscores (indices, commodities, etc.)
    return upper


def to_display_format(symbol: str, separator: str = '/') -> str:
    """
    Convert to human-readable display format.
    
    Examples:
        EURUSD → EUR/USD
        EUR/USD → EUR/USD (already formatted)
        BTCUSD → BTC/USD
        GERMANY40 → GERMANY40 (not a pair)
        NATURAL_GAS → NATURAL_GAS (keeps underscore)
        
    Args:
        symbol: Symbol in any format
        separator: Separator to use (default: '/')
        
    Returns:
        Display format (EUR/USD for pairs, original for non-pairs)
    """
    normalized = normalize_symbol(symbol)
    
    # Standard forex/crypto pairs: 6 alphabetic characters
    # Split as XXX/YYY
    if len(normalized) == 6 and normalized.isalpha():
        return f"{normalized[:3]}{separator}{normalized[3:]}"
    
    # For everything else (indices, commodities, stocks), return as-is
    # This preserves underscores, digits, etc.
    return normalized


# Example usage and tests
if __name__ == "__main__":
    print("Testing symbol normalization:")
    
    # Test normalization
    test_cases = [
        ("EURUSD", "EURUSD"),
        ("eur_usd", "EURUSD"),
        ("EUR-USD", "EURUSD"),
        ("EUR/USD", "EURUSD"),
        ("btc_usd", "BTCUSD"),
        ("XAUUSD", "XAUUSD"),
    ]
    
    for input_sym, expected in test_cases:
        result = normalize_symbol(input_sym)
        status = "✓" if result == expected else "✗"
        print(f"{status} normalize_symbol('{input_sym}') = '{result}' (expected '{expected}')")
    
    print("\nTesting API format conversion:")
    
    api_test_cases = [
        ("EURUSD", "eur_usd"),
        ("BTCUSD", "btc_usd"),
        ("XAUUSD", "xau_usd"),
    ]
    
    for input_sym, expected in api_test_cases:
        result = to_api_format(input_sym)
        status = "✓" if result == expected else "✗"
        print(f"{status} to_api_format('{input_sym}') = '{result}' (expected '{expected}')")
    
    print("\nTesting display format:")
    
    display_test_cases = [
        ("EURUSD", "EUR/USD"),
        ("BTCUSD", "BTC/USD"),
    ]
    
    for input_sym, expected in display_test_cases:
        result = to_display_format(input_sym)
        status = "✓" if result == expected else "✗"
        print(f"{status} to_display_format('{input_sym}') = '{result}' (expected '{expected}')")
    
    print("\nRound-trip test:")
    original = "EURUSD"
    api = to_api_format(original)
    back = from_api_format(api)
    print(f"Original: {original} → API: {api} → Back: {back} ({'✓' if original == back else '✗'})")
