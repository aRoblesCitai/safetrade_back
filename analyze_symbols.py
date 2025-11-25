"""
Script to analyze Live-Rates symbols and find edge cases.
"""

import requests
from collections import Counter

def analyze_live_rates_symbols():
    """Fetch and analyze all symbols from Live-Rates free endpoint."""
    print("Fetching symbols from Live-Rates...")
    
    try:
        response = requests.get('https://www.live-rates.com/rates', timeout=10)
        response.raise_for_status()
        data = response.json()
        
        symbols = [item['currency'] for item in data]
        
        print(f"\n✓ Total instruments: {len(symbols)}")
        print("\n" + "=" * 60)
        print("Symbol Length Distribution")
        print("=" * 60)
        
        lengths = Counter([len(s) for s in symbols])
        for length in sorted(lengths.keys()):
            count = lengths[length]
            percentage = (count / len(symbols)) * 100
            bar = "█" * int(percentage / 2)
            print(f"Length {length}: {count:3d} ({percentage:5.1f}%) {bar}")
        
        # Find unusual lengths
        unusual = [s for s in symbols if len(s) != 6]
        
        if unusual:
            print("\n" + "=" * 60)
            print("Symbols with length != 6")
            print("=" * 60)
            
            # Group by length
            by_length = {}
            for symbol in unusual:
                length = len(symbol)
                if length not in by_length:
                    by_length[length] = []
                by_length[length].append(symbol)
            
            for length in sorted(by_length.keys()):
                print(f"\nLength {length}:")
                for symbol in sorted(by_length[length])[:10]:  # Show first 10
                    print(f"  • {symbol}")
                if len(by_length[length]) > 10:
                    print(f"  ... and {len(by_length[length]) - 10} more")
        else:
            print("\n✓ All symbols are 6 characters!")
        
        # Check for special characters
        print("\n" + "=" * 60)
        print("Special Characters Check")
        print("=" * 60)
        
        has_underscore = [s for s in symbols if '_' in s]
        has_dash = [s for s in symbols if '-' in s]
        has_slash = [s for s in symbols if '/' in s]
        has_digit = [s for s in symbols if any(c.isdigit() for c in s)]
        
        print(f"With underscore: {len(has_underscore)} {has_underscore[:5] if has_underscore else ''}")
        print(f"With dash:       {len(has_dash)} {has_dash[:5] if has_dash else ''}")
        print(f"With slash:      {len(has_slash)} {has_slash[:5] if has_slash else ''}")
        print(f"With digits:     {len(has_digit)} {has_digit[:10] if has_digit else ''}")
        
        # Sample various types
        print("\n" + "=" * 60)
        print("Sample Symbols by Category")
        print("=" * 60)
        
        # Try to identify categories by pattern
        forex = [s for s in symbols if len(s) == 6 and s.isalpha() and not any(c.isdigit() for c in s)]
        crypto = [s for s in symbols if 'BTC' in s or 'ETH' in s or 'XRP' in s]
        commodities = [s for s in symbols if 'XAU' in s or 'XAG' in s or 'OIL' in s]
        indices = [s for s in symbols if any(c.isdigit() for c in s)]
        
        print(f"\nForex-like (6 alpha chars): {len(forex)}")
        print(f"  Examples: {', '.join(forex[:8])}")
        
        print(f"\nCrypto: {len(crypto)}")
        print(f"  Examples: {', '.join(sorted(set(crypto))[:8])}")
        
        print(f"\nCommodities: {len(commodities)}")
        print(f"  Examples: {', '.join(sorted(set(commodities))[:8])}")
        
        print(f"\nIndices (with digits): {len(indices)}")
        print(f"  Examples: {', '.join(sorted(indices)[:8])}")
        
    except requests.RequestException as e:
        print(f"✗ Error fetching data: {e}")
    except Exception as e:
        print(f"✗ Unexpected error: {e}")

if __name__ == "__main__":
    analyze_live_rates_symbols()
