# SafeTrade API Documentation

## Base URLs

- **HTTP API**: `https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com`
- **WebSocket API**: `wss://ypc51240p8.execute-api.us-east-1.amazonaws.com/$default`

## Authentication

All HTTP endpoints (except health checks) require Cognito JWT authentication via the `Authorization` header:

```
Authorization: Bearer <cognito_jwt_token>
```

WebSocket connections also require JWT authentication passed in the initial connection headers.

---

## HTTP API Endpoints

### Users

#### List Users
```http
GET /users?limit=50
```

**Query Parameters:**
- `limit` (optional): Maximum number of users to return (default: 50)

**Response:**
```json
{
  "items": [
    {
      "user_id": 1,
      "cognito_sub": "c4f884a8-90a1-7004-b1f4-2930c54aedf2",
      "nickname": "trader_joe",
      "name": "Joe",
      "last_name": "Smith",
      "avatar_url": "https://...",
      "sex": "M",
      "phone": "+1234567890",
      "email": "joe@example.com",
      "country_id": 1,
      "created_at": "2025-11-10T12:00:00Z",
      "updated_at": "2025-11-10T12:00:00Z"
    }
  ]
}
```

#### Get User by Cognito Sub
```http
GET /users/{cognito_sub}
```

**Response:**
```json
{
  "user_id": 1,
  "cognito_sub": "c4f884a8-90a1-7004-b1f4-2930c54aedf2",
  "nickname": "trader_joe",
  "name": "Joe",
  "last_name": "Smith",
  "avatar_url": "https://...",
  "sex": "M",
  "phone": "+1234567890",
  "email": "joe@example.com",
  "country_id": 1,
  "is_trader": true,
  "trader_id": 5,
  "created_at": "2025-11-10T12:00:00Z",
  "updated_at": "2025-11-10T12:00:00Z"
}
```

#### Create User
```http
POST /users
Content-Type: application/json

{
  "cognito_sub": "c4f884a8-90a1-7004-b1f4-2930c54aedf2",
  "email": "joe@example.com",
  "nickname": "trader_joe",
  "name": "Joe",
  "last_name": "Smith",
  "phone": "+1234567890",
  "avatar_url": "https://...",
  "sex": "M"
}
```

**Required Fields:**
- `cognito_sub`
- `email`

#### Update User
```http
PUT /users/{cognito_sub}
Content-Type: application/json

{
  "nickname": "new_nickname",
  "name": "New Name",
  "last_name": "New Last Name",
  "phone": "+9876543210",
  "sex": "F",
  "email": "newemail@example.com",
  "avatar_url": "https://...",
  "country_id": 2
}
```

#### Delete User
```http
DELETE /users/{cognito_sub}
```

**Response:** `204 No Content`

---

### Traders

#### List Traders
```http
GET /traders?limit=50&after_timestamp=2025-11-27T19:00:00Z&after_id=trader:123&user_id=1&trader_type_id=1&trader_ids=1,2,3
```

**Query Parameters:**
- `limit` (optional): Maximum number of traders to return (default: 50, max: 100)
- `after_timestamp` (optional): ISO 8601 timestamp for cursor pagination (returns traders before this)
- `after_id` (optional): Format "trader:123" - used with after_timestamp for tie-breaking
- `user_id` (optional): Filter by user_id
- `trader_type_id` (optional): Filter by trader_type_id
- `trader_id` (optional): Filter by single trader_id (mutually exclusive with trader_ids)
- `trader_ids` (optional): Comma-separated list of trader IDs (e.g., "1,2,3") - overrides trader_id if both provided

**Response:**
```json
{
  "items": [
    {
      "trader_id": 123,
      "user_id": 5,
      "trader_type_id": 1,
      "fullname": "John Doe",
      "nickname": "johnd",
      "avatar_url": "https://...",
      "flag_url": "https://...",
      "name_es": "Estados Unidos",
      "trader_type": "Premium",
      "followers": 10,
      "ROI": 0.10,
      "created_at": "2025-11-10T12:00:00Z",
      "updated_at": "2025-11-10T12:00:00Z",
      "id": "trader:123",
      "timestamp": "2025-11-10T12:00:00Z",
      "type": "trader"
    }
  ],
  "has_more": true,
  "next_cursor": {
    "after_timestamp": "2025-11-10T12:00:00Z",
    "after_id": "trader:123"
  }
}
```

