-- ============================================
-- SQL Script: Configuración inicial para Apple & Google In-App Purchases
-- ============================================
-- Propósito: Preparar la base de datos con productos de ejemplo
--            y datos necesarios para testing de suscripciones.
--
-- Uso: psql -h <host> -U <user> -d <database> -f setup_apple_products.sql
-- ============================================

-- 1. Verificar que existen las columnas apple_product_id y google_product_id en product
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_name = 'product' AND column_name = 'apple_product_id'
    ) THEN
        ALTER TABLE product ADD COLUMN apple_product_id VARCHAR(255);
        RAISE NOTICE 'Columna apple_product_id agregada a la tabla product';
    ELSE
        RAISE NOTICE 'Columna apple_product_id ya existe en la tabla product';
    END IF;
    
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_name = 'product' AND column_name = 'google_product_id'
    ) THEN
        ALTER TABLE product ADD COLUMN google_product_id VARCHAR(255);
        RAISE NOTICE 'Columna google_product_id agregada a la tabla product';
    ELSE
        RAISE NOTICE 'Columna google_product_id ya existe en la tabla product';
    END IF;
END $$;

-- 2. Verificar columnas en access para suscripciones de Apple
DO $$
BEGIN
    -- original_transaction_id
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_name = 'access' AND column_name = 'original_transaction_id'
    ) THEN
        ALTER TABLE access ADD COLUMN original_transaction_id VARCHAR(255);
        CREATE INDEX idx_access_original_trans_id ON access(original_transaction_id);
        RAISE NOTICE 'Columna original_transaction_id agregada a access';
    END IF;
    
    -- platform
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_name = 'access' AND column_name = 'platform'
    ) THEN
        ALTER TABLE access ADD COLUMN platform VARCHAR(50);
        RAISE NOTICE 'Columna platform agregada a access';
    END IF;
    
    -- auto_renew_status
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_name = 'access' AND column_name = 'auto_renew_status'
    ) THEN
        ALTER TABLE access ADD COLUMN auto_renew_status BOOLEAN DEFAULT true;
        RAISE NOTICE 'Columna auto_renew_status agregada a access';
    END IF;
END $$;

-- 3. Insertar productos de ejemplo para Apple StoreKit y Google Play
-- Nota: Cada producto tiene IDs para ambas plataformas

-- Productos de suscripción mensual
INSERT INTO product (product_name, product_type, price, apple_product_id, google_product_id, created_at, updated_at)
VALUES 
    ('Trader 1 - Monthly Subscription', 'subscription', 9.99, 'com.safetrade.trader1.monthly', 'trader1_monthly', NOW(), NOW()),
    ('Trader 2 - Monthly Subscription', 'subscription', 14.99, 'com.safetrade.trader2.monthly', 'trader2_monthly', NOW(), NOW()),
    ('Trader 3 - Monthly Subscription', 'subscription', 19.99, 'com.safetrade.trader3.monthly', 'trader3_monthly', NOW(), NOW()),
    ('Trader 4 - Monthly Subscription', 'subscription', 24.99, 'com.safetrade.trader4.monthly', 'trader4_monthly', NOW(), NOW()),
    ('Trader 5 - Monthly Subscription', 'subscription', 29.99, 'com.safetrade.trader5.monthly', 'trader5_monthly', NOW(), NOW())
ON CONFLICT DO NOTHING;

-- Productos de suscripción anual (descuento ~20%)
INSERT INTO product (product_name, product_type, price, apple_product_id, google_product_id, created_at, updated_at)
VALUES 
    ('Trader 1 - Yearly Subscription', 'subscription', 95.99, 'com.safetrade.trader1.yearly', 'trader1_yearly', NOW(), NOW()),
    ('Trader 2 - Yearly Subscription', 'subscription', 143.99, 'com.safetrade.trader2.yearly', 'trader2_yearly', NOW(), NOW()),
    ('Trader 3 - Yearly Subscription', 'subscription', 191.99, 'com.safetrade.trader3.yearly', 'trader3_yearly', NOW(), NOW()),
    ('Trader 4 - Yearly Subscription', 'subscription', 239.99, 'com.safetrade.trader4.yearly', 'trader4_yearly', NOW(), NOW()),
    ('Trader 5 - Yearly Subscription', 'subscription', 287.99, 'com.safetrade.trader5.yearly', 'trader5_yearly', NOW(), NOW())
ON CONFLICT DO NOTHING;

