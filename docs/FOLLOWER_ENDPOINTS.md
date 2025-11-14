# Follower System - Endpoints Documentation

## Overview
Sistema de seguimiento de traders con soft delete (is_active) y auditoría completa en tabla `follower_history`.

**Base URL:** https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com

---

## Endpoints

### 1. Follow Trader
Seguir a un trader (crea nueva relación o reactiva una existente).

**Endpoint:** `POST /follow`

**Body:**
```json
{
  "user_id": 1,
  "trader_id": 5
}
```

**Responses:**

**201 Created** - Nueva relación creada:
```json
{
  "message": "Ahora sigues a este trader",
  "follower_id": 123,
  "action": "created"
}
```

**200 OK** - Relación reactivada:
```json
{
  "message": "Ahora sigues a este trader nuevamente",
  "follower_id": 123,
  "action": "reactivated"
}
```

**409 Conflict** - Ya está siguiendo:
```json
{
  "message": "Ya estás siguiendo a este trader"
}
```

**400 Bad Request** - Parámetros faltantes:
```json
{
  "message": "user_id y trader_id son requeridos"
}
```

---

### 2. Unfollow Trader
Dejar de seguir a un trader (soft delete - marca como inactivo).

**Endpoint:** `POST /unfollow`

**Body:**
```json
{
  "user_id": 1,
  "trader_id": 5
}
```

**Responses:**

**200 OK** - Unfollowed exitoso:
```json
{
  "message": "Has dejado de seguir a este trader",
  "follower_id": 123
}
```

**404 Not Found** - No existe relación activa:
```json
{
  "message": "No estás siguiendo a este trader"
}
```

**400 Bad Request** - Parámetros faltantes:
```json
{
  "message": "user_id y trader_id son requeridos"
}
```

---

### 3. Get Trader Followers
Obtener lista de seguidores activos de un trader con información de usuario.

**Endpoint:** `GET /followers/{traderId}`

**Path Parameters:**
- `traderId` (int): ID del trader

**Query Parameters:**
- `limit` (optional, default: 50): Número máximo de resultados
- `offset` (optional, default: 0): Offset para paginación

**Example:**
```
GET /followers/5?limit=20&offset=0
```

**Response 200 OK:**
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

### 4. Get User Following
Obtener lista de traders que sigue un usuario.

**Endpoint:** `GET /following/{userId}`

**Path Parameters:**
- `userId` (int): ID del usuario

**Query Parameters:**
- `limit` (optional, default: 50): Número máximo de resultados
- `offset` (optional, default: 0): Offset para paginación

**Example:**
```
GET /following/1?limit=20&offset=0
```

**Response 200 OK:**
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

### 5. Check Follow Status
Verificar si un usuario está siguiendo a un trader específico.

**Endpoint:** `GET /follow/status`

**Query Parameters:**
- `user_id` (required): ID del usuario
- `trader_id` (required): ID del trader

**Example:**
```
GET /follow/status?user_id=1&trader_id=5
```

**Response 200 OK - Is Following:**
```json
{
  "is_following": true,
  "follower_id": 123,
  "followed_at": "2025-11-13T10:30:00Z"
}
```

**Response 200 OK - Not Following:**
```json
{
  "is_following": false,
  "follower_id": null
}
```

**400 Bad Request** - Parámetros faltantes:
```json
{
  "message": "user_id y trader_id son requeridos"
}
```

---

## Database Schema

### follower table
```sql
CREATE TABLE follower (
  follower_id SERIAL PRIMARY KEY,
  user_id INT NOT NULL REFERENCES "user"(user_id),
  trader_id INT NOT NULL REFERENCES trader(trader_id),
  is_active BOOLEAN DEFAULT true,
  created_at TIMESTAMP DEFAULT NOW(),
  updated_at TIMESTAMP DEFAULT NOW()
);
```

### follower_history table (Audit)
```sql
CREATE TABLE follower_history (
  history_id SERIAL PRIMARY KEY,
  user_id INT NOT NULL REFERENCES "user"(user_id),
  trader_id INT NOT NULL REFERENCES trader(trader_id),
  action VARCHAR(10) NOT NULL CHECK (action IN ('follow', 'unfollow')),
  created_at TIMESTAMP DEFAULT NOW()
);
```

**Note:** Cada acción (follow/unfollow) se registra en `follower_history` para analytics y detección de spam.

---

## Indexes

```sql
-- Performance para queries de followers activos
CREATE INDEX idx_follower_active 
ON follower(user_id, trader_id) 
WHERE is_active = true;

-- Buscar seguidores de un trader
CREATE INDEX idx_follower_followed_active 
ON follower(trader_id) 
WHERE is_active = true;

-- Historial por usuario
CREATE INDEX idx_follower_history_follower 
ON follower_history(user_id, created_at DESC);

-- Historial por trader
CREATE INDEX idx_follower_history_followed 
ON follower_history(trader_id, created_at DESC);

-- Analytics (pares user-trader)
CREATE INDEX idx_follower_history_pair 
ON follower_history(user_id, trader_id, created_at DESC);
```

---

## Common Queries

### Count Active Followers
```sql
SELECT COUNT(*) 
FROM follower 
WHERE trader_id = ? AND is_active = true;
```

### Detect Spam (users who follow/unfollow frequently)
```sql
SELECT user_id, COUNT(*) as total_actions
FROM follower_history
GROUP BY user_id
ORDER BY total_actions DESC
LIMIT 10;
```

### User's Follow History
```sql
SELECT * FROM follower_history 
WHERE user_id = ? 
ORDER BY created_at DESC;
```

---

## Implementation Notes

1. **Soft Delete:** Registros nunca se eliminan, solo se marca `is_active = false`
2. **Audit Trail:** Cada follow/unfollow se registra en `follower_history`
3. **Reactivation:** Si un usuario vuelve a seguir, se actualiza `is_active = true`
4. **Performance:** Índices parciales (`WHERE is_active = true`) optimizan queries
5. **Analytics Ready:** Tabla de historial permite detectar patrones de spam

---

**Created:** November 13, 2025
**Status:** Deployed to production (dev environment)