**Pagination:**
- First request: `GET /traders?limit=50`
- Next page: Use `next_cursor` values from previous response
- Get specific trader: `GET /traders?trader_id=123`

**Note:** The `GET /traders/{id}` endpoint has been deprecated. Use `GET /traders?trader_id={id}` instead.

---

### Read Tracking

#### Mark Items Read
```http
POST /read
Content-Type: application/json

{
  "user_id": 1,
  "item_type": "message",   // or "trade"
  "item_ids": [101, 102, 103],
  "channel_id": 6            // optional; if omitted, derived per item
}
```

**Body Parameters:**
- `user_id` (required): User marking items as read.
- `item_type` (required): `message` or `trade`.
- `item_id` (optional): Single item ID.
- `item_ids` (optional): Array of IDs or comma-separated string. If both `item_id` and `item_ids` are omitted, request is invalid. If both provided, are merged.
- `channel_id` (optional): Channel context; if omitted, the API derives it per item from the corresponding table.

**Response:**
```json
{
  "updated": 3,
  "skipped": [],
  "invalid_ids": []
}
```

Notes:
- Idempotent via `ON CONFLICT (user_id, item_type, item_id)`; updates `read_at` on repeats.
- If `channel_id` is omitted and cannot be derived for an ID, that ID is returned in `skipped`.

#### Get Unread Counts
```http
GET /unread-counts/{channel_id}?user_id=1
```

**Path Parameters:**
- `channel_id` (required): Channel to query.

**Query Parameters:**
- `user_id` (required): User for whom to compute unread counts.

**Response:**
```json
{
  "channel_id": 6,
  "user_id": 1,
  "unread": {
    "messages": {
      "count": 12,
      "ids": [101, 102, 105, 108, 110, 112, 115, 118, 120, 123, 125, 128]
    },
    "trades": {
      "count": 3,
      "ids": [89, 92, 95]
    }
  }
}
```

Notes:
- Returns both the count and the list of IDs for unread messages and trades.
- IDs are ordered by their respective primary key (message_id, trade_id).

#### Update Trader
```http
PUT /traders/{trader_id}
Content-Type: application/json

{
  "user_id": 5,
  "trader_type_id": 2
}
```

---

### Followers

#### Get Trader Followers
```http
GET /followers/{trader_id}?limit=50&after_timestamp=2025-11-27T19:00:00Z&after_id=follower:123
```

**Path Parameters:**
- `trader_id`: ID del trader

**Query Parameters:**
- `limit` (optional): Maximum number of followers (default: 50, max: 100)
- `after_timestamp` (optional): ISO 8601 timestamp for cursor pagination (returns followers before this)
- `after_id` (optional): Format "follower:123" - used with after_timestamp for tie-breaking

**Response:**
```json
{
  "items": [
    {
      "follower_id": 123,
      "user_id": 5,
      "trader_id": 10,
      "followed_at": "2025-11-10T12:00:00Z",
      "nickname": "trader_joe",
      "email": "joe@example.com",
      "user_name": "Joe Smith",
      "id": "follower:123",
      "timestamp": "2025-11-10T12:00:00Z"
    }
  ],
  "has_more": true,
  "next_cursor": {
    "after_timestamp": "2025-11-10T12:00:00Z",
    "after_id": "follower:123"
  }
}
```

**Pagination:**
- First request: `GET /followers/{trader_id}?limit=50`
- Next page: Use `next_cursor` values from previous response

#### Get User Following
```http
GET /following/{user_id}?limit=50&after_timestamp=2025-11-27T19:00:00Z&after_id=follower:123
```

**Path Parameters:**
- `user_id`: ID del usuario

