-- Add portfolio_impact column to trade table
-- Stores the real impact on the trader's total portfolio based on stake allocation
-- and trade outcome, using Isolated Margin (aggressive risk) logic.
--
-- Business Rules:
--   - Winner trades (Take Profit reached): impact = stake% * (pnl_percent / 100)
--   - Loser trades (Stop Loss hit): impact = -stake% (assume total loss of allocated stake)
--   - Closed manually: impact computed based on actual pnl_percent at close time
--
-- Example:
--   - Stake 20%, ROI +50% → Portfolio grows +10%
--   - Stake 20%, Stop Loss hit → Portfolio decreases -20%

ALTER TABLE public.trade
ADD COLUMN IF NOT EXISTS portfolio_impact NUMERIC(9, 4) NULL;

COMMENT ON COLUMN public.trade.portfolio_impact IS 
'Real impact on trader portfolio (%). Calculated as: 
- Winner: stake% * (pnl% / 100)
- Loser (SL): -stake% (total loss assumption)
- Closed: stake% * (pnl% / 100) based on actual close price';
