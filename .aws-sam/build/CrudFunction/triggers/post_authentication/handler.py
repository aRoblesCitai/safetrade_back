import os, json, logging, re, time, hashlib, boto3
import psycopg2
from db import fetch_one

log = logging.getLogger()
log.setLevel(logging.INFO)



def handler(event, context):
    # Se invoca en PostAuthentication_Authentication
    log.info("Event: %s", json.dumps(event))
    if event.get("triggerSource") != "PostAuthentication_Authentication":
        return event

    attrs = (event.get("request") or {}).get("userAttributes") or {}
    sub = attrs.get("sub")
    email = attrs.get("email")
    phone = attrs.get("phone_number")
    nickname = attrs.get("nickname")
    family = attrs.get("family_name")
    name = attrs.get("given_name")
    gender = attrs.get("gender")
    avatar_url = attrs.get("picture")

    if not sub:
        log.error("Falta sub; no se puede sembrar usuario.")
        return event

    # Normalize and sanitize incoming attributes
    def _short_id(x):
        try:
            return hashlib.sha256(x.encode()).hexdigest()[:8]
        except Exception:
            return "unknown"

    if email:
        email = email.strip().lower()
    if phone:
        phone = re.sub(r"[^0-9+]", "", phone).strip()
    if nickname:
        nickname = nickname.strip()
    if name:
        name = name.strip()
    if family:
        family = family.strip()
    if avatar_url:
        avatar_url = avatar_url.strip()

    try:
        # Check if user exists (with light retries)
        def _fetch_with_retries(sql, params, attempts=3, backoff=0.3):
            for n in range(attempts):
                try:
                    return fetch_one(sql, params)
                except Exception:
                    if n == attempts - 1:
                        raise
                    time.sleep(backoff * (2 ** n))

        existing = _fetch_with_retries(
            'SELECT email, name, last_name, phone, nickname, sex, avatar_url FROM public."user" WHERE cognito_sub = %s',
            (sub,)
        )


        if existing is None:
            # Create a dedicated DB connection and run inserts in a single transaction
            def _get_tx_conn():
                arn = os.environ.get("DB_SECRET_ARN")
                if not arn:
                    raise RuntimeError("DB_SECRET_ARN not set")
                sm = boto3.client("secretsmanager")
                resp = sm.get_secret_value(SecretId=arn)
                cfg = json.loads(resp.get("SecretString") or "{}")
                conn = psycopg2.connect(
                    host=cfg.get("host"), port=cfg.get("port", 5432), dbname=cfg.get("dbname"),
                    user=cfg.get("username"), password=cfg.get("password"), connect_timeout=5
                )
                # ensure autocommit disabled for transaction
                conn.autocommit = False
                # set timeouts
                with conn.cursor() as c:
                    try:
                        c.execute("SET statement_timeout TO %s;", (int(os.getenv("PG_WRITE_TIMEOUT","10"))*1000,))
                        c.execute("SET idle_in_transaction_session_timeout TO 0;")
                    except Exception:
                        # ignore if not supported
                        pass
                return conn

            conn = None
            try:
                conn = _get_tx_conn()
                with conn.cursor() as cur:
                    cur.execute("""
                        INSERT INTO public."user"(cognito_sub, email, name, last_name, phone, nickname, sex, avatar_url)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (cognito_sub) DO NOTHING
                        RETURNING user_id;
                    """, (sub, email, name, family, phone, nickname, gender, avatar_url))
                    user_row = cur.fetchone()
                    if user_row:
                        user_id = user_row[0]
                    else:
                        # user existed; fetch id
                        cur.execute('SELECT user_id FROM public."user" WHERE cognito_sub = %s', (sub,))
                        r = cur.fetchone()
                        user_id = r[0] if r else None

                    trader_id = None
                    if user_id:
                        cur.execute(
                            "INSERT INTO public.\"trader\"(user_id, trader_type_id) VALUES (%s, %s) RETURNING trader_id;",
                            (user_id, 1)
                        )
                        t = cur.fetchone()
                        trader_id = t[0] if t else None

                    if trader_id:
                        cur.execute(
                            "INSERT INTO public.\"channel\"(trader_id, is_premium) VALUES (%s, %s) RETURNING channel_id;",
                            (trader_id, False)
                        )
                        cur.fetchone()
                        cur.execute(
                            "INSERT INTO public.\"channel\"(trader_id, is_premium) VALUES (%s, %s) RETURNING channel_id;",
                            (trader_id, True)
                        )
                        cur.fetchone()

                # commit transaction
                conn.commit()
                log.info("Inserted new user and related entities for sub=%s", _short_id(sub))
            except Exception:
                if conn:
                    try:
                        conn.rollback()
                    except Exception:
                        pass
                log.exception("Error during transactional insert for sub=%s", _short_id(sub))
            finally:
                if conn:
                    conn.close()


    except Exception:
        log.exception("Error procesando usuario post-authentication sub=%s", _short_id(sub))
        # No relanzar para no interrumpir el flujo de autenticación

    return event
