-- Migración para permitir suscripciones a múltiples canales
-- Ejecutar esto en la base de datos PostgreSQL

-- Paso 1: Eliminar la primary key actual si existe
ALTER TABLE ws_connections DROP CONSTRAINT IF EXISTS ws_connections_pkey;

-- Paso 2: Eliminar constraint único de connection_id si existe
ALTER TABLE ws_connections DROP CONSTRAINT IF EXISTS ws_connections_connection_id_key;

-- Paso 3: Eliminar filas sin channel_id (conexiones que nunca se suscribieron)
DELETE FROM ws_connections WHERE channel_id IS NULL;

-- Paso 4: Hacer channel_id NOT NULL (necesario para PRIMARY KEY)
ALTER TABLE ws_connections ALTER COLUMN channel_id SET NOT NULL;

-- Paso 5: Crear PRIMARY KEY compuesta (connection_id, channel_id)
-- Esto permite que una conexión tenga múltiples suscripciones
ALTER TABLE ws_connections ADD PRIMARY KEY (connection_id, channel_id);

-- Paso 6: Crear índices para optimizar búsquedas
CREATE INDEX IF NOT EXISTS idx_ws_connections_channel_id ON ws_connections(channel_id);
CREATE INDEX IF NOT EXISTS idx_ws_connections_connection_id ON ws_connections(connection_id);
CREATE INDEX IF NOT EXISTS idx_ws_connections_last_ping ON ws_connections(last_ping);

-- Verificar la estructura final
\d ws_connections

-- Ejemplo de uso después de la migración:
-- Una conexión puede tener múltiples registros, uno por cada canal:
-- 
-- connection_id | user_id | channel_id | connected_at        | last_ping
-- --------------|---------|------------|---------------------|--------------------
-- abc123        | user1   | 1          | 2025-11-10 10:00:00 | 2025-11-10 10:05:00
-- abc123        | user1   | 5          | 2025-11-10 10:01:00 | 2025-11-10 10:05:00
-- abc123        | user1   | 10         | 2025-11-10 10:02:00 | 2025-11-10 10:05:00
