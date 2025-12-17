-- Add PnL percentage column to trade table
-- Stores percentage gain/loss on trade close. Positive for gains, negative for losses.
-- Nullable for legacy trades or when not applicable.

ALTER TABLE public."trade"
ADD COLUMN IF NOT EXISTS pnl_percent numeric(9,4) NULL;