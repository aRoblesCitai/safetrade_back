# WebSocket - Suscripción a Múltiples Canales

## Migración de Base de Datos

Antes de usar la funcionalidad de múltiples canales, ejecuta la migración SQL:

```bash
psql -h <host> -U <usuario> -d <database> -f sql/migrate_ws_connections_multi_channel.sql
```

## Uso del WebSocket

### 1. Conectar
```javascript
const ws = new WebSocket('wss://ypc51240p8.execute-api.us-east-1.amazonaws.com/$default', [], {
  headers: {
    Authorization: 'Bearer <tu_jwt_token>'
  }
});
```

### 2. Suscribirse a un canal
```javascript
ws.send(JSON.stringify({
  action: 'subscribe',
  channelId: 1
}));

// Respuesta:
// {
//   "ok": true,
//   "channelId": 1,
//   "subscribedChannels": [1]
// }
```

### 3. Suscribirse a múltiples canales
```javascript
// Suscribirse al canal 1
ws.send(JSON.stringify({ action: 'subscribe', channelId: 1 }));

// Suscribirse al canal 5
ws.send(JSON.stringify({ action: 'subscribe', channelId: 5 }));

// Suscribirse al canal 10
ws.send(JSON.stringify({ action: 'subscribe', channelId: 10 }));

// Última respuesta mostrará todos los canales:
// {
//   "ok": true,
//   "channelId": 10,
//   "subscribedChannels": [1, 5, 10]
// }
```

### 4. Desuscribirse de un canal
```javascript
ws.send(JSON.stringify({
  action: 'unsubscribe',
  channelId: 5
}));

// Respuesta:
// {
//   "ok": true,
//   "unsubscribed": 5,
//   "deleted": true,
//   "subscribedChannels": [1, 10]
// }
```

### 5. Recibir notificaciones
Cuando se publique un trade en cualquiera de tus canales suscritos, recibirás:

```javascript
ws.onmessage = (event) => {
  const data = JSON.parse(event.data);
  console.log('Notificación recibida:', data);
  
  // Formato:
  // {
  //   "type": "new_trade",
  //   "trade": { ... },
  //   "details": [ ... ]
  // }
};
```

### 6. Ping/Pong (mantener conexión activa)
```javascript
ws.send(JSON.stringify({ action: 'ping' }));

// Respuesta:
// {
//   "type": "pong",
//   "ts": "2025-11-10T16:00:00Z"
// }
```

## Comportamiento

- **Una conexión = Múltiples canales**: Una misma conexión WebSocket puede estar suscrita a varios canales simultáneamente
- **Suscripciones independientes**: Cada suscripción es un registro separado en la base de datos
- **Notificaciones automáticas**: Recibirás notificaciones de todos los canales a los que estés suscrito
- **Desconexión**: Al desconectar, se eliminan automáticamente todas las suscripciones de esa conexión
- **Timeout de inactividad**: Las suscripciones sin ping en las últimas 2 horas se consideran inactivas

## Estructura de la Tabla

```sql
ws_connections (
  connection_id TEXT,
  channel_id INTEGER,
  user_id TEXT,
  connected_at TIMESTAMP,
  last_ping TIMESTAMP,
  PRIMARY KEY (connection_id, channel_id)
)
```

## Ejemplo Completo

```javascript
const WebSocket = require('ws');

const ws = new WebSocket('wss://ypc51240p8.execute-api.us-east-1.amazonaws.com/$default', [], {
  headers: { Authorization: 'Bearer eyJhbGc...' }
});

ws.on('open', () => {
  console.log('Conectado');
  
  // Suscribirse a múltiples canales
  ws.send(JSON.stringify({ action: 'subscribe', channelId: 1 }));
  ws.send(JSON.stringify({ action: 'subscribe', channelId: 5 }));
  ws.send(JSON.stringify({ action: 'subscribe', channelId: 10 }));
  
  // Mantener conexión activa
  setInterval(() => {
    ws.send(JSON.stringify({ action: 'ping' }));
  }, 30000); // Cada 30 segundos
});

ws.on('message', (data) => {
  const msg = JSON.parse(data);
  
  if (msg.type === 'new_trade') {
    console.log('Nuevo trade:', msg.trade);
  } else if (msg.type === 'pong') {
    console.log('Conexión activa');
  }
});

ws.on('close', () => {
  console.log('Desconectado');
});
```
