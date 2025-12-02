CREATE TABLE user_read_item (
    user_read_item_id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES "user"(user_id) ON DELETE CASCADE,
    item_id INTEGER NOT NULL,
    item_type VARCHAR(16) NOT NULL CHECK (item_type IN ('trade', 'message')),
    read_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
    channel_id INTEGER,
    UNIQUE (user_id, item_type, item_id)
);

-- Índice para consultas rápidas por usuario y tipo
CREATE INDEX idx_user_read_item_user_type ON user_read_item (user_id, item_type);

-- Índice para contar pendientes por canal (si usas channel_id)
CREATE INDEX idx_user_read_item_channel ON user_read_item (user_id, channel_id, item_type);

-- Índice para buscar por item (útil para batch updates)
CREATE INDEX idx_user_read_item_item ON user_read_item (item_type, item_id);
