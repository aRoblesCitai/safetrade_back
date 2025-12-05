-- Add entry_hit_at column to trade table if it doesn't exist
-- This tracks when a NOT_STARTED trade's entry price was hit

DO $$
BEGIN
    -- Add entry_hit_at column
    IF NOT EXISTS (
        SELECT 1 
        FROM information_schema.columns 
        WHERE table_name = 'trade' 
        AND column_name = 'entry_hit_at'
    ) THEN
        ALTER TABLE trade 
        ADD COLUMN entry_hit_at TIMESTAMP;
        
        RAISE NOTICE 'Added entry_hit_at column to trade table';
    ELSE
        RAISE NOTICE 'entry_hit_at column already exists';
    END IF;
END $$;

-- Verify the change
SELECT column_name, data_type 
FROM information_schema.columns 
WHERE table_name = 'trade' 
AND column_name IN ('entry_hit_at', 'qualified_at', 'last_evaluated_price')
ORDER BY column_name;