**Query Parameters:**
- `limit` (optional): Maximum number of followed traders (default: 50, max: 100)
- `after_timestamp` (optional): ISO 8601 timestamp for cursor pagination (returns following before this)
- `after_id` (optional): Format "follower:123" - used with after_timestamp for tie-breaking

**Response:**
```json
{
  "items": [
    {
      "follower_id": 123,
      "user_id": 5,
      "trader_id": 10,
      "followed_at": "2025-11-10T12:00:00Z",
      "trader_name": "John Doe",
      "trader_nickname": "john_trader",
      "trader_type": "Premium",
      "trader_bio": "Expert in crypto trading",
      "id": "follower:123",
      "timestamp": "2025-11-10T12:00:00Z"
    }
  ],
  "has_more": true,
  "next_cursor": {
    "after_timestamp": "2025-11-10T12:00:00Z",
    "after_id": "follower:123"
  }
}
```

**Pagination:**
- First request: `GET /following/{user_id}?limit=50`
- Next page: Use `next_cursor` values from previous response

---

### Channels

#### Get Channels by Trader
```http
GET /channels/{trader_id}
```

**Response:**
```json
[
  {
    "channel_id": 1,
    "trader_id": 5,
    "is_premium": false,
    "created_at": "2025-11-10T12:00:00Z",
    "updated_at": "2025-11-10T12:00:00Z"
  }
]
```

---

### Messages

#### Create Message
```http
POST /messages
Content-Type: application/json
Authorization: Bearer <cognito_jwt_token>

{
  "channel_id": 1,
  "trade_id": 124,
  "content": "Great entry point!",
  "image_url": "https://example.com/chart.png"
}
```

**Required Fields:**
- `channel_id`: Channel where the message is published

**Optional Fields:**
- `trade_id`: Related trade ID
- `content`: Message text (max 2000 characters)
- `image_url`: Image URL (max 500 characters)

**Authorization:**
- User is identified from Cognito JWT token in Authorization header
- Only the channel owner can create messages in their channel
- Returns 401 if user not authenticated
- Returns 403 if user doesn't own the channel

**Response:**
```json
{
  "message_id": 456,
  "channel_id": 1,
  "trade_id": 124,
  "content": "Great entry point!",
  "image_url": "https://example.com/chart.png",
  "created_at": "2025-11-10T12:00:00Z"
}
```

---

### Trades

#### List Trades
```http
GET /trade?limit=50&after_timestamp=2025-11-27T19:00:00Z&after_id=trade:123&channel_id=1&trade_type_id=1&product_id=1&asset_id=1&status_id=4&status_ids=1,2,3&trade_id=100&action=BUY
```

**Query Parameters:**
- `limit` (optional): Maximum number of trades (default: 50, max: 100)
- `after_timestamp` (optional): ISO 8601 timestamp for cursor pagination (returns trades before this)
- `after_id` (optional): Format "trade:123" - used with after_timestamp for tie-breaking
- `channel_id` (optional): Filter by channel
- `trade_type_id` (optional): Filter by trade type
- `product_id` (optional): Filter by product
- `asset_id` (optional): Filter by asset
- `status_id` (optional): Filter by single status
- `status_ids` (optional): Filter by multiple statuses (comma-separated, e.g., "1,2,3")
- `trade_id` (optional): Filter by specific trade ID
- `action` (optional): Filter by action (BUY/SELL)

**Response:**
```json
{
  "items": [
    {
      "trade_id": 123,
      "channel_id": 1,
      "trade_type_id": 1,
      "product_id": 2,
      "action": "BUY",
      "confidence": 85,
      "stake": 3,
      "description": "Strong bullish signal",
      "entry_price": "1.2345",
      "stop_loss": "1.2000",
      "asset_id": 5,
      "status_id": 4,
      "status_name": "Active",
      "asset_name": "Bitcoin",
      "asset_type_name": "Cryptocurrency",
      "trade_type_name": "Swing Trade",
      "created_at": "2025-11-10T12:00:00Z",
      "updated_at": "2025-11-10T12:00:00Z",
      "type": "trade",
      "timestamp": "2025-11-10T12:00:00Z",
      "id": "trade:123",
      "details": [
        {
          "trade_details_id": 1,
          "take_profit": "50000.00",
          "status_id": 4,
          "status_name": "Completed",
          "created_at": "2025-11-10T12:00:00Z",
          "updated_at": "2025-11-10T12:00:00Z"
        }
      ]
    }
  ],
  "has_more": true,
  "next_cursor": {
    "after_timestamp": "2025-11-10T12:00:00Z",
    "after_id": "trade:123"
  }
}
```

