-- Migration: Add Trade Qualification System
-- Date: 2025-11-26
-- Description: Adds columns and tables for automated trade qualification based on real-time prices

-- ============================================================================
-- STEP 1: Add columns to `trade` table
-- ============================================================================

ALTER TABLE trade
  ADD COLUMN IF NOT EXISTS qualified_at timestamptz NULL,
  ADD COLUMN IF NOT EXISTS last_evaluated_price numeric(18,8) NULL,
  ADD COLUMN IF NOT EXISTS reached_tp_count integer NOT NULL DEFAULT 0;

COMMENT ON COLUMN trade.qualified_at IS 'Timestamp when trade was first evaluated by qualification system';
COMMENT ON COLUMN trade.last_evaluated_price IS 'Last price used to evaluate this trade';
COMMENT ON COLUMN trade.reached_tp_count IS 'Number of take profits that have been reached';

-- ============================================================================
-- STEP 2: Add columns to `trade_details` table
-- ============================================================================

ALTER TABLE trade_details
  ADD COLUMN IF NOT EXISTS reached_at timestamptz NULL,
  ADD COLUMN IF NOT EXISTS reached_price numeric(18,8) NULL;

COMMENT ON COLUMN trade_details.reached_at IS 'Timestamp when this take profit was reached';
COMMENT ON COLUMN trade_details.reached_price IS 'Exact price when this take profit was reached';

-- ============================================================================
-- STEP 3: Create trade_qualification_event table for audit trail
-- ============================================================================

CREATE TABLE IF NOT EXISTS trade_qualification_event (
  event_id bigserial PRIMARY KEY,
  trade_id bigint NOT NULL REFERENCES trade(trade_id) ON DELETE CASCADE,
  event_type varchar(30) NOT NULL CHECK (event_type IN (
    'ENTRY_HIT',
    'TP_REACHED', 
    'TRADE_WIN',
    'TRADE_CLOSED',
    'TRADE_LOSS',
    'NOT_STARTED'
  )),
  trade_details_id bigint NULL REFERENCES trade_details(trade_details_id) ON DELETE SET NULL,
  observed_price numeric(18,8) NOT NULL,
  previous_trade_status smallint NULL REFERENCES status(status_id),
  new_trade_status smallint NOT NULL REFERENCES status(status_id),
  metadata jsonb NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

-- Indexes for efficient querying
CREATE INDEX IF NOT EXISTS idx_tqe_trade_id ON trade_qualification_event(trade_id);
CREATE INDEX IF NOT EXISTS idx_tqe_created_at ON trade_qualification_event(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_tqe_event_type ON trade_qualification_event(event_type);
CREATE INDEX IF NOT EXISTS idx_tqe_trade_created ON trade_qualification_event(trade_id, created_at DESC);

COMMENT ON TABLE trade_qualification_event IS 'Audit trail of all trade qualification events';
COMMENT ON COLUMN trade_qualification_event.metadata IS 'Additional context (e.g., {reached_count: 2, total_tps: 3})';

-- ============================================================================
-- STEP 4: Add index on trade.status_id for fast filtering of active trades
-- ============================================================================

CREATE INDEX IF NOT EXISTS idx_trade_status_asset ON trade(status_id, asset_id) 
  WHERE status_id IN (3, 4); -- IN PROGRESS and NOT STARTED

CREATE INDEX IF NOT EXISTS idx_trade_asset_active ON trade(asset_id, status_id, trade_id)
  WHERE status_id IN (3, 4);

COMMENT ON INDEX idx_trade_status_asset IS 'Fast lookup for active trades by status and asset';
COMMENT ON INDEX idx_trade_asset_active IS 'Optimized for price evaluator queries';

-- ============================================================================
-- STEP 5: Add index on trade_details for fast TP lookups
-- ============================================================================

CREATE INDEX IF NOT EXISTS idx_trade_details_status ON trade_details(trade_id, status_id, take_profit);

COMMENT ON INDEX idx_trade_details_status IS 'Fast lookup for unreached TPs per trade';

-- ============================================================================
-- STEP 6: Update existing trades to default status (optional, run if needed)
-- ============================================================================

-- Set existing trades without status to IN PROGRESS (3) if they have an entry price
-- UPDATE trade 
-- SET status_id = 3
-- WHERE status_id IS NULL OR status_id NOT IN (1,2,3,4,5);

-- Set existing trade_details without status to NOT REACHED (7)
-- UPDATE trade_details
-- SET status_id = 7
-- WHERE status_id IS NULL OR status_id NOT IN (6,7);

-- ============================================================================
-- VERIFICATION QUERIES (optional - comment out in production)
-- ============================================================================

-- Check new columns exist
SELECT 
  column_name, 
  data_type, 
  is_nullable,
  column_default
FROM information_schema.columns 
WHERE table_name = 'trade' 
  AND column_name IN ('qualified_at', 'last_evaluated_price', 'reached_tp_count')
ORDER BY column_name;

-- Check trade_qualification_event table
SELECT 
  table_name,
  (SELECT count(*) FROM trade_qualification_event) as row_count
FROM information_schema.tables
WHERE table_name = 'trade_qualification_event';

-- Check indexes created
SELECT 
  indexname,
  indexdef
FROM pg_indexes
WHERE tablename IN ('trade', 'trade_details', 'trade_qualification_event')
  AND indexname LIKE '%qualification%' OR indexname LIKE '%tqe%' OR indexname LIKE '%asset_active%'
ORDER BY tablename, indexname;
