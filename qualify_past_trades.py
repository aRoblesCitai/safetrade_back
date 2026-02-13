"""
Script para calificar trades pasados con PnL para testing de estadísticas.

Este script:
1. Busca trades marcados como "Win" (status_id = 1) o "Active" que necesitan calificación
2. Calcula un PnL porcentual aleatorio pero realista
3. Actualiza el trade a status_id = 5 (CLOSED) con pnl_percent
4. Permite filtrar por trader_id, channel_id o rango de fechas

Uso:
    # Calificar todos los trades win/active
    python qualify_past_trades.py

    # Calificar trades de un trader específico
    python qualify_past_trades.py --trader-id 2

    # Calificar trades de un canal
    python qualify_past_trades.py --channel-id 6

    # Solo simular, no escribir
    python qualify_past_trades.py --dry-run

    # Especificar rango de PnL personalizado
    python qualify_past_trades.py --min-pnl -15 --max-pnl 25
"""

import argparse
import json
import os
import random
import sys
from decimal import Decimal
from datetime import datetime

try:
    import boto3
    from botocore.exceptions import ClientError
except ImportError:
    print("❌ Error: boto3 no está instalado.")
    print("Instala con: pip install boto3")
    sys.exit(1)

try:
    import psycopg2
    from psycopg2.extras import RealDictCursor
except ImportError:
    print("❌ Error: psycopg2 no está instalado.")
    print("Instala con: pip install psycopg2-binary")
    sys.exit(1)

# Configuración
REGION = "us-east-1"
PROFILE = "safetrade"
DB_SECRET_ARN = "arn:aws:secretsmanager:us-east-1:355202574237:secret:safetrade-db-credentials-joQpo9"
DB_HOST = "safetrade-db.c43gy0gwqdcl.us-east-1.rds.amazonaws.com"
DB_PORT = 5432
DB_NAME = "db"

# Status IDs
STATUS_WIN = 1
STATUS_ACTIVE = 4
STATUS_CLOSED = 5


def get_db_credentials():
    """Obtiene credenciales de la base de datos desde Secrets Manager."""
    try:
        session = boto3.Session(profile_name=PROFILE)
        client = session.client('secretsmanager', region_name=REGION)
        
        response = client.get_secret_value(SecretId=DB_SECRET_ARN)
        secret = json.loads(response['SecretString'])
        
        return {
            'host': DB_HOST,
            'port': DB_PORT,
            'database': DB_NAME,
            'user': secret['username'],
            'password': secret['password']
        }
    except ClientError as e:
        print(f"❌ Error obteniendo credenciales: {e}")
        sys.exit(1)


def get_db_connection():
    """Crea conexión a la base de datos."""
    creds = get_db_credentials()
    try:
        conn = psycopg2.connect(**creds, cursor_factory=RealDictCursor)
        return conn
    except Exception as e:
        print(f"❌ Error conectando a la base de datos: {e}")
        sys.exit(1)


def generate_realistic_pnl(min_pnl=-10, max_pnl=20):
    """
    Genera un PnL% realista con distribución sesgada hacia ganancias pequeñas.
    
    Args:
        min_pnl: Pérdida máxima permitida (valor negativo)
        max_pnl: Ganancia máxima permitida (valor positivo)
    
    Returns:
        Decimal: PnL porcentual
    """
    # 70% de trades ganan, 30% pierden (realista para traders buenos)
    is_winner = random.random() < 0.7
    
    if is_winner:
        # Ganancias: distribución sesgada hacia valores pequeños (1-5%)
        # con algunos outliers grandes (10-20%)
        if random.random() < 0.8:
            # 80% ganan entre 1% y 8%
            pnl = random.uniform(1, 8)
        else:
            # 20% ganan entre 8% y max_pnl
            pnl = random.uniform(8, max_pnl)
    else:
        # Pérdidas: generalmente más pequeñas que ganancias (buen money management)
        pnl = random.uniform(min_pnl, -0.5)
    
    # Redondear a 2 decimales
    return Decimal(str(round(pnl, 2)))


