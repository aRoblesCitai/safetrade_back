"""Message endpoints for SafeTrade API."""
import os
import boto3
import base64
import uuid
from datetime import datetime
from db import fetch_all, fetch_one, execute_returning
from utils import resp, parse_body, validate_body
from schemas import MessageCreate
from services.auth_service import get_user_id_from_token as _get_user_id_from_token
from services.auth_service import verify_channel_ownership as _verify_channel_ownership
from services.notification_service import queue_trade_notification as _queue_trade_notification


def create_channel_message(event, qs, params):
    """
    Crear un nuevo mensaje en un canal y notificar vía WebSocket.
    Only the channel owner (trader) can create messages in their channel.
    User is authenticated via Cognito JWT token.
    
    Body:
        channel_id (int): Channel ID
        trade_id (int, optional): Related trade ID
        content (str, optional): Message text content
        image (str, optional): Base64 encoded image (data:image/jpeg;base64,...)
        
    Returns:
        201: Message created successfully
        400: Validation error
        401: User not authenticated
        403: User does not own the channel
        500: Database error or S3 upload error
    """
    # Extract user_id from Cognito token
    user_id = _get_user_id_from_token(event)
    if not user_id:
        return resp(401, {"message": "Usuario no autenticado o no encontrado"})
    
    # Validate request body with Pydantic
    validated_data, error = validate_body(event, MessageCreate)
    if error:
        return resp(400, error)
    
    # Verify channel ownership
    if not _verify_channel_ownership(validated_data.channel_id, user_id):
        return resp(403, {"message": "No tienes permiso para publicar en este canal"})
    
    # Upload image to S3 if provided
    image_url = None
    if validated_data.image:
        try:
            # Parse base64 image (format: "data:image/jpeg;base64,/9j/4AAQ...")
            if validated_data.image.startswith('data:'):
                # Extract mime type and base64 data
                header, base64_data = validated_data.image.split(',', 1)
                mime_type = header.split(':')[1].split(';')[0]  # e.g., "image/jpeg"
                extension = mime_type.split('/')[1]  # e.g., "jpeg"
            else:
                # Assume raw base64 without data URL prefix
                base64_data = validated_data.image
                extension = 'jpg'
                mime_type = 'image/jpeg'
            
            # Decode base64
            image_bytes = base64.b64decode(base64_data)
            
            # Generate unique filename
            timestamp = datetime.utcnow().strftime('%Y%m%d_%H%M%S')
            filename = f"messages/{validated_data.channel_id}/{timestamp}_{uuid.uuid4().hex[:8]}.{extension}"
            
            # Upload to S3
            s3_client = boto3.client('s3')
            bucket_name = os.environ.get('S3_BUCKET_NAME', 'safetrade-assets')  # Configure in template.yaml
            
            s3_client.put_object(
                Bucket=bucket_name,
                Key=filename,
                Body=image_bytes,
                ContentType=mime_type,
                CacheControl='max-age=31536000'  # Cache for 1 year
            )
            
            # Construct public URL
            region = os.environ.get('AWS_REGION', 'us-east-1')
            image_url = f"https://{bucket_name}.s3.{region}.amazonaws.com/{filename}"
            
        except Exception as e:
            print(f"Error uploading image to S3: {str(e)}")
            return resp(500, {"message": "Error al subir imagen", "detail": str(e)})
    
    # Insertar mensaje
    sql = """
        INSERT INTO public."message" (channel_id, trade_id, content, image_url)
        VALUES (%s, %s, %s, %s)
        RETURNING message_id, channel_id, trade_id, content, image_url, created_at;
    """
    row = execute_returning(sql, (
        validated_data.channel_id,
        validated_data.trade_id,
        validated_data.content,
        image_url
    ))
    
    if not row:
        return resp(500, {"message": "Error al crear mensaje"})
    
    # Notificar a través de WebSocket
    _queue_trade_notification(validated_data.channel_id, {
        "type": "new_message",
        "message": row
    })
    
    return resp(201, row)


def list_channel_messages(event, qs, params):
    """
    Obtener mensajes de un canal con paginación.
    
    Path Parameters:
        channelId (int): Channel ID
    
    Query Parameters:
        limit (str, optional): Número máximo de mensajes. Default: "50"
        offset (str, optional): Offset para paginación. Default: "0"
        order (str, optional): "asc" o "desc". Default: "desc"
    
    Returns:
        200: Paginated list of messages with total count
    """
    channel_id = int(params["channelId"])
    limit = int(qs.get("limit", "50"))
    offset = int(qs.get("offset", "0"))
    order = qs.get("order", "desc").upper()
    
    if order not in ["ASC", "DESC"]:
        order = "DESC"
    
    sql = f"""
        SELECT message_id, channel_id, trader_id, trade_id, content, image_url, created_at
        FROM public."message"
        WHERE channel_id = %s
        ORDER BY created_at {order}
        LIMIT %s OFFSET %s;
    """
    
    rows = fetch_all(sql, (channel_id, limit, offset))
    
    # Contar total de mensajes en el canal
    count_sql = 'SELECT COUNT(*) as total FROM public."message" WHERE channel_id = %s;'
    count_row = fetch_one(count_sql, (channel_id,))
    total = count_row["total"] if count_row else 0
    
    return resp(200, {
        "items": rows,
        "total": total,
        "limit": limit,
        "offset": offset
    })
