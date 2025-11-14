-- =====================================================
-- Follower System: Soft Delete + Audit History
-- =====================================================

-- 1. Agregar columna is_active a tabla follower existente
ALTER TABLE follower 
ADD COLUMN IF NOT EXISTS is_active BOOLEAN DEFAULT true;

-- 2. Agregar columna updated_at si no existe
ALTER TABLE follower 
ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP DEFAULT NOW();

-- 3. Crear índice para queries de followers activos (performance)
CREATE INDEX IF NOT EXISTS idx_follower_active 
ON follower(user_id, trader_id) 
WHERE is_active = true;

-- 4. Crear índice para buscar por trader_id (listar seguidores)
CREATE INDEX IF NOT EXISTS idx_follower_followed_active 
ON follower(trader_id) 
WHERE is_active = true;

-- 5. Crear tabla de auditoría para historial completo
CREATE TABLE IF NOT EXISTS follower_history (
    history_id SERIAL PRIMARY KEY,
    user_id INT NOT NULL,
    trader_id INT NOT NULL,
    action VARCHAR(10) NOT NULL CHECK (action IN ('follow', 'unfollow')),
    created_at TIMESTAMP DEFAULT NOW(),
    
    -- Foreign keys (opcional, depende de tu schema)
    CONSTRAINT fk_follower_history_follower 
        FOREIGN KEY (user_id) 
        REFERENCES "user"(user_id) 
        ON DELETE CASCADE,
    
    CONSTRAINT fk_follower_history_followed 
        FOREIGN KEY (trader_id) 
        REFERENCES "trader"(trader_id) 
        ON DELETE CASCADE
);

-- 6. Índice para buscar historial por usuario
CREATE INDEX IF NOT EXISTS idx_follower_history_follower 
ON follower_history(user_id, created_at DESC);

-- 7. Índice para buscar historial por trader seguido
CREATE INDEX IF NOT EXISTS idx_follower_history_followed 
ON follower_history(trader_id, created_at DESC);

-- 8. Índice compuesto para analytics (quién siguió a quién)
CREATE INDEX IF NOT EXISTS idx_follower_history_pair 
ON follower_history(user_id, trader_id, created_at DESC);

-- =====================================================
-- Queries útiles para verificar
-- =====================================================

-- Contar followers activos de un trader
-- SELECT COUNT(*) FROM follower WHERE trader_id = ? AND is_active = true;

-- Listar todos los seguidores activos de un trader
-- SELECT u.* FROM follower f
-- JOIN "user" u ON f.user_id = u.user_id
-- WHERE f.trader_id = ? AND f.is_active = true;

-- Historial completo de follows/unfollows de un usuario
-- SELECT * FROM follower_history 
-- WHERE user_id = ? 
-- ORDER BY created_at DESC;

-- Usuarios que más siguen/dejan de seguir (posible spam)
-- SELECT user_id, COUNT(*) as total_actions
-- FROM follower_history
-- GROUP BY user_id
-- ORDER BY total_actions DESC
-- LIMIT 10;

-- =====================================================
-- Migración de datos existentes (si ya tienes followers)
-- =====================================================

-- Marcar todos los followers existentes como activos
UPDATE follower SET is_active = true WHERE is_active IS NULL;

-- Crear registros iniciales en historial para followers existentes
-- INSERT INTO follower_history (user_id, trader_id, action)
-- SELECT user_id, trader_id, 'follow'
-- FROM follower
-- WHERE is_active = true;