def compute_portfolio_impact(stake_percent, pnl_percent, is_loss=False):
    """
    Calcula el impacto real en el portafolio del trader.
    
    Business Rules:
        - Winner/Closed: impact = stake% * (pnl% / 100)
        - Loser (Stop Loss): impact = -stake% (pérdida total)
    
    Args:
        stake_percent: Porcentaje del portafolio asignado (1-100)
        pnl_percent: Porcentaje de ganancia/pérdida
        is_loss: Si True, aplica regla de pérdida total del stake
    
    Returns:
        Decimal: Impacto en portafolio como porcentaje
    """
    if stake_percent is None or stake_percent == 0:
        return Decimal('0')
    
    stake = Decimal(str(stake_percent))
    
    # Pérdida total del stake si es loss (Stop Loss hit)
    if is_loss:
        return -stake
    
    # Impacto proporcional basado en PnL real
    if pnl_percent is None:
        return Decimal('0')
    
    pnl = Decimal(str(pnl_percent))
    impact = stake * (pnl / Decimal('100'))
    
    return impact.quantize(Decimal('0.0001'))


def get_trades_to_qualify(conn, trader_id=None, channel_id=None, status_ids=None):
    """
    Obtiene trades que necesitan calificación.
    
    Args:
        conn: Conexión a la base de datos
        trader_id: Filtrar por trader_id
        channel_id: Filtrar por channel_id
        status_ids: Lista de status_ids a incluir (default: [1, 4] = Win, Active)
    
    Returns:
        list: Trades pendientes de calificación
    """
    if status_ids is None:
        status_ids = [STATUS_WIN, STATUS_ACTIVE]
    
    query = """
        SELECT 
            t.trade_id,
            t.channel_id,
            t.status_id,
            t.action,
            t.entry_price,
            t.stop_loss,
            t.pnl_percent,
            t.created_at,
            t.updated_at,
            ch.trader_id,
            tr.user_id,
            u.nickname,
            s.status_name
        FROM public.trade t
        LEFT JOIN public.channel ch ON t.channel_id = ch.channel_id
        LEFT JOIN public.trader tr ON ch.trader_id = tr.trader_id
        LEFT JOIN public."user" u ON tr.user_id = u.user_id
        LEFT JOIN public.status s ON t.status_id = s.status_id
        WHERE t.status_id = ANY(%s)
            AND (t.pnl_percent IS NULL OR t.pnl_percent = 0)
    """
    
    params = [status_ids]
    
    if trader_id:
        query += " AND tr.trader_id = %s"
        params.append(trader_id)
    
    if channel_id:
        query += " AND t.channel_id = %s"
        params.append(channel_id)
    
    query += " ORDER BY t.created_at DESC"
    
    with conn.cursor() as cur:
        cur.execute(query, params)
        return cur.fetchall()


def qualify_trade(conn, trade_id, stake, pnl_percent, dry_run=False):
    """
    Califica un trade actualizando su status a CLOSED y asignando pnl_percent + portfolio_impact.
    
    Args:
        conn: Conexión a la base de datos
        trade_id: ID del trade a calificar
        stake: Stake percentage del trade
        pnl_percent: PnL porcentual a asignar
        dry_run: Si True, solo simula sin escribir
    
    Returns:
        bool: True si se actualizó exitosamente
    """
    # Calcular portfolio impact
    is_loss = (pnl_percent < 0)
    portfolio_impact = compute_portfolio_impact(stake, pnl_percent, is_loss=is_loss)
    
    if dry_run:
        print(f"   [DRY RUN] Actualizaría trade {trade_id} → status=5, pnl={pnl_percent}%, impact={portfolio_impact}%")
        return True
    
    query = """
        UPDATE public.trade
        SET status_id = %s,
            pnl_percent = %s,
            portfolio_impact = %s,
            updated_at = NOW()
        WHERE trade_id = %s
        RETURNING trade_id, status_id, pnl_percent, portfolio_impact, updated_at
    """
    
    try:
        with conn.cursor() as cur:
            cur.execute(query, (STATUS_CLOSED, str(pnl_percent), str(portfolio_impact), trade_id))
            result = cur.fetchone()
            conn.commit()
            return result is not None
    except Exception as e:
        conn.rollback()
        print(f"   ❌ Error actualizando trade {trade_id}: {e}")
        return False


def print_summary(trades, qualified_count, total_pnl):
    """Imprime resumen de la operación."""
    print("\n" + "="*70)
    print("📊 RESUMEN DE CALIFICACIÓN")
    print("="*70)
    print(f"Total trades encontrados:    {len(trades)}")
    print(f"Trades calificados:          {qualified_count}")
    print(f"PnL total acumulado:         {total_pnl:.2f}%")
    
    if qualified_count > 0:
        avg_pnl = total_pnl / qualified_count
        print(f"PnL promedio:                {avg_pnl:.2f}%")
    
    print("="*70)


