import os, json, boto3
from jose import jwt, jwk
from jose.exceptions import JWTError, ExpiredSignatureError
import requests

_sm = boto3.client('secretsmanager')
_jwks_cache = None

def _get_jwks():
    """Obtiene las claves públicas de Cognito (con caché)"""
    global _jwks_cache
    if _jwks_cache:
        return _jwks_cache
    
    issuer = os.environ["COGNITO_ISSUER"]
    jwks_url = f"{issuer}/.well-known/jwks.json"
    _jwks_cache = requests.get(jwks_url, timeout=5).json()
    return _jwks_cache

def _get_token(event):
    """Extrae token de query parameter o header Authorization"""
    # Priority 1: Query parameter 'token'
    query_params = event.get("queryStringParameters") or {}
    token = query_params.get("token")
    if token:
        return token
    
    # Priority 2: Authorization header
    headers = event.get("headers") or {}
    auth = headers.get("Authorization") or headers.get("authorization")
    if not auth:
        return None
    
    parts = auth.split()
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1]
    return None

def _validate_token(token):
    """Valida JWT de Cognito y retorna el user_id (sub)"""
    issuer = os.environ["COGNITO_ISSUER"]
    audience = os.environ["COGNITO_AUDIENCE"]
    
    try:
        # Obtener el kid del header del token
        headers = jwt.get_unverified_header(token)
        kid = headers.get("kid")
        
        # Buscar la clave pública correspondiente
        jwks = _get_jwks()
        key = None
        for k in jwks.get("keys", []):
            if k.get("kid") == kid:
                key = k
                break
        
        if not key:
            raise JWTError("Public key not found")
        
        # Validar el token
        claims = jwt.decode(
            token,
            key,
            algorithms=["RS256"],
            audience=audience,
            issuer=issuer
        )
        
        return claims.get("sub")  # user_id
    
    except ExpiredSignatureError:
        print("Token expired")
        return None
    except JWTError as e:
        print(f"JWT validation error: {e}")
        return None
    except Exception as e:
        print(f"Unexpected error validating token: {e}")
        return None

def handler(event, context):
    """
    Maneja la conexión inicial del WebSocket.
    Valida el JWT y cierra la conexión si es inválido.
    """
    connection_id = event['requestContext']['connectionId']
    
    # Extraer y validar token
    token = _get_token(event)
    if not token:
        print(f"Missing token for connection {connection_id}")
        return {'statusCode': 401, 'body': 'Unauthorized: missing token'}
    
    user_id = _validate_token(token)
    if not user_id:
        print(f"Invalid token for connection {connection_id}")
        return {'statusCode': 401, 'body': 'Unauthorized: invalid token'}
    
    print(f"WebSocket connected: connection_id={connection_id}, user_id={user_id}")
    
    return {'statusCode': 200, 'body': 'connected'}