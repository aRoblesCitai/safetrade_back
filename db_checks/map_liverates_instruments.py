"""
Script para mapear todos los instrumentos disponibles en Live-Rates WebSocket.
Conecta al WebSocket, solicita datos de todos los instrumentos, y guarda el mapeo.
"""

import socketio
import time
import json
from collections import defaultdict

# Live-Rates WebSocket URL
LIVE_RATES_WS_URL = 'https://wss.live-rates.com/'
LIVE_RATES_API_KEY = 'b931a55bcc'  # Tu API key

# Diccionario para almacenar todos los instrumentos recibidos
instruments_map = defaultdict(lambda: {
    'symbol': None,
    'name': None,
    'category': None,
    'sample_prices': [],
    'price_count': 0
})

# Socket.IO client
sio = socketio.Client(ssl_verify=False, reconnection=True)

@sio.event
def connect():
    print('✅ Conectado al WebSocket de Live-Rates')
    print(f'🔌 URL: {LIVE_RATES_WS_URL}')
    print(f'🔑 API Key: {LIVE_RATES_API_KEY[:10]}...')
    print('-' * 80)
    
    # Enviar API key (así lo hace el ingestor real)
    print(f'🔐 Enviando API key con evento "key"...')
    sio.emit('key', LIVE_RATES_API_KEY)

@sio.event
def disconnect():
    print('\n❌ Desconectado del WebSocket')

@sio.on('loginResponse')
def on_login_response(data):
    print(f'📥 Respuesta de login: {data}')
    
    if data.get('status') == 'authorized':
        print('✅ Autenticación exitosa\n')
        print('📡 WebSocket autenticado, esperando instrumentos...')
    else:
        print(f'❌ Error de autenticación: {data}')

@sio.on('instruments')
def on_instruments(data):
    """
    Respuesta con la lista de instrumentos disponibles.
    Formato esperado: array de objetos con información de cada instrumento.
    """
    print(f'\n📊 Instrumentos disponibles recibidos:')
    print(f'Total: {len(data) if isinstance(data, list) else "N/A"}')
    print('-' * 80)
    
    if isinstance(data, list):
        # Guardar los instrumentos
        with open('instruments_metadata.json', 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        print(f'💾 Metadatos guardados en instruments_metadata.json\n')
        
        # Mostrar resumen
        for idx, instrument in enumerate(data[:30], 1):  # Primeros 30
            print(f'{idx:3}. {instrument}')
        
        if len(data) > 30:
            print(f'... y {len(data) - 30} instrumentos más')
    else:
        print(f'⚠️ Formato inesperado: {type(data)}')
        print(data)

@sio.on('rates')
def on_rates(data):
    """
    Evento de precio en tiempo real desde Live-Rates.
    Este es el formato REAL basado en el ingestor actual.
    
    Example data (puede llegar como JSON string):
    [
        {"currency": "EUR/USD", "bid": "1.05234", "ask": "1.05236", "timestamp": 1732542345},
        {"currency": "NATURAL_GAS", "bid": "3.245", "ask": "3.247", "timestamp": 1732542345}
    ]
    """
    # Parse JSON string if needed (LiveRates puede enviar string)
    try:
        if isinstance(data, str):
            data = json.loads(data)
    except json.JSONDecodeError as e:
        print(f'⚠️ Error parseando rates JSON: {e}')
        return
    
    if not isinstance(data, list):
        data = [data]
    
    for tick in data:
        process_tick(tick)

def process_tick(tick: dict):
    """Procesa cada tick de precio y lo guarda en el mapa."""
    symbol = tick.get('currency', 'UNKNOWN')
    bid = tick.get('bid', 'N/A')
    ask = tick.get('ask', 'N/A')
    timestamp = tick.get('timestamp', 'N/A')
    
    # Almacenar en el mapa
    if symbol not in instruments_map:
        instruments_map[symbol]['symbol'] = symbol
    
    instruments_map[symbol]['price_count'] += 1
    
    # Guardar solo las primeras 2 muestras de precios
    if len(instruments_map[symbol]['sample_prices']) < 2:
        instruments_map[symbol]['sample_prices'].append({
            'bid': bid,
            'ask': ask,
            'timestamp': timestamp,
            'raw_data': tick
        })
    
    # Mostrar solo los primeros 2 ticks de cada instrumento
    if instruments_map[symbol]['price_count'] <= 2:
        print(f'💰 {symbol:20} | Bid: {str(bid):12} | Ask: {str(ask):12} | Tick #{instruments_map[symbol]["price_count"]}')
        if instruments_map[symbol]['price_count'] == 1:
            print(f'   Raw: {json.dumps(tick)}')
            print('-' * 80)

@sio.event
def error(data):
    print(f'\n❌ Error del WebSocket: {data}')

@sio.on('*')
def catch_all(event, data):
    """Captura TODOS los eventos para ver qué más envía el WebSocket."""
    if event not in ['rates', 'connect', 'disconnect', 'loginResponse', 'instruments', 'ping']:
        print(f'\n📨 Evento: {event}')
        if len(str(data)) < 500:  # Solo imprimir si no es muy largo
            print(f'   Data: {data}')
        else:
            print(f'   Data: [Muy largo, {len(str(data))} chars]')

def main():
    print('=' * 80)
    print('🎯 MAPEO DE INSTRUMENTOS - LIVE-RATES WEBSOCKET')
    print('=' * 80)
    print('Este script se conectará al WebSocket de Live-Rates y mapeará:')
    print('  1. Lista completa de instrumentos disponibles')
    print('  2. Formato real de los símbolos en los eventos de precio')
    print('  3. Estructura de datos de cada tick\n')
    
    try:
        # Conectar al WebSocket
        print(f'🔌 Conectando a {LIVE_RATES_WS_URL}...')
        sio.connect(LIVE_RATES_WS_URL)
        
        # Esperar 60 segundos para recibir precios
        print('\n⏱️  Escuchando precios por 60 segundos...')
        print('   (Presiona Ctrl+C para detener antes)\n')
        time.sleep(60)
        
    except KeyboardInterrupt:
        print('\n\n⚠️  Detenido por el usuario')
    except Exception as e:
        print(f'\n\n❌ Error: {e}')
    finally:
        # Desconectar
        if sio.connected:
            sio.disconnect()
        
        # Guardar el mapeo completo
        print('\n' + '=' * 80)
        print('📊 RESUMEN FINAL')
        print('=' * 80)
        
        instruments_list = []
        for symbol, data in instruments_map.items():
            instruments_list.append({
                'symbol': symbol,
                'price_count': data['price_count'],
                'sample_prices': data['sample_prices']
            })
        
        # Ordenar por cantidad de ticks recibidos
        instruments_list.sort(key=lambda x: x['price_count'], reverse=True)
        
        print(f'\n📈 Total de instrumentos que enviaron precios: {len(instruments_list)}')
        print(f'\nTop 20 instrumentos más activos:')
        print('-' * 80)
        for idx, inst in enumerate(instruments_list[:20], 1):
            print(f'{idx:3}. {inst["symbol"]:15} | {inst["price_count"]:5} ticks')
        
        # Guardar mapeo completo
        with open('instruments_price_map.json', 'w', encoding='utf-8') as f:
            json.dump(instruments_list, f, indent=2, ensure_ascii=False)
        
        print(f'\n💾 Mapeo completo guardado en instruments_price_map.json')
        print(f'💾 Metadatos guardados en instruments_metadata.json')
        print('\n✅ Script finalizado')

if __name__ == '__main__':
    main()