def main():
    parser = argparse.ArgumentParser(
        description='Calificar trades pasados con PnL para testing',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='''
Ejemplos:
  # Calificar todos los trades
  python qualify_past_trades.py
  
  # Calificar trades de un trader específico
  python qualify_past_trades.py --trader-id 2
  
  # Simular sin escribir
  python qualify_past_trades.py --dry-run --trader-id 2
  
  # Especificar rango de PnL
  python qualify_past_trades.py --min-pnl -20 --max-pnl 30
        '''
    )
    
    parser.add_argument('--trader-id', type=int, help='Filtrar por trader_id')
    parser.add_argument('--channel-id', type=int, help='Filtrar por channel_id')
    parser.add_argument('--status-ids', type=int, nargs='+', default=[STATUS_WIN, STATUS_ACTIVE],
                        help='Status IDs a calificar (default: 1 4)')
    parser.add_argument('--min-pnl', type=float, default=-10,
                        help='Pérdida máxima en porcentaje (default: -10)')
    parser.add_argument('--max-pnl', type=float, default=20,
                        help='Ganancia máxima en porcentaje (default: 20)')
    parser.add_argument('--dry-run', action='store_true',
                        help='Simular sin escribir a la base de datos')
    parser.add_argument('--limit', type=int, help='Limitar número de trades a calificar')
    
    args = parser.parse_args()
    
    print("="*70)
    print("🎯 CALIFICADOR DE TRADES PASADOS")
    print("="*70)
    print(f"Filtros:")
    print(f"  Trader ID:     {args.trader_id or 'Todos'}")
    print(f"  Channel ID:    {args.channel_id or 'Todos'}")
    print(f"  Status IDs:    {args.status_ids}")
    print(f"  Rango PnL:     {args.min_pnl}% a {args.max_pnl}%")
    print(f"  Modo:          {'DRY RUN (simulación)' if args.dry_run else 'ESCRITURA REAL'}")
    if args.limit:
        print(f"  Límite:        {args.limit} trades")
    print("="*70 + "\n")
    
    # Conectar a la base de datos
    print("🔌 Conectando a la base de datos...")
    conn = get_db_connection()
    print("✅ Conexión establecida\n")
    
    # Obtener trades a calificar
    print("🔍 Buscando trades para calificar...")
    trades = get_trades_to_qualify(
        conn,
        trader_id=args.trader_id,
        channel_id=args.channel_id,
        status_ids=args.status_ids
    )
    
    if not trades:
        print("ℹ️  No se encontraron trades para calificar")
        conn.close()
        return
    
    print(f"✅ Encontrados {len(trades)} trades\n")
    
    # Limitar si se especificó
    if args.limit:
        trades = trades[:args.limit]
        print(f"📌 Limitando a {args.limit} trades\n")
    
    # Calificar cada trade
    print("🏁 Iniciando calificación...\n")
    qualified_count = 0
    total_pnl = Decimal('0')
    
    for trade in trades:
        trade_id = trade['trade_id']
        trader_name = trade['nickname'] or 'Unknown'
        status_name = trade['status_name']
        stake = trade['stake'] or 0
        
        # Generar PnL realista
        pnl = generate_realistic_pnl(args.min_pnl, args.max_pnl)
        
        print(f"📝 Trade {trade_id} ({status_name}) - Trader: {trader_name}")
        print(f"   Entry: {trade['entry_price']}, SL: {trade['stop_loss']}, Stake: {stake}%")
        print(f"   PnL generado: {pnl:+.2f}%")
        
        # Calificar trade
        success = qualify_trade(conn, trade_id, stake, pnl, dry_run=args.dry_run)
        
        if success:
            qualified_count += 1
            total_pnl += pnl
            print(f"   ✅ {'[SIMULADO]' if args.dry_run else 'Calificado'}\n")
        else:
            print(f"   ❌ Error\n")
    
    # Cerrar conexión
    conn.close()
    
    # Imprimir resumen
    print_summary(trades, qualified_count, total_pnl)
    
    if args.dry_run:
        print("\n💡 Ejecuta sin --dry-run para aplicar los cambios realmente")
    else:
        print("\n✅ Calificación completada. Verifica con:")
        print(f"   GET /trader-statistics?period=MONTHLY")


if __name__ == "__main__":
    main()
