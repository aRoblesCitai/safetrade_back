# SafeTrade API - Complete Testing Guide

**Base URL:** `https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com`

---

## Table of Contents
1. [Users](#1-users)
2. [Traders](#2-traders)
3. [Trades](#3-trades)
4. [Trade Updates](#4-trade-updates)
5. [Channels](#5-channels)
6. [Messages](#6-messages)
7. [Followers](#7-followers)
8. [Assets & Countries](#8-assets--countries)
9. [Debug](#9-debug)

---

## 1. Users

### 1.1 List Users
**GET** `/users`

**Query Parameters:**
- `limit` (optional): Number of results. Default: `50`

**Example Request:**
```
GET https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/users?limit=10
```

**Response 200:**
```json
{
  "items": [
    {
      "user_id": 1,
      "cognito_user_id": "abc123",
      "username": "john_doe",
      "email": "john@example.com",
      "full_name": "John Doe",
      "bio": "Crypto trader",
      "created_at": "2025-11-01T10:00:00Z",
      "updated_at": "2025-11-01T10:00:00Z"
    }
  ]
}
```

---

### 1.2 Get User by ID
**GET** `/users/{id}`

**Example Request:**
```
GET https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/users/1
```

**Response 200:**
```json
{
  "user_id": 1,
  "cognito_user_id": "abc123",
  "username": "john_doe",
  "email": "john@example.com",
  "full_name": "John Doe",
  "bio": "Crypto trader",
  "created_at": "2025-11-01T10:00:00Z",
  "updated_at": "2025-11-01T10:00:00Z"
}
```

**Response 404:**
```json
{
  "message": "User not found"
}
```

---

### 1.3 Create User
**POST** `/users`

**Request Body:**
```json
{
  "cognito_user_id": "abc123",
  "username": "jane_doe",
  "email": "jane@example.com",
  "full_name": "Jane Doe",
  "bio": "Day trader"
}
```

**Response 201:**
```json
{
  "user_id": 2,
  "cognito_user_id": "abc123",
  "username": "jane_doe",
  "email": "jane@example.com",
  "full_name": "Jane Doe",
  "bio": "Day trader",
  "created_at": "2025-11-13T16:30:00Z",
  "updated_at": "2025-11-13T16:30:00Z"
}
```

---

### 1.4 Update User
**PUT** `/users/{id}`

**Request Body:**
```json
{
  "username": "jane_updated",
  "bio": "Professional trader"
}
```

**Response 200:**
```json
{
  "user_id": 2,
  "cognito_user_id": "abc123",
  "username": "jane_updated",
  "email": "jane@example.com",
  "full_name": "Jane Doe",
  "bio": "Professional trader",
  "created_at": "2025-11-13T16:30:00Z",
  "updated_at": "2025-11-13T16:35:00Z"
}
```

---

### 1.5 Delete User
**DELETE** `/users/{id}`

**Example Request:**
```
DELETE https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/users/2
```

**Response 204:** No Content

---

## 2. Traders

### 2.1 List Traders
**GET** `/traders`

**Query Parameters:**
- `limit` (optional): Number of results. Default: `50`
- `offset` (optional): Pagination offset. Default: `0`

**Example Request:**
```
GET https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/traders?limit=20&offset=0
```

**Response 200:**
```json
{
  "items": [
    {
      "trader_id": 1,
      "name": "ProTrader123",
      "bio": "Expert forex trader",
      "rating": 4.5,
      "total_trades": 250,
      "created_at": "2025-10-01T10:00:00Z"
    }
  ],
  "total": 45,
  "limit": 20,
  "offset": 0
}
```

---

### 2.2 Get Trader by ID
**GET** `/traders/{id}`

**Example Request:**
```
GET https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/traders/1
```

**Response 200:**
```json
{
  "trader_id": 1,
  "name": "ProTrader123",
  "bio": "Expert forex trader",
  "rating": 4.5,
  "total_trades": 250,
  "created_at": "2025-10-01T10:00:00Z"
}
```

---

### 2.3 Update Trader
**PUT** `/traders/{id}`

**Request Body:**
```json
{
  "bio": "Updated bio",
  "rating": 4.7
}
```

**Response 200:**
```json
{
  "trader_id": 1,
  "name": "ProTrader123",
  "bio": "Updated bio",
  "rating": 4.7,
  "total_trades": 250,
  "created_at": "2025-10-01T10:00:00Z",
  "updated_at": "2025-11-13T17:00:00Z"
}
```

---

## 3. Trades

### 3.1 List Trades
**GET** `/trade`

**Query Parameters:**
- `limit` (optional): Number of results. Default: `50`
- `offset` (optional): Pagination offset. Default: `0`
- `channel_id` (optional): Filter by channel
- `status_id` (optional): Filter by status

**Example Request:**
```
GET https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/trade?limit=10&channel_id=6
```

**Response 200:**
```json
{
  "items": [
    {
      "trade_id": 89,
      "channel_id": 6,
      "trade_type_id": 2,
      "product_id": null,
      "action": "BUY",
      "confidence": 85,
      "stake": 5,
      "description": "Bitcoin long position",
      "entry_price": "45000.00",
      "stop_loss": "43000.00",
      "asset_id": 3,
      "status_id": 1,
      "created_at": "2025-11-12T23:26:18Z",
      "updated_at": "2025-11-12T23:26:18Z"
    }
  ],
  "total": 150,
  "limit": 10,
  "offset": 0
}
```

---

### 3.2 Create Trade (WITH ENRICHMENT)
**POST** `/trade`

**Request Body:**
```json
{
  "channel_id": 6,
  "trade_type_id": 2,
  "action": "BUY",
  "confidence": 85,
  "stake": 5,
  "description": "Bitcoin long position",
  "entry_price": "45000.00",
  "stop_loss": "43000.00",
  "asset_id": 3,
  "status_id": 1,
  "take_profits": [
    {
      "take_profit": "50000.00",
      "status_id": 1
    },
    {
      "take_profit": "55000.00",
      "status_id": 1
    }
  ]
}
```

**Response 201 (ENRICHED):**
```json
{
  "trade_id": 89,
  "channel_id": 6,
  "action": "BUY",
  "confidence": 85,
  "stake": 5,
  "description": "Bitcoin long position",
  "entry_price": "45000.00",
  "stop_loss": "43000.00",
  "created_at": "2025-11-12T23:26:18Z",
  "updated_at": "2025-11-12T23:26:18Z",
  "status_id": 1,
  "status_name": "Active",
  "asset_id": 3,
  "asset_name": "Bitcoin",
  "asset_type_id": 1,
  "asset_type_name": "Cryptocurrency",
  "trade_type_id": 2,
  "trade_type_name": "Swing Trade",
  "details": [
    {
      "trade_details_id": 1,
      "trade_id": 89,
      "take_profit": "50000.00",
      "status_id": 1,
      "status_name": "Active",
      "created_at": "2025-11-12T23:26:18Z",
      "updated_at": "2025-11-12T23:26:18Z"
    },
    {
      "trade_details_id": 2,
      "trade_id": 89,
      "take_profit": "55000.00",
      "status_id": 1,
      "status_name": "Active",
      "created_at": "2025-11-12T23:26:18Z",
      "updated_at": "2025-11-12T23:26:18Z"
    }
  ]
}
```

**Note:** Creates trade + sends enriched WebSocket notification to all channel subscribers.

---

### 3.3 Get Trade by ID
**GET** `/trade/{id}`

**Example Request:**
```
GET https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/trade/89
```

**Response 200:**
```json
{
  "trade_id": 89,
  "channel_id": 6,
  "trade_type_id": 2,
  "action": "BUY",
  "confidence": 85,
  "stake": 5,
  "description": "Bitcoin long position",
  "entry_price": "45000.00",
  "stop_loss": "43000.00",
  "asset_id": 3,
  "status_id": 1,
  "created_at": "2025-11-12T23:26:18Z",
  "updated_at": "2025-11-12T23:26:18Z"
}
```

---

### 3.4 Update Trade (WITH ENRICHMENT)
**PUT** `/trade/{id}`

**Request Body:**
```json
{
  "stop_loss": "44000.00",
  "status_id": 2
}
```

**Response 200 (ENRICHED):**
```json
{
  "trade_id": 89,
  "channel_id": 6,
  "action": "BUY",
  "confidence": 85,
  "stake": 5,
  "description": "Bitcoin long position",
  "entry_price": "45000.00",
  "stop_loss": "44000.00",
  "created_at": "2025-11-12T23:26:18Z",
  "updated_at": "2025-11-13T17:00:00Z",
  "status_id": 2,
  "status_name": "Closed",
  "asset_id": 3,
  "asset_name": "Bitcoin",
  "asset_type_id": 1,
  "asset_type_name": "Cryptocurrency",
  "trade_type_id": 2,
  "trade_type_name": "Swing Trade",
  "details": [...]
}
```

**Note:** Updates trade + sends enriched WebSocket notification with type "trade_update".

---

### 3.5 Delete Trade
**DELETE** `/trade/{id}`

**Example Request:**
```
DELETE https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/trade/89
```

**Response 204:** No Content

---

### 3.6 Get Trades by Channel
**GET** `/trade-channel/{id}`

**Query Parameters:**
- `limit` (optional): Default `50`
- `offset` (optional): Default `0`

**Example Request:**
```
GET https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/trade-channel/6?limit=20
```

**Response 200:**
```json
{
  "items": [...],
  "total": 45,
  "limit": 20,
  "offset": 0
}
```

---

### 3.7 Get Combined Trades + Messages
**GET** `/trade-message-channel/{id}`

**Query Parameters:**
- `limit` (optional): Default `50`
- `offset` (optional): Default `0`

**Example Request:**
```
GET https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/trade-message-channel/6?limit=20
```

**Response 200:**
```json
{
  "combined_items": [
    {
      "type": "trade",
      "trade_id": 89,
      "channel_id": 6,
      "action": "BUY",
      "timestamp": "2025-11-12T23:26:18Z"
    },
    {
      "type": "message",
      "message_id": 15,
      "channel_id": 6,
      "content": "Great trade!",
      "timestamp": "2025-11-12T23:30:00Z"
    }
  ],
  "total": 65,
  "limit": 20,
  "offset": 0
}
```

---

## 4. Trade Updates

### 4.1 List Trade Updates
**GET** `/trade-updates`

**Query Parameters:**
- `limit` (optional): Default `50`

**Example Request:**
```
GET https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/trade-updates?limit=10
```

**Response 200:**
```json
{
  "items": [
    {
      "trade_update_id": 1,
      "trade_id": 89,
      "update_text": "Stop loss moved to break-even",
      "created_at": "2025-11-13T10:00:00Z"
    }
  ]
}
```

---

### 4.2 Create Trade Update
**POST** `/trade-updates`

**Request Body:**
```json
{
  "trade_id": 89,
  "update_text": "Take profit 1 hit"
}
```

**Response 201:**
```json
{
  "trade_update_id": 2,
  "trade_id": 89,
  "update_text": "Take profit 1 hit",
  "created_at": "2025-11-13T17:15:00Z"
}
```

---

### 4.3 Get Trade Update by ID
**GET** `/trade-updates/{id}`

**Example Request:**
```
GET https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/trade-updates/1
```

**Response 200:**
```json
{
  "trade_update_id": 1,
  "trade_id": 89,
  "update_text": "Stop loss moved to break-even",
  "created_at": "2025-11-13T10:00:00Z"
}
```

---

### 4.4 Update Trade Update
**PUT** `/trade-updates/{id}`

**Request Body:**
```json
{
  "update_text": "Updated text"
}
```

**Response 200:**
```json
{
  "trade_update_id": 1,
  "trade_id": 89,
  "update_text": "Updated text",
  "created_at": "2025-11-13T10:00:00Z"
}
```

---

### 4.5 Delete Trade Update
**DELETE** `/trade-updates/{id}`

**Response 204:** No Content

---

## 5. Channels

### 5.1 Get Channel by ID
**GET** `/channels/{id}`

**Example Request:**
```
GET https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/channels/6
```

**Response 200:**
```json
{
  "channel_id": 6,
  "channel_name": "Crypto Signals",
  "description": "Premium crypto trading signals",
  "created_by": 1,
  "is_private": false,
  "created_at": "2025-10-01T10:00:00Z",
  "updated_at": "2025-10-01T10:00:00Z"
}
```

---

## 6. Messages

### 6.1 Create Message
**POST** `/messages`

**Request Body:**
```json
{
  "channel_id": 6,
  "trade_id": 89,
  "content": "Great trade setup!",
  "image_url": "https://example.com/chart.png"
}
```

**Response 201:**
```json
{
  "message_id": 15,
  "channel_id": 6,
  "trade_id": 89,
  "content": "Great trade setup!",
  "image_url": "https://example.com/chart.png",
  "created_at": "2025-11-13T17:20:00Z"
}
```

**Note:** Sends WebSocket notification to channel subscribers.

---

### 6.2 List Channel Messages
**GET** `/messages/{channelId}`

**Query Parameters:**
- `limit` (optional): Default `50`
- `offset` (optional): Default `0`
- `order` (optional): `asc` or `desc`. Default `desc`

**Example Request:**
```
GET https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/messages/6?limit=20&order=desc
```

**Response 200:**
```json
{
  "items": [
    {
      "message_id": 15,
      "channel_id": 6,
      "trader_id": null,
      "trade_id": 89,
      "content": "Great trade setup!",
      "image_url": "https://example.com/chart.png",
      "created_at": "2025-11-13T17:20:00Z"
    }
  ],
  "total": 45,
  "limit": 20,
  "offset": 0
}
```

---

## 7. Followers

### 7.1 Follow Trader
**POST** `/follow`

**Request Body:**
```json
{
  "user_id": 1,
  "trader_id": 5
}
```

**Response 201 - New:**
```json
{
  "message": "Ahora sigues a este trader",
  "follower_id": 123,
  "action": "created"
}
```

**Response 200 - Reactivated:**
```json
{
  "message": "Ahora sigues a este trader nuevamente",
  "follower_id": 123,
  "action": "reactivated"
}
```

**Response 409 - Already Following:**
```json
{
  "message": "Ya estás siguiendo a este trader"
}
```

---

### 7.2 Unfollow Trader
**POST** `/unfollow`

**Request Body:**
```json
{
  "user_id": 1,
  "trader_id": 5
}
```

**Response 200:**
```json
{
  "message": "Has dejado de seguir a este trader",
  "follower_id": 123
}
```

**Response 404:**
```json
{
  "message": "No estás siguiendo a este trader"
}
```

---

### 7.3 Get Trader Followers
**GET** `/followers/{traderId}`

**Query Parameters:**
- `limit` (optional): Default `50`
- `offset` (optional): Default `0`

**Example Request:**
```
GET https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/followers/5?limit=20
```

**Response 200:**
```json
{
  "items": [
    {
      "follower_id": 123,
      "user_id": 1,
      "trader_id": 5,
      "followed_at": "2025-11-13T10:30:00Z",
      "username": "john_doe",
      "email": "john@example.com",
      "full_name": "John Doe",
      "bio": "Crypto enthusiast"
    }
  ],
  "total": 150,
  "limit": 20,
  "offset": 0
}
```

---

### 7.4 Get User Following
**GET** `/following/{userId}`

**Query Parameters:**
- `limit` (optional): Default `50`
- `offset` (optional): Default `0`

**Example Request:**
```
GET https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/following/1?limit=20
```

**Response 200:**
```json
{
  "items": [
    {
      "follower_id": 123,
      "user_id": 1,
      "trader_id": 5,
      "followed_at": "2025-11-13T10:30:00Z",
      "trader_name": "ProTrader123",
      "trader_bio": "Professional forex trader",
      "rating": 4.5,
      "total_trades": 250
    }
  ],
  "total": 12,
  "limit": 20,
  "offset": 0
}
```

---

### 7.5 Check Follow Status
**GET** `/follow/status`

**Query Parameters:**
- `user_id` (required)
- `trader_id` (required)

**Example Request:**
```
GET https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/follow/status?user_id=1&trader_id=5
```

**Response 200 - Following:**
```json
{
  "is_following": true,
  "follower_id": 123,
  "followed_at": "2025-11-13T10:30:00Z"
}
```

**Response 200 - Not Following:**
```json
{
  "is_following": false,
  "follower_id": null
}
```

---

## 8. Assets & Countries

### 8.1 List Assets
**GET** `/assets`

**Example Request:**
```
GET https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/assets
```

**Response 200:**
```json
{
  "items": [
    {
      "asset_id": 1,
      "asset_name": "EUR/USD",
      "asset_type_id": 2
    },
    {
      "asset_id": 3,
      "asset_name": "Bitcoin",
      "asset_type_id": 1
    }
  ]
}
```

---

### 8.2 List Countries
**GET** `/countries`

**Example Request:**
```
GET https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/countries
```

**Response 200:**
```json
{
  "items": [
    {
      "country_id": 1,
      "country_name": "United States",
      "country_code": "US"
    }
  ]
}
```

---

## 9. Debug

### 9.1 List All Database Tables
**GET** `/debug/tables`

**Example Request:**
```
GET https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/debug/tables
```

**Response 200:**
```json
{
  "user": [
    {
      "column_name": "user_id",
      "data_type": "integer",
      "is_nullable": "NO"
    },
    {
      "column_name": "username",
      "data_type": "character varying",
      "is_nullable": "YES"
    }
  ],
  "trade": [...],
  "follower": [...]
}
```

---

## WebSocket API

**WebSocket URL:** `wss://ypc51240p8.execute-api.us-east-1.amazonaws.com/$default`

### Authentication
Use query parameters (React Native compatible):
```
wss://ypc51240p8.execute-api.us-east-1.amazonaws.com/$default?token=YOUR_JWT_TOKEN
```

### Subscribe to Channel
**Action:** `subscribe`

```json
{
  "action": "subscribe",
  "channel_id": 6
}
```

### Unsubscribe from Channel
**Action:** `unsubscribe`

```json
{
  "action": "unsubscribe",
  "channel_id": 6
}
```

### Real-Time Notifications

**New Trade:**
```json
{
  "type": "new_trade",
  "trade": {
    "trade_id": 89,
    "channel_id": 6,
    "action": "BUY",
    "status_id": 1,
    "status_name": "Active",
    "asset_id": 3,
    "asset_name": "Bitcoin",
    "asset_type_id": 1,
    "asset_type_name": "Cryptocurrency",
    "trade_type_id": 2,
    "trade_type_name": "Swing Trade",
    "details": [
      {
        "trade_details_id": 1,
        "take_profit": "50000.00",
        "status_id": 1,
        "status_name": "Active"
      }
    ]
  }
}
```

**Trade Update:**
```json
{
  "type": "trade_update",
  "trade": { ... }
}
```

**New Message:**
```json
{
  "type": "new_message",
  "message": {
    "message_id": 15,
    "channel_id": 6,
    "content": "Great trade!",
    "created_at": "2025-11-13T17:20:00Z"
  }
}
```

---

## Postman Collection Import

You can import this as a Postman collection by creating a new collection and adding these requests manually, or use the following structure:

```json
{
  "info": {
    "name": "SafeTrade API",
    "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"
  },
  "variable": [
    {
      "key": "baseUrl",
      "value": "https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com"
    }
  ]
}
```

---

## Common HTTP Status Codes

- **200 OK** - Request successful
- **201 Created** - Resource created successfully
- **204 No Content** - Successful deletion
- **400 Bad Request** - Invalid parameters
- **404 Not Found** - Resource not found
- **409 Conflict** - Resource conflict (e.g., already following)
- **500 Internal Server Error** - Server error

---

**Last Updated:** November 13, 2025
**API Version:** 1.0
**Environment:** Development