**Pagination:**
- First request: `GET /trade?limit=50`
- Next page: Use `next_cursor` values from previous response

#### Create Trade
```http
POST /trade
Content-Type: application/json

{
  "channel_id": 1,
  "user_id": 5,
  "trade_type_id": 1,
  "product_id": 2,
  "action": "BUY",
  "confidence": 85,
  "stake": 3,
  "description": "Strong bullish signal",
  "entry_price": "1.2345",
  "stop_loss": "1.2000",
  "asset_id": 5,
  "status_id": 4,
  "details": [
    {
      "status_id": 1,
      "take_profit": "1.3000"
    },
    {
      "status_id": 2,
      "take_profit": "1.3500"
    }
  ]
}
```

**Required Fields:**
- `channel_id`: Channel where the trade is published
- `user_id`: User creating the trade (must be the channel owner)
- Other trade fields as shown

**Authorization:**
- Only the channel owner can create trades in their channel
- Returns 403 if user doesn't own the channel

**Response:**
```json
{
  "trade": {
    "trade_id": 124,
    "channel_id": 1,
    ...
  },
  "details": [
    {
      "trade_details_id": 1,
      "trade_id": 124,
      "status_id": 1,
      "take_profit": "1.3000",
      "created_at": "2025-11-10T12:00:00Z",
      "updated_at": "2025-11-10T12:00:00Z"
    }
  ]
}
```

**Note:** When a trade is created, all users subscribed to the channel via WebSocket receive a real-time notification.

#### Get Trade
```http
GET /trade/{trade_id}
```

**Response:**
```json
{
  "trade_id": 123,
  "channel_id": 1,
  "trade_type_id": 1,
  "product_id": 2,
  "action": "BUY",
  "confidence": 85,
  "stake": 3,
  "description": "Strong bullish signal",
  "entry_price": "1.2345",
  "stop_loss": "1.2000",
  "asset_id": 5,
  "status_id": 4,
  "created_at": "2025-11-10T12:00:00Z",
  "updated_at": "2025-11-10T12:00:00Z",
  "details": [
    {
      "trade_details_id": 1,
      "trade_id": 123,
      "status_id": 1,
      "take_profit": "1.3000",
      "created_at": "2025-11-10T12:00:00Z",
      "updated_at": "2025-11-10T12:00:00Z"
    }
  ]
}
```

#### Update Trade
```http
PUT /trade/{trade_id}
Content-Type: application/json

{
  "action": "SELL",
  "confidence": 90,
  "entry_price": "1.2400"
}
```

#### Delete Trade
```http
DELETE /trade/{trade_id}
```

**Response:** `204 No Content`

#### Get Trades by Channel
```http
GET /trade-channel/{channel_id}
```

---

### Trade Updates

#### List Trade Updates
```http
GET /trade-updates?limit=50&trade_id=123
```

**Query Parameters:**
- `limit` (optional): Maximum number of updates (default: 50)
- `trade_id` (optional): Filter by trade

**Response:**
```json
{
  "items": [
    {
      "trade_update_id": 1,
      "trade_id": 123,
      "message": "Trade closed successfully",
      "created_at": "2025-11-10T14:00:00Z"
    }
  ]
}
```

#### Create Trade Update
```http
POST /trade-updates
Content-Type: application/json

{
  "trade_id": 123,
  "message": "TP1 hit"
}
```

#### Get Trade Update
```http
GET /trade-updates/{update_id}
```

