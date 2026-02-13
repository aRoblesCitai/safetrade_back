"""
Trader statistics endpoints - performance metrics and analytics.
"""
from datetime import datetime, timedelta
from decimal import Decimal
import json
from db import fetch_all, execute_returning
from utils import resp
from schemas import TraderStatistics, TraderStatisticsQuery


def _get_period_dates(period: str, reference_date: datetime = None):
    """Calculate period start and end dates based on period type."""
    if reference_date is None:
        reference_date = datetime.utcnow()
    
    if period == "WEEKLY":
        # Current week (Monday to Sunday)
        days_since_monday = reference_date.weekday()
        period_start = reference_date - timedelta(days=days_since_monday)
        period_end = period_start + timedelta(days=6, hours=23, minutes=59, seconds=59)
    elif period == "MONTHLY":
        # Current month
        period_start = reference_date.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        # Compute first day of next month
        if period_start.month == 12:
            next_month_start = period_start.replace(year=period_start.year + 1, month=1)
        else:
            next_month_start = period_start.replace(month=period_start.month + 1)
        period_end = next_month_start - timedelta(seconds=1)
    elif period == "QUARTERLY":
        # Current quarter
        q_index = (reference_date.month - 1) // 3
        q_start_month = q_index * 3 + 1
        period_start = reference_date.replace(month=q_start_month, day=1, hour=0, minute=0, second=0, microsecond=0)
        # Add 3 months to get next quarter start
        year = period_start.year
        month = period_start.month + 3
        if month > 12:
            year += 1
            month -= 12
        next_q_start = period_start.replace(year=year, month=month)
        period_end = next_q_start - timedelta(seconds=1)
    elif period == "ANNUAL":
        # Current year
        period_start = reference_date.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
        period_end = period_start.replace(year=period_start.year + 1) - timedelta(seconds=1)
    else:
        raise ValueError(f"Invalid period: {period}")
    
    return period_start, period_end


def _calculate_max_drawdown(pnl_values: list[Decimal]) -> Decimal:
    """
    Calculate maximum drawdown from a series of PnL percentages.
    Drawdown is the peak-to-trough decline during a specific period.
    """
    if not pnl_values or len(pnl_values) == 0:
        return Decimal('0')
    
    max_drawdown = Decimal('0')
    cumulative_return = Decimal('1')  # Start with 1.0 (100%)
    peak_cumulative = Decimal('1')
    
    for pnl in pnl_values:
        # Convert PnL% to multiplier (e.g., 10% = 1.10, -5% = 0.95)
        multiplier = (Decimal('100') + pnl) / Decimal('100')
        cumulative_return = cumulative_return * multiplier
        
        # Update peak if current value is higher
        if cumulative_return > peak_cumulative:
            peak_cumulative = cumulative_return
        
        # Calculate drawdown from peak
        if peak_cumulative > 0:
            drawdown = (peak_cumulative - cumulative_return) / peak_cumulative * Decimal('100')
            if drawdown > max_drawdown:
                max_drawdown = drawdown
    
    return max_drawdown


def get_trader_statistics(event, qs, params):
    """
    Get trader performance statistics with period-based filtering and pagination.
    
    Query Parameters:
    - trader_id: Optional, filter by single trader
    - period: WEEKLY|MONTHLY|QUARTERLY|ANNUAL (default: MONTHLY)
    - limit: Pagination limit (1-100, default 50)
    - after_id: Cursor ID for pagination
    - after_timestamp: Cursor timestamp for pagination
    
    Returns:
        - List of trader statistics with pagination metadata. For each trader:
            - trader_id: int
            - username: str
            - period: str
            - total_pnl_percent: Decimal (sum of pnl_percent in period)
            - total_portfolio_impact_percent: Decimal (sum of portfolio_impact in period)
            - winning_trades: int
            - losing_trades: int
            - total_trades: int
            - avg_win_percent: Decimal | null
            - avg_loss_percent: Decimal | null
            - avg_portfolio_impact_percent: Decimal | null
            - max_drawdown_percent: Decimal
            - period_start: datetime
            - period_end: datetime
    """
    try:
        # Parse query parameters (flat dict)
        query_params = TraderStatisticsQuery(
            limit=int(qs.get('limit', 50)) if qs.get('limit') is not None else 50,
            after_timestamp=qs.get('after_timestamp'),
            after_id=qs.get('after_id'),
            trader_id=int(qs['trader_id']) if qs.get('trader_id') is not None else None,
            period=(qs.get('period') or 'MONTHLY').upper()
        )
    except ValueError as e:
        return resp(400, {'message': f'Invalid parameters: {str(e)}'})
    
    try:
        # Get period dates
        period_start, period_end = _get_period_dates(query_params.period)
        
        # Build base query
        base_query = """
            SELECT 
                tr.trader_id as trader_id,
                COALESCE(u.nickname, 'Unknown') as username,
                COUNT(*) FILTER (WHERE t.pnl_percent > 0) as winning_trades,
                COUNT(*) FILTER (WHERE t.pnl_percent < 0) as losing_trades,
                COUNT(*) as total_trades,
                SUM(t.pnl_percent) as total_pnl_percent,
                COALESCE(SUM(t.portfolio_impact), 0) as total_portfolio_impact_percent,
                AVG(t.pnl_percent) FILTER (WHERE t.pnl_percent > 0) as avg_win_percent,
                AVG(t.pnl_percent) FILTER (WHERE t.pnl_percent < 0) as avg_loss_percent,
                AVG(t.portfolio_impact) as avg_portfolio_impact_percent,
                ARRAY_AGG(t.pnl_percent ORDER BY t.updated_at) as pnl_values
            FROM public.trade t
            LEFT JOIN public.channel ch ON t.channel_id = ch.channel_id
            LEFT JOIN public.trader tr ON ch.trader_id = tr.trader_id
            LEFT JOIN public."user" u ON tr.user_id = u.user_id
            WHERE t.status_id = 5  -- CLOSED status
                AND t.pnl_percent IS NOT NULL
                AND t.updated_at >= %s
                AND t.updated_at <= %s
        """
        
        params_list = [period_start, period_end]
        
        # Add trader_id filter if specified
        if query_params.trader_id:
            base_query += " AND tr.trader_id = %s"
            params_list.append(query_params.trader_id)
        
        # Add GROUP BY clause
        base_query += """
            GROUP BY tr.trader_id, u.nickname
            ORDER BY tr.trader_id ASC
            LIMIT %s
        """
        
        params_list.append(query_params.limit + 1)
        
        # Execute query
        rows = fetch_all(base_query, tuple(params_list))
        
        # Parse results and calculate max drawdown
        stats_list = []
        has_more = len(rows) > query_params.limit
        rows = rows[:query_params.limit]
        
        for row in rows:
            pnl_values = row.get('pnl_values') or []
            max_drawdown = _calculate_max_drawdown([Decimal(str(v)) for v in pnl_values if v is not None])
            
            stat = TraderStatistics(
                trader_id=row['trader_id'],
                username=row['username'],
                period=query_params.period,
                total_pnl_percent=Decimal(str(row['total_pnl_percent'] or 0)),
                total_portfolio_impact_percent=Decimal(str(row['total_portfolio_impact_percent'] or 0)),
                winning_trades=row['winning_trades'],
                losing_trades=row['losing_trades'],
                total_trades=row['total_trades'],
                avg_win_percent=Decimal(str(row['avg_win_percent'])) if row['avg_win_percent'] else None,
                avg_loss_percent=Decimal(str(row['avg_loss_percent'])) if row['avg_loss_percent'] else None,
                avg_portfolio_impact_percent=Decimal(str(row['avg_portfolio_impact_percent'])) if row['avg_portfolio_impact_percent'] is not None else None,
                max_drawdown_percent=max_drawdown,
                period_start=period_start,
                period_end=period_end
            )
            stats_list.append(stat)
        
        # Build response
        response = {
            'data': [json.loads(s.model_dump_json()) for s in stats_list],
            'pagination': {
                'limit': query_params.limit,
                'has_more': has_more,
            }
        }
        
        # Add cursor for next page
        if has_more and stats_list:
            next_trader_id = stats_list[-1].trader_id
            response['pagination']['next_cursor'] = f"trader:{next_trader_id}"
        
        return resp(200, response)
    
    except ValueError as e:
        return resp(400, {'message': f'Invalid request: {str(e)}'})
    except Exception as e:
        print(f"Error in get_trader_statistics: {str(e)}")
        return resp(500, {'message': 'Error retrieving statistics'})
