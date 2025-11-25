import requests

data = requests.get('https://www.live-rates.com/rates').json()

# Check structure
if data and len(data) > 0:
    print("First item keys:", data[0].keys() if isinstance(data, list) else data.keys())
    print("First item:", data[0] if isinstance(data, list) else list(data.items())[:3])

underscores = []
if isinstance(data, dict):
    # If it's a dict, iterate over values
    for key, item in data.items():
        if isinstance(item, dict) and 'currency' in item:
            if item['currency'].startswith('_'):
                underscores.append(item['currency'])
        elif isinstance(key, str) and key.startswith('_'):
            underscores.append(key)
elif isinstance(data, list):
    # If it's a list, check each item
    for item in data:
        if isinstance(item, dict) and 'currency' in item:
            if item['currency'].startswith('_'):
                underscores.append(item['currency'])

print(f'\nSímbolos que empiezan con guión bajo: {len(underscores)}\n')
for s in underscores:
    print(f'  {s}')