#### Update Trade Update
```http
PUT /trade-updates/{update_id}
Content-Type: application/json

{
  "message": "Updated message",
  "trade_id": 123
}
```

#### Delete Trade Update
```http
DELETE /trade-updates/{update_id}
```

---

### Assets

#### List Assets
```http
GET /assets
```

**Response:**
```json
{
  "items": [
    {
      "asset_id": 1,
      "name": "EUR/USD",
      "symbol": "EURUSD",
      "asset_type_id": 1,
      "type_name": "Forex"
    }
  ]
}
```

---

### Countries

#### List Countries
```http
GET /countries
```

**Response:**
```json
{
  "items": [
    {
      "country_id": 1,
      "name_en": "United States",
      "name_es": "Estados Unidos",
      "alpha2": "US",
      "alpha3": "USA",
      "flag_url": "https://..."
    }
  ]
}
```

---

## WebSocket API

### Connection

Connect to the WebSocket with JWT authentication:

```javascript
const ws = new WebSocket('wss://ypc51240p8.execute-api.us-east-1.amazonaws.com/$default', [], {
  headers: {
    Authorization: 'Bearer <cognito_jwt_token>'
  }
});
```

### Actions

All WebSocket messages must be sent as JSON with an `action` field.

#### Subscribe to Channel

Subscribe to receive real-time trade notifications from a channel:

```javascript
ws.send(JSON.stringify({
  action: 'subscribe',
  channelId: 1
}));
```

**Response:**
```json
{
  "ok": true,
  "channelId": 1,
  "subscribedChannels": [1]
}
```

You can subscribe to multiple channels with the same connection:

```javascript
ws.send(JSON.stringify({ action: 'subscribe', channelId: 1 }));
ws.send(JSON.stringify({ action: 'subscribe', channelId: 5 }));
ws.send(JSON.stringify({ action: 'subscribe', channelId: 10 }));
```

**Response after subscribing to multiple channels:**
```json
{
  "ok": true,
  "channelId": 10,
  "subscribedChannels": [1, 5, 10]
}
```

#### Unsubscribe from Channel

```javascript
ws.send(JSON.stringify({
  action: 'unsubscribe',
  channelId: 5
}));
```

**Response:**
```json
{
  "ok": true,
  "unsubscribed": 5,
  "deleted": true,
  "subscribedChannels": [1, 10]
}
```

#### Ping/Pong

Keep the connection alive by sending periodic pings:

```javascript
ws.send(JSON.stringify({
  action: 'ping'
}));
```

**Response:**
```json
{
  "type": "pong",
  "ts": "2025-11-10T16:00:00Z"
}
```

**Recommendation:** Send a ping every 30-60 seconds to maintain the connection active.

### Receiving Notifications

When a new trade is created in any of your subscribed channels, you'll receive:

```javascript
ws.onmessage = (event) => {
  const data = JSON.parse(event.data);
  
  if (data.type === 'new_trade') {
    console.log('New trade:', data.trade);
    console.log('Trade details:', data.details);
  }
};
```

**Notification Format:**
```json
{
  "type": "new_trade",
  "trade": {
    "trade_id": 124,
    "channel_id": 1,
    "trade_type_id": 1,
    "product_id": 2,
    "action": "BUY",
    "confidence": 85,
    "stake": 3,
    "description": "Strong bullish signal",
    "entry_price": "1.2345",
    "stop_loss": "1.2000",
    "asset_id": 5,
    "status_id": 4,
    "created_at": "2025-11-10T12:00:00Z",
    "updated_at": "2025-11-10T12:00:00Z"
  },
  "details": [
    {
      "trade_details_id": 1,
      "trade_id": 124,
      "status_id": 1,
      "take_profit": "1.3000",
      "created_at": "2025-11-10T12:00:00Z",
      "updated_at": "2025-11-10T12:00:00Z"
    }
  ]
}
```

### Connection Lifecycle

