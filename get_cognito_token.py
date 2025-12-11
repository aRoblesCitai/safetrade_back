"""
Script para obtener un token de AWS Cognito para testing de la API.

Este script permite:
1. Autenticarse con usuario/contraseña (ADMIN_NO_SRP_AUTH)
2. Crear un nuevo usuario y confirmar su cuenta
3. Guardar el token en un archivo para reutilización

Uso:
    # Autenticarse con usuario existente
    python get_cognito_token.py --username user@example.com --password YourPassword123!

    # Crear un nuevo usuario
    python get_cognito_token.py --create-user --username newuser@example.com --password YourPassword123!

    # Usar credenciales guardadas
    python get_cognito_token.py --use-saved
"""

import argparse
import json
import os
import sys
from datetime import datetime, timedelta

try:
    import boto3
    from botocore.exceptions import ClientError
except ImportError:
    print("❌ Error: boto3 no está instalado.")
    print("Instala con: pip install boto3")
    sys.exit(1)

# Configuración de Cognito (desde template.yaml)
USER_POOL_ID = "us-east-1_v35RPJW4s"
APP_CLIENT_ID = "6eb4q8iu0m6r68qnm8detk6m0m"
REGION = "us-east-1"
PROFILE = "safetrade"

# Archivo para guardar credenciales y token
CREDS_FILE = ".cognito_credentials.json"
TOKEN_FILE = ".cognito_token.json"


def get_cognito_client():
    """Crea un cliente de Cognito con el perfil configurado."""
    try:
        session = boto3.Session(profile_name=PROFILE)
        return session.client('cognito-idp', region_name=REGION)
    except Exception as e:
        print(f"❌ Error creando cliente de Cognito: {e}")
        print(f"   Asegúrate de tener configurado el perfil '{PROFILE}' en AWS CLI")
        sys.exit(1)


def authenticate_user(username, password):
    """
    Autentica un usuario con Cognito usando ADMIN_NO_SRP_AUTH.
    
    Args:
        username (str): Email del usuario
        password (str): Contraseña del usuario
    
    Returns:
        dict: Respuesta con tokens de Cognito
    """
    client = get_cognito_client()
    
    try:
        print(f"🔐 Autenticando usuario: {username}")
        
        response = client.admin_initiate_auth(
            UserPoolId=USER_POOL_ID,
            ClientId=APP_CLIENT_ID,
            AuthFlow='ADMIN_NO_SRP_AUTH',
            AuthParameters={
                'USERNAME': username,
                'PASSWORD': password
            }
        )
        
        if 'AuthenticationResult' in response:
            print("✅ Autenticación exitosa")
            return response['AuthenticationResult']
        elif 'ChallengeName' in response:
            print(f"⚠️  Challenge requerido: {response['ChallengeName']}")
            if response['ChallengeName'] == 'NEW_PASSWORD_REQUIRED':
                print("   El usuario necesita cambiar su contraseña temporal")
            return None
        else:
            print("❌ Respuesta inesperada de Cognito")
            print(json.dumps(response, indent=2))
            return None
            
    except ClientError as e:
        error_code = e.response['Error']['Code']
        error_message = e.response['Error']['Message']
        
        print(f"❌ Error de autenticación: {error_code}")
        print(f"   {error_message}")
        
        if error_code == 'UserNotFoundException':
            print("   💡 Usa --create-user para crear este usuario")
        elif error_code == 'NotAuthorizedException':
            print("   💡 Verifica que la contraseña sea correcta")
        elif error_code == 'UserNotConfirmedException':
            print("   💡 El usuario necesita confirmar su cuenta")
        
        return None


