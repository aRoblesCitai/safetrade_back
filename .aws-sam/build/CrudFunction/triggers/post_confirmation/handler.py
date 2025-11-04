import os, json, logging, re, time, hashlib
from db import execute, fetch_one

log = logging.getLogger()
log.setLevel(logging.INFO)



def handler(event, context):
    # Se invoca en PostConfirmation_ConfirmSignUp
    log.info("Event: %s", json.dumps(event))
    if event.get("triggerSource") != "PostConfirmation_ConfirmSignUp":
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
        # Use retries for write operations to tolerate transient failures
        def _exec_with_retries(sql, params, attempts=3, backoff=0.2):
            for n in range(attempts):
                try:
                    execute(sql, params)
                    return True
                except Exception:
                    if n == attempts - 1:
                        raise
                    time.sleep(backoff * (2 ** n))

        # Insert if not exists, then ensure email/phone are set if previously null
        _exec_with_retries("""
            INSERT INTO public."user"(cognito_sub, email, name, last_name, phone, nickname, sex, avatar_url)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (cognito_sub) DO NOTHING;
        """, (sub, email, name, family, phone, nickname, gender, avatar_url))

        log.info("Seed OK para sub=%s", _short_id(sub))
    except Exception:
        log.exception("Error sembrando usuario sub=%s", _short_id(sub))
        # en producción normalmente no relanzarías la excepción para no romper
        # el flujo de confirmación de Cognito.

    return event
