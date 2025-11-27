# src/db.py (versión debug)
import os, json, time, logging
import psycopg2
import psycopg2.extras
import boto3

#log = logging.getLogger()
#log.setLevel(logging.INFO)

_secret_cache = None
_conn = None
_last_conn_ok = 0

def _get_secret():
    global _secret_cache
    if _secret_cache:
        return _secret_cache
    #log.info("DB: fetching secret from Secrets Manager...")
    sm = boto3.client("secretsmanager")
    resp = sm.get_secret_value(SecretId=os.environ["DB_SECRET_ARN"])
    secret_str = resp.get("SecretString")
    data = json.loads(secret_str)
    _secret_cache = data
    #log.info("DB: secret fetched OK")
    return data

def _connect():
    cfg = _get_secret()
    host = cfg["host"]; port = int(cfg.get("port", 5432)); db = cfg["dbname"]
    user = cfg["username"]
    #log.info(f"DB: connecting to {host}:{port}/{db} as {user} ...")
    conn = psycopg2.connect(
        host=host, port=port, dbname=db, user=user, password=cfg["password"],
        connect_timeout=5, application_name="lambda-crud"
    )
    #log.info("DB: connection established")
    conn.set_session(autocommit=True)
    with conn.cursor() as cur:
        cur.execute("SET statement_timeout TO %s;", (int(os.getenv("PG_WRITE_TIMEOUT","10"))*1000,))
        cur.execute("SET idle_in_transaction_session_timeout TO 0;")
    return conn

def _get_conn():
    global _conn, _last_conn_ok
    now = time.time()
    if _conn is None:
        _conn = _connect()
        _last_conn_ok = now
        return _conn
    if now - _last_conn_ok > 60:
        try:
            with _conn.cursor() as cur:
                cur.execute("SELECT 1;")
            _last_conn_ok = now
        except Exception:
            #log.warning("DB: ping failed, reconnecting...")
            _conn = _connect()
            _last_conn_ok = now
    return _conn

def fetch_all(sql, params=None):
    conn = _get_conn()
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(sql, params or ())
        return cur.fetchall()

def fetch_one(sql, params=None):
    conn = _get_conn()
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(sql, params or ())
        return cur.fetchone()

def execute_returning(sql, params=None):
    conn = _get_conn()
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(sql, params or ())
        try:
            return cur.fetchone()
        except psycopg2.ProgrammingError:
            return None

def execute(sql, params=None):
    conn = _get_conn()
    with conn.cursor() as cur:
        cur.execute(sql, params or ())

def get_connection():
    """Return the shared connection for manual transaction handling"""
    return _get_conn()