def create_user(username, password, email=None):
    """
    Crea un nuevo usuario en Cognito.
    
    Args:
        username (str): Username (normalmente el email)
        password (str): Contraseña del usuario
        email (str, optional): Email del usuario (usa username si no se proporciona)
    
    Returns:
        bool: True si el usuario fue creado exitosamente
    """
    client = get_cognito_client()
    email = email or username
    
    try:
        print(f"👤 Creando usuario: {username}")
        
        response = client.admin_create_user(
            UserPoolId=USER_POOL_ID,
            Username=username,
            UserAttributes=[
                {'Name': 'email', 'Value': email},
                {'Name': 'email_verified', 'Value': 'true'}
            ],
            TemporaryPassword=password,
            MessageAction='SUPPRESS'  # No enviar email
        )
        
        print("✅ Usuario creado exitosamente")
        
        # Establecer contraseña permanente
        print("🔑 Estableciendo contraseña permanente...")
        client.admin_set_user_password(
            UserPoolId=USER_POOL_ID,
            Username=username,
            Password=password,
            Permanent=True
        )
        
        print("✅ Contraseña establecida")
        return True
        
    except ClientError as e:
        error_code = e.response['Error']['Code']
        error_message = e.response['Error']['Message']
        
        print(f"❌ Error creando usuario: {error_code}")
        print(f"   {error_message}")
        
        if error_code == 'UsernameExistsException':
            print("   💡 El usuario ya existe, usa autenticación normal")
        
        return False


def save_credentials(username, password):
    """Guarda las credenciales en un archivo local."""
    try:
        with open(CREDS_FILE, 'w') as f:
            json.dump({
                'username': username,
                'password': password,
                'saved_at': datetime.now().isoformat()
            }, f, indent=2)
        print(f"💾 Credenciales guardadas en {CREDS_FILE}")
    except Exception as e:
        print(f"⚠️  No se pudieron guardar las credenciales: {e}")


def load_credentials():
    """Carga credenciales desde archivo local."""
    try:
        if not os.path.exists(CREDS_FILE):
            return None
        
        with open(CREDS_FILE, 'r') as f:
            creds = json.load(f)
        
        print(f"📂 Credenciales cargadas desde {CREDS_FILE}")
        print(f"   Usuario: {creds.get('username')}")
        return creds
    except Exception as e:
        print(f"⚠️  Error cargando credenciales: {e}")
        return None


def save_token(auth_result, username):
    """Guarda el token en un archivo local."""
    try:
        # Calcular cuando expira el token (por defecto 1 hora)
        expires_in = auth_result.get('ExpiresIn', 3600)
        expires_at = (datetime.now() + timedelta(seconds=expires_in)).isoformat()
        
        token_data = {
            'id_token': auth_result['IdToken'],
            'access_token': auth_result['AccessToken'],
            'refresh_token': auth_result.get('RefreshToken'),
            'token_type': auth_result.get('TokenType', 'Bearer'),
            'expires_in': expires_in,
            'expires_at': expires_at,
            'username': username,
            'obtained_at': datetime.now().isoformat()
        }
        
        with open(TOKEN_FILE, 'w') as f:
            json.dump(token_data, f, indent=2)
        
        print(f"💾 Token guardado en {TOKEN_FILE}")
        print(f"   Expira en: {expires_in} segundos ({expires_at})")
        
    except Exception as e:
        print(f"⚠️  No se pudo guardar el token: {e}")


def load_token():
    """Carga el token desde archivo local."""
    try:
        if not os.path.exists(TOKEN_FILE):
            return None
        
        with open(TOKEN_FILE, 'r') as f:
            token_data = json.load(f)
        
        # Verificar si el token ha expirado
        expires_at = datetime.fromisoformat(token_data['expires_at'])
        if datetime.now() >= expires_at:
            print("⚠️  El token guardado ha expirado")
            return None
        
        print(f"📂 Token cargado desde {TOKEN_FILE}")
        time_left = (expires_at - datetime.now()).total_seconds()
        print(f"   Expira en: {int(time_left)} segundos")
        
        return token_data
        
    except Exception as e:
        print(f"⚠️  Error cargando token: {e}")
        return None


