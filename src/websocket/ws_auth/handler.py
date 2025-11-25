import os
import json
import time
import urllib.request
from urllib.error import URLError
from jose import jwt

JWKS_CACHE = {"keys": None, "fetched_at": 0, "ttl": 3600}

def _fetch_jwks(issuer: str):
    global JWKS_CACHE
    now = int(time.time())
    if JWKS_CACHE["keys"] and now - JWKS_CACHE["fetched_at"] < JWKS_CACHE["ttl"]:
        return JWKS_CACHE["keys"]
    url = f"{issuer}/.well-known/jwks.json"
    with urllib.request.urlopen(url, timeout=3) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        JWKS_CACHE = {"keys": data["keys"], "fetched_at": now, "ttl": 3600}
        return data["keys"]

def _get_token(event):
    """
    Extrae el JWT token del evento.
    Prioridad:
    1. Query parameter 'token' (para React Native y navegadores web)
    2. Header 'Authorization' (para clientes que soporten headers)
    """
    # Intentar obtener desde query parameters primero (React Native, web)
    query_params = event.get("queryStringParameters") or {}
    token = query_params.get("token")
    if token:
        return token
    
    # Intentar obtener desde headers (clientes nativos como wscat, Postman)
    auth = (event.get("headers") or {}).get("Authorization") or (event.get("headers") or {}).get("authorization")
    if not auth:
        return None
    parts = auth.split()
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1]
    return None

def handler(event, context):
    # Debug: imprimir el evento completo para ver la estructura
    #print(f"Event received: {json.dumps(event)}")
    
    issuer = os.environ["COGNITO_ISSUER"]
    audience = os.environ["COGNITO_AUDIENCE"]
    token = _get_token(event)
    
    # Extract methodArn for IAM policy
    method_arn = event.get("methodArn", "")
    
    if not token:
        print("Missing token")
        #print(f"Query params: {event.get('queryStringParameters')}")
        #print(f"Headers: {event.get('headers')}")
        raise Exception("Unauthorized")
    
    headers = jwt.get_unverified_header(token)
    kid = headers.get("kid")
    keys = _fetch_jwks(issuer)
    key = next((k for k in keys if k.get("kid") == kid), None)
    
    if not key:
        print(f"Key not found for kid: {kid}")
        raise Exception("Unauthorized")
    
    try:
        claims = jwt.decode(token, key, algorithms=["RS256"], audience=audience, issuer=issuer)
        user_id = claims.get("sub", "")
        username = claims.get("cognito:username", "")
        
        # Return IAM policy for WebSocket REQUEST authorizer
        return {
            "principalId": user_id,
            "policyDocument": {
                "Version": "2012-10-17",
                "Statement": [
                    {
                        "Action": "execute-api:Invoke",
                        "Effect": "Allow",
                        "Resource": method_arn
                    }
                ]
            },
            "context": {
                "user_id": user_id,
                "username": username
            }
        }
    except Exception as e:
        print(f"JWT validation error: {e}")
        raise Exception("Unauthorized")