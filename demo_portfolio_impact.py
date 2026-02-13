"""
Demostración visual del Portfolio Impact en SafeTrade.

Este script simula el journey completo de un trader con múltiples trades,
mostrando cómo evoluciona su portafolio con la lógica de Isolated Margin.
"""

import sys
sys.path.insert(0, 'src')

from decimal import Decimal
from utils import compute_portfolio_impact


def format_currency(amount):
    """Formatea cantidad como USD."""
    return f"${amount:,.2f}"


def format_percent(pct):
    """Formatea porcentaje con signo."""
    return f"{pct:+.2f}%" if pct else "0.00%"


def simulate_trader_journey():
    """Simula el journey completo de un trader con portfolio impact."""
    
    print("="*80)
    print("💼 SAFETRADE - PORTFOLIO IMPACT DEMONSTRATION")
    print("="*80)
    print("\nModelo de Riesgo: Isolated Margin (Margen Aislado)")
    print("Trader: John Doe (@johndoe)")
    print(f"Portafolio Inicial: {format_currency(10000)}")
    print("="*80 + "\n")
    
    initial_portfolio = Decimal('10000')
    current_portfolio = initial_portfolio
    
    trades = [
        {
            'id': 1,
            'asset': 'BTC/USD',
            'action': 'BUY',
            'stake': 15,
            'entry': Decimal('45000'),
            'target': Decimal('50000'),
            'stop_loss': Decimal('43000'),
            'outcome': 'TP',  # Take Profit
            'exit': Decimal('50000'),
            'roi': None  # Se calculará
        },
        {
            'id': 2,
            'asset': 'ETH/USD',
            'action': 'BUY',
            'stake': 10,
            'entry': Decimal('3000'),
            'target': Decimal('3300'),
            'stop_loss': Decimal('2850'),
            'outcome': 'TP',
            'exit': Decimal('3300'),
            'roi': None
        },
        {
            'id': 3,
            'asset': 'SOL/USD',
            'action': 'SELL',
            'stake': 20,
            'entry': Decimal('100'),
            'target': Decimal('90'),
            'stop_loss': Decimal('105'),
            'outcome': 'SL',  # Stop Loss
            'exit': Decimal('105'),
            'roi': None
        },
        {
            'id': 4,
            'asset': 'AAPL',
            'action': 'BUY',
            'stake': 25,
            'entry': Decimal('180'),
            'target': Decimal('200'),
            'stop_loss': Decimal('170'),
            'outcome': 'MANUAL',  # Cierre manual
            'exit': Decimal('185'),
            'roi': None
        },
        {
            'id': 5,
            'asset': 'GOLD',
            'action': 'BUY',
            'stake': 30,
            'entry': Decimal('2000'),
            'target': Decimal('2100'),
            'stop_loss': Decimal('1950'),
            'outcome': 'TP',
            'exit': Decimal('2100'),
            'roi': None
        }
    ]
    
    # Procesar cada trade
    for i, trade in enumerate(trades, 1):
        print(f"\n{'─'*80}")
        print(f"📊 TRADE #{trade['id']}: {trade['asset']} ({trade['action']})")
        print(f"{'─'*80}")
        
        # Calcular ROI
        if trade['action'] == 'BUY':
            roi = (trade['exit'] - trade['entry']) / trade['entry'] * 100
        else:  # SELL
            roi = (trade['entry'] - trade['exit']) / trade['entry'] * 100
        
        trade['roi'] = Decimal(str(roi))
        
        # Calcular portfolio impact
        if trade['outcome'] == 'SL':
            status_id = 2  # LOSS
            stop_loss_hit = True
        elif trade['outcome'] == 'TP':
            status_id = 1  # WIN
            stop_loss_hit = False
        else:  # MANUAL
            status_id = 5  # CLOSED
            stop_loss_hit = False
        
        impact = compute_portfolio_impact(
            stake_percent=trade['stake'],
            pnl_percent=trade['roi'],
            status_id=status_id,
            stop_loss_hit=stop_loss_hit
        )
        
        trade['impact'] = impact
        
        # Imprimir detalles del trade
        print(f"\n📍 Setup:")
        print(f"   Entry:      {format_currency(trade['entry'])}")
        print(f"   Target TP:  {format_currency(trade['target'])}")
        print(f"   Stop Loss:  {format_currency(trade['stop_loss'])}")
        print(f"   Stake:      {trade['stake']}% del portafolio")
        
        print(f"\n🎯 Resultado: {trade['outcome']}")
        print(f"   Exit Price: {format_currency(trade['exit'])}")
        print(f"   ROI Trade:  {format_percent(trade['roi'])}")
        
        # Calcular nuevo portafolio
        old_portfolio = current_portfolio
        portfolio_multiplier = Decimal('1') + (impact / Decimal('100'))
        current_portfolio = current_portfolio * portfolio_multiplier
        change = current_portfolio - old_portfolio
        
        print(f"\n💼 Portfolio Impact:")
        print(f"   Impact:     {format_percent(impact)} {'🟢' if impact > 0 else '🔴' if impact < 0 else '⚪'}")
        print(f"   Antes:      {format_currency(old_portfolio)}")
        print(f"   Después:    {format_currency(current_portfolio)}")
        print(f"   Cambio:     {format_currency(change)} ({format_percent(change/old_portfolio*100)})")
        
        # Nota especial para Stop Loss
        if trade['outcome'] == 'SL':
            print(f"\n   ⚠️  STOP LOSS HIT: Pérdida total del {trade['stake']}% asignado")
            print(f"   💡 Regla de negocio: No importa que el activo cayó {format_percent(roi)},")
            print(f"      asumimos liquidación total del stake (Isolated Margin).")
    
    # Resumen final
    print(f"\n\n{'═'*80}")
    print("📈 RESUMEN FINAL DEL PORTAFOLIO")
    print(f"{'═'*80}\n")
    
    total_return = (current_portfolio - initial_portfolio) / initial_portfolio * 100
    
    print(f"Portafolio Inicial:  {format_currency(initial_portfolio)}")
    print(f"Portafolio Final:    {format_currency(current_portfolio)}")
    print(f"Ganancia/Pérdida:    {format_currency(current_portfolio - initial_portfolio)}")
    print(f"Retorno Total:       {format_percent(total_return)}")
    
    print(f"\n📊 Desglose por Trade:\n")
    print(f"{'ID':<4} {'Asset':<10} {'Outcome':<8} {'Stake':<7} {'ROI':<10} {'Impact':<10}")
    print(f"{'-'*4} {'-'*10} {'-'*8} {'-'*7} {'-'*10} {'-'*10}")
    
    total_impact = Decimal('0')
    for t in trades:
        outcome_emoji = {
            'TP': '✅',
            'SL': '❌',
            'MANUAL': '🔵'
        }[t['outcome']]
        
        print(f"{t['id']:<4} {t['asset']:<10} {outcome_emoji} {t['outcome']:<6} "
              f"{t['stake']:<6}% {format_percent(t['roi']):<10} {format_percent(t['impact']):<10}")
        total_impact += t['impact']
    
    print(f"{'-'*4} {'-'*10} {'-'*8} {'-'*7} {'-'*10} {'-'*10}")
    print(f"{'TOTAL':<29}            {format_percent(total_impact):<10}")
    
    # Análisis
    print(f"\n\n💡 Análisis:\n")
    wins = sum(1 for t in trades if t['outcome'] == 'TP')
    losses = sum(1 for t in trades if t['outcome'] == 'SL')
    manual = sum(1 for t in trades if t['outcome'] == 'MANUAL')
    
    print(f"   Total Trades:        {len(trades)}")
    print(f"   Take Profits:        {wins} ✅")
    print(f"   Stop Losses:         {losses} ❌")
    print(f"   Cierres Manuales:    {manual} 🔵")
    print(f"   Win Rate:            {wins/len(trades)*100:.1f}%")
    
    avg_impact = total_impact / len(trades)
    print(f"\n   Impacto Promedio:    {format_percent(avg_impact)} por trade")
    
    if total_return > 0:
        print(f"\n   ✅ Portafolio creció {format_percent(total_return)}")
    else:
        print(f"\n   ❌ Portafolio decreció {format_percent(total_return)}")
    
    print(f"\n{'═'*80}\n")
    
    # Lecciones aprendidas
    print("📚 Lecciones del Isolated Margin:\n")
    print("1. ✅ Trade #1 (BTC): 15% stake, +11.11% ROI → +1.67% portfolio")
    print("   → Ganancia moderada, stake prudente\n")
    
    print("2. ✅ Trade #2 (ETH): 10% stake, +10% ROI → +1.00% portfolio")
    print("   → Stake bajo mitiga riesgo pero limita upside\n")
    
    print("3. ❌ Trade #3 (SOL): 20% stake, SL hit → -20% portfolio")
    print("   → PÉRDIDA TOTAL del stake (no importa magnitud de caída)")
    print("   → Isolated Margin: asume liquidación del 100% del stake\n")
    
    print("4. 🔵 Trade #4 (AAPL): 25% stake, +2.78% ROI → +0.69% portfolio")
    print("   → Cierre manual temprano, ganancia pequeña pero segura\n")
    
    print("5. ✅ Trade #5 (GOLD): 30% stake, +5% ROI → +1.50% portfolio")
    print("   → Stake alto con ganancia moderada = buen impacto\n")
    
    print("🎯 Conclusión:")
    print(f"   A pesar de 1 Stop Loss devastador (-20%), el trader terminó")
    print(f"   con {format_percent(total_return)} gracias a buenos TPs.")
    print(f"   La clave: gestión de stake y win rate > 50%.\n")
    
    print("="*80 + "\n")


if __name__ == "__main__":
    simulate_trader_journey()