def print_token_info(token_data):
    """Imprime información del token de forma legible."""
    print("\n" + "="*70)
    print("🎫 TOKEN DE AUTENTICACIÓN")
    print("="*70)
    
    print(f"\n📋 Bearer Token (para header Authorization):")
    print(f"{token_data['id_token'][:50]}...")
    
    print(f"\n📋 Header completo:")
    print(f"Authorization: Bearer {token_data['id_token']}")
    
    print(f"\n📊 Información:")
    print(f"   Token Type: {token_data.get('token_type', 'Bearer')}")
    print(f"   Usuario: {token_data.get('username', 'N/A')}")
    print(f"   Obtenido: {token_data.get('obtained_at', 'N/A')}")
    print(f"   Expira: {token_data.get('expires_at', 'N/A')}")
    
    print(f"\n💻 Ejemplo de uso con curl:")
    print(f'curl -H "Authorization: Bearer {token_data["id_token"]}" \\')
    print(f'     https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/dev/traders')
    
    print(f"\n🐍 Ejemplo de uso con Python requests:")
    print(f'''
headers = {{
    "Authorization": "Bearer {token_data['id_token'][:30]}...",
    "Content-Type": "application/json"
}}
response = requests.get(
    "https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/dev/traders",
    headers=headers
)
''')
    
    print("="*70 + "\n")


def main():
    parser = argparse.ArgumentParser(
        description='Obtener token de Cognito para testing de API',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='''
Ejemplos:
  # Autenticarse con usuario existente
  python get_cognito_token.py -u user@example.com -p MyPassword123!
  
  # Crear nuevo usuario y autenticarse
  python get_cognito_token.py --create-user -u newuser@example.com -p MyPassword123!
  
  # Usar credenciales guardadas
  python get_cognito_token.py --use-saved
  
  # Ver token guardado
  python get_cognito_token.py --show-saved
        '''
    )
    
    parser.add_argument('-u', '--username', help='Username (normalmente el email)')
    parser.add_argument('-p', '--password', help='Contraseña del usuario')
    parser.add_argument('--create-user', action='store_true', help='Crear nuevo usuario antes de autenticar')
    parser.add_argument('--use-saved', action='store_true', help='Usar credenciales guardadas')
    parser.add_argument('--show-saved', action='store_true', help='Mostrar token guardado sin autenticar')
    parser.add_argument('--save', action='store_true', help='Guardar credenciales para uso futuro')
    
    args = parser.parse_args()
    
    print("="*70)
    print("🔐 AWS Cognito - Obtener Token de Autenticación")
    print("="*70)
    print(f"User Pool ID: {USER_POOL_ID}")
    print(f"App Client ID: {APP_CLIENT_ID}")
    print(f"Region: {REGION}")
    print(f"Profile: {PROFILE}")
    print("="*70 + "\n")
    
    # Mostrar token guardado
    if args.show_saved:
        token_data = load_token()
        if token_data:
            print_token_info(token_data)
        else:
            print("❌ No hay token guardado o ha expirado")
            print("   Autentica primero con -u y -p")
        return
    
    # Usar credenciales guardadas
    if args.use_saved:
        creds = load_credentials()
        if not creds:
            print("❌ No hay credenciales guardadas")
            print("   Autentica primero con -u y -p --save")
            return
        
        args.username = creds.get('username')
        args.password = creds.get('password')
    
    # Validar que tenemos username y password
    if not args.username or not args.password:
        print("❌ Se requiere username y password")
        print("   Usa: -u USERNAME -p PASSWORD")
        print("   O: --use-saved (si ya guardaste credenciales)")
        parser.print_help()
        return
    
    # Crear usuario si se solicita
    if args.create_user:
        success = create_user(args.username, args.password)
        if not success:
            return
        print()
    
    # Autenticar
    auth_result = authenticate_user(args.username, args.password)
    if not auth_result:
        return
    
    # Guardar credenciales si se solicita
    if args.save:
        save_credentials(args.username, args.password)
    
    # Guardar y mostrar token
    token_data = {
        'id_token': auth_result['IdToken'],
        'access_token': auth_result['AccessToken'],
        'refresh_token': auth_result.get('RefreshToken'),
        'token_type': auth_result.get('TokenType', 'Bearer'),
        'expires_in': auth_result.get('ExpiresIn', 3600),
        'username': args.username
    }
    
    # Calcular expiración
    expires_in = token_data['expires_in']
    expires_at = (datetime.now() + timedelta(seconds=expires_in)).isoformat()
    token_data['expires_at'] = expires_at
    token_data['obtained_at'] = datetime.now().isoformat()
    
    save_token(auth_result, args.username)
    print_token_info(token_data)


if __name__ == "__main__":
    main()