-- Productos consumibles (compra única de un trade)
INSERT INTO product (product_name, product_type, price, apple_product_id, google_product_id, created_at, updated_at)
VALUES 
    ('Single Trade Access', 'consumable', 4.99, 'com.safetrade.single_trade', 'single_trade', NOW(), NOW()),
    ('Premium Trade Pack (5 trades)', 'consumable', 19.99, 'com.safetrade.trade_pack_5', 'trade_pack_5', NOW(), NOW()),
    ('Ultimate Trade Pack (20 trades)', 'consumable', 69.99, 'com.safetrade.trade_pack_20', 'trade_pack_20', NOW(), NOW())
ON CONFLICT DO NOTHING;

-- 4. Verificar que existen los status necesarios
INSERT INTO status (status_id, status_name, created_at, updated_at)
VALUES 
    (1, 'Active', NOW(), NOW()),
    (2, 'Expired', NOW(), NOW()),
    (3, 'Refunded', NOW(), NOW()),
    (4, 'Pending', NOW(), NOW()),
    (5, 'Closed', NOW(), NOW())
ON CONFLICT (status_id) DO UPDATE 
SET status_name = EXCLUDED.status_name,
    updated_at = NOW();

-- 5. Crear tabla de log para notificaciones de Apple (opcional pero recomendado)
CREATE TABLE IF NOT EXISTS apple_notifications_log (
    log_id SERIAL PRIMARY KEY,
    notification_uuid VARCHAR(255) UNIQUE NOT NULL,
    notification_type VARCHAR(50) NOT NULL,
    original_transaction_id VARCHAR(255),
    product_id VARCHAR(255),
    raw_payload JSONB,
    processed_at TIMESTAMP DEFAULT NOW(),
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_apple_notif_uuid ON apple_notifications_log(notification_uuid);
CREATE INDEX IF NOT EXISTS idx_apple_notif_original_tx ON apple_notifications_log(original_transaction_id);

-- 6. Crear usuario de prueba (ajustar cognito_sub según tu entorno)
-- NOTA: Este es solo un ejemplo, ajusta los valores según tus necesidades
INSERT INTO public."user" (
    cognito_sub, 
    email, 
    nickname, 
    name, 
    last_name, 
    created_at, 
    updated_at
)
VALUES (
    'a1b2c3d4-e5f6-7890-abcd-ef1234567890',  -- cognito_sub de ejemplo
    'test.apple@safetrade.com',
    'AppleTestUser',
    'Apple',
    'Test User',
    NOW(),
    NOW()
)
ON CONFLICT (cognito_sub) DO NOTHING;

-- 7. Verificar configuración
SELECT 
    'Products with Apple IDs' AS check_type,
    COUNT(*) AS count,
    STRING_AGG(DISTINCT product_type, ', ') AS types
FROM product 
WHERE apple_product_id IS NOT NULL

UNION ALL

SELECT 
    'Status records' AS check_type,
    COUNT(*) AS count,
    STRING_AGG(status_name, ', ') AS types
FROM status
WHERE status_id IN (1, 2, 3, 4)

UNION ALL

SELECT 
    'Test users' AS check_type,
    COUNT(*) AS count,
    STRING_AGG(email, ', ') AS types
FROM public."user"
WHERE email LIKE '%test%';

-- 8. Mostrar resumen de productos configurados
SELECT 
    product_id,
    product_name,
    product_type,
    price,
    apple_product_id
FROM product
WHERE apple_product_id IS NOT NULL
ORDER BY product_type, price;

-- ============================================
-- Notas de Configuración
-- ============================================

-- IMPORTANTE: Después de ejecutar este script:
--
-- 1. Verifica que los productos en App Store Connect coincidan con los apple_product_id aquí definidos
--
-- 2. Configura los trader_id en los canales:
--    UPDATE channel SET trader_id = 1 WHERE channel_id = 1;
--    UPDATE channel SET trader_id = 2 WHERE channel_id = 2;
--    -- etc...
--
-- 3. En App Store Connect, configura el webhook:
--    URL: https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/apple/notifications
--    Version: V2
--
-- 4. En tu app iOS, al hacer compras, configura appAccountToken con el cognito_sub:
--    .appAccountToken(UUID(uuidString: cognitoSub)!)
--
-- 5. Testing:
--    - Usa Sandbox testers en App Store Connect
--    - Haz compras de prueba desde TestFlight
--    - Monitorea logs: aws logs tail /aws/lambda/safetrade-CrudFunction-... --follow
--
-- ============================================