```javascript
const WebSocket = require('ws');

const ws = new WebSocket('wss://ypc51240p8.execute-api.us-east-1.amazonaws.com/$default', [], {
  headers: { Authorization: 'Bearer eyJhbGc...' }
});

ws.on('open', () => {
  console.log('Connected to WebSocket');
  
  // Subscribe to channels
  ws.send(JSON.stringify({ action: 'subscribe', channelId: 1 }));
  ws.send(JSON.stringify({ action: 'subscribe', channelId: 5 }));
  
  // Keep connection alive
  const pingInterval = setInterval(() => {
    ws.send(JSON.stringify({ action: 'ping' }));
  }, 30000); // Every 30 seconds
  
  ws.on('close', () => {
    clearInterval(pingInterval);
  });
});

ws.on('message', (data) => {
  const msg = JSON.parse(data);
  
  if (msg.type === 'new_trade') {
    console.log('📈 New trade received:', msg.trade);
  } else if (msg.type === 'pong') {
    console.log('💓 Connection alive');
  } else if (msg.ok) {
    console.log('✅ Action successful:', msg);
  }
});

ws.on('error', (error) => {
  console.error('WebSocket error:', error);
});

ws.on('close', () => {
  console.log('Disconnected from WebSocket');
  // All subscriptions are automatically cleaned up on disconnect
});
```

### WebSocket Features

- **Multi-channel support**: Subscribe to multiple channels with a single connection
- **Real-time notifications**: Receive instant notifications when trades are created
- **Automatic cleanup**: Subscriptions are automatically removed on disconnect
- **Session persistence**: Subscriptions remain active while the connection is alive
- **Timeout handling**: Inactive connections (no ping for 2+ hours) are considered stale

---

## Error Responses

### HTTP API Errors

```json
{
  "message": "Error description",
  "detail": "Additional error details (optional)"
}
```

**Common HTTP Status Codes:**
- `200` - Success
- `201` - Created
- `204` - No Content (successful deletion)
- `400` - Bad Request (missing required fields, validation error)
- `404` - Not Found
- `409` - Conflict (foreign key violation, duplicate entry)
- `500` - Internal Server Error

### WebSocket Errors

If a WebSocket action fails, you'll receive:

```json
{
  "ok": false,
  "error": "Error description"
}
```

---

## Rate Limiting

Currently, there are no rate limits enforced. This may change in production.

---

## Database Schema

### Key Tables

- `user` - User profiles
- `trader` - Trader information
- `channel` - Trading channels
- `trade` - Trade signals
- `trade_details` - Take profit levels for trades
- `trade_update` - Updates/comments on trades
- `ws_connections` - Active WebSocket subscriptions
- `asset` - Trading assets (currencies, stocks, etc.)
- `country` - Country reference data

### WebSocket Connections Table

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

This composite primary key allows a single WebSocket connection to subscribe to multiple channels.

---

## Examples

### Complete Flow: Create Trade and Receive via WebSocket

**Step 1:** Connect to WebSocket and subscribe to channel 1

```javascript
const ws = new WebSocket('wss://ypc51240p8.execute-api.us-east-1.amazonaws.com/$default', [], {
  headers: { Authorization: 'Bearer YOUR_JWT' }
});

ws.on('open', () => {
  ws.send(JSON.stringify({ action: 'subscribe', channelId: 1 }));
});

ws.on('message', (data) => {
  console.log('Received:', JSON.parse(data));
});
```

**Step 2:** Create a trade via HTTP API

```bash
curl -X POST https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/trade \
  -H "Authorization: Bearer YOUR_JWT" \
  -H "Content-Type: application/json" \
  -d '{
    "channel_id": 1,
    "trade_type_id": 1,
    "product_id": 2,
    "action": "BUY",
    "confidence": 85,
    "stake": 3,
    "entry_price": "1.2345",
    "stop_loss": "1.2000",
    "asset_id": 5,
    "status_id": 4
  }'
```

**Step 3:** WebSocket client receives notification automatically

```json
{
  "type": "new_trade",
  "trade": { ... },
  "details": [ ... ]
}
```

---

## Support

For questions or issues, contact the development team.
