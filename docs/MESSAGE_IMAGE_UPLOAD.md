# Message Image Upload - Implementation Guide

## Cambios Implementados

### 1. Schema Update (schemas.py)
- **Antes**: `image_url: Optional[str]` - URL de imagen proporcionada por el cliente
- **Ahora**: `image: Optional[str]` - Imagen en formato base64 que se sube a S3

```python
class MessageCreate(BaseModel):
    channel_id: int
    trade_id: Optional[int] = None
    content: Optional[str] = None
    image: Optional[str] = None  # Base64 encoded image
    
    @model_validator(mode='after')
    def at_least_one_content(self):
        if not self.content and not self.image:
            raise ValueError('Debe proporcionar al menos contenido o una imagen')
        return self
```

### 2. Handler Update (app.py)
El endpoint `POST /messages` ahora:
1. Recibe imagen en base64 (con o sin data URL prefix)
2. Decodifica y valida la imagen
3. Genera filename único: `messages/{channel_id}/{timestamp}_{uuid}.{ext}`
4. Sube a S3 con permisos públicos de lectura
5. Guarda la URL de S3 en `image_url` de la base de datos

```python
# Soporta ambos formatos:
# 1. Con prefix: "data:image/jpeg;base64,/9j/4AAQ..."
# 2. Sin prefix: "/9j/4AAQ..." (asume JPEG por defecto)

# S3 Upload
s3_client.put_object(
    Bucket=bucket_name,
    Key=filename,
    Body=image_bytes,
    ContentType=mime_type,
    CacheControl='max-age=31536000'
)

# URL generada: https://safetrade-message-images-{AccountId}.s3.us-east-1.amazonaws.com/messages/6/20251205_120030_a1b2c3d4.jpg
```

### 3. Infrastructure (template.yaml)

**Nuevo Recurso: S3 Bucket**
```yaml
MessageImagesBucket:
  Type: AWS::S3::Bucket
  Properties:
    BucketName: safetrade-message-images-{AccountId}
    PublicAccessBlockConfiguration:
      BlockPublicAcls: false
      BlockPublicPolicy: false
    CorsConfiguration:
      AllowedOrigins: ['*']
      AllowedMethods: [GET, HEAD]
    LifecycleConfiguration:
      ExpirationInDays: 365  # Auto-delete after 1 year
```

**Permisos Agregados a CrudFunction**
```yaml
- Effect: Allow
  Action:
    - s3:PutObject
    - s3:PutObjectAcl
  Resource: !Sub ${MessageImagesBucket.Arn}/*
```

**Variable de Entorno**
```yaml
Environment:
  Variables:
    S3_BUCKET_NAME: !Ref MessageImagesBucket
```

## API Usage

### Request Example (Postman/cURL)

**Endpoint:** `POST /messages`

**Headers:**
```
Content-Type: application/json
Authorization: Bearer {JWT_TOKEN}
```

**Body:**
```json
{
  "channel_id": 6,
  "content": "Check out this screenshot!",
  "image": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8/5+hHgAHggJ/PchI7wAAAABJRU5ErkJggg=="
}
```

**Response (201):**
```json
{
  "message_id": 123,
  "channel_id": 6,
  "trade_id": null,
  "content": "Check out this screenshot!",
  "image_url": "https://safetrade-message-images-355202574237.s3.us-east-1.amazonaws.com/messages/6/20251205_143022_a1b2c3d4.png",
  "created_at": "2025-12-05T14:30:22.123Z"
}
```

### Error Responses

**400 - Validation Error**
```json
{
  "message": "Debe proporcionar al menos contenido o una imagen"
}
```

**401 - Unauthorized**
```json
{
  "message": "Usuario no autenticado o no encontrado"
}
```

**403 - Forbidden**
```json
{
  "message": "No tienes permiso para publicar en este canal"
}
```

**500 - S3 Upload Error**
```json
{
  "message": "Error al subir imagen",
  "detail": "S3 error details..."
}
```

## Deployment Steps

1. **Build & Deploy:**
```powershell
# Clean build
Remove-Item -Recurse -Force .aws-sam\build -ErrorAction SilentlyContinue
sam build --parallel

# Deploy
sam deploy --config-file samconfig.toml --config-env default --profile safetrade --no-confirm-changeset
```

2. **Verify S3 Bucket:**
```powershell
aws s3 ls --profile safetrade | Select-String "safetrade-message-images"
```

3. **Get Bucket URL:**
```powershell
aws cloudformation describe-stacks --stack-name safetrade --profile safetrade --query "Stacks[0].Outputs[?OutputKey=='MessageImagesBucketUrl'].OutputValue" --output text
```

## Testing

### From React Native (example)
```typescript
import * as ImagePicker from 'expo-image-picker';
import * as FileSystem from 'expo-file-system';

async function sendMessageWithImage(channelId: number, content: string, imageUri: string) {
  // Convert image to base64
  const base64 = await FileSystem.readAsStringAsync(imageUri, {
    encoding: FileSystem.EncodingType.Base64,
  });
  
  // Detect mime type
  const mimeType = imageUri.endsWith('.png') ? 'image/png' : 'image/jpeg';
  const imageData = `data:${mimeType};base64,${base64}`;
  
  // Send request
  const response = await fetch('https://API_URL/messages', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'Authorization': `Bearer ${jwtToken}`,
    },
    body: JSON.stringify({
      channel_id: channelId,
      content: content,
      image: imageData,
    }),
  });
  
  return await response.json();
}
```

## Database Schema (No Changes)

La tabla `message` ya tenía la columna `image_url`:
```sql
CREATE TABLE message (
    message_id SERIAL PRIMARY KEY,
    channel_id INTEGER NOT NULL REFERENCES channel(channel_id),
    trade_id INTEGER REFERENCES trade(trade_id),
    content TEXT,
    image_url VARCHAR(500),
    created_at TIMESTAMP DEFAULT NOW()
);
```

## Security Considerations

1. **Public Read Access**: Las imágenes son públicas (cualquiera con la URL puede verlas)
2. **No Size Validation**: Actualmente no hay límite de tamaño (agregar validación si es necesario)
3. **No Content Type Validation**: Confía en el cliente para mime type (mejorar con análisis de bytes)
4. **Auto-deletion**: Las imágenes se eliminan automáticamente después de 1 año
5. **Channel Ownership**: Solo el owner del canal puede publicar mensajes

## Future Improvements

1. **Image Validation**: Validar que realmente sea una imagen usando PIL/Pillow
2. **Size Limits**: Agregar límite de tamaño (ej: 5MB max)
3. **Image Optimization**: Resize/compress automáticamente en Lambda
4. **Thumbnails**: Generar thumbnails para mejor performance
5. **CDN**: Usar CloudFront para mejor distribución global
6. **Virus Scanning**: Integrar con AWS Macie o ClamAV

## Cost Estimation

- **S3 Storage**: ~$0.023/GB/month
- **S3 PUT Requests**: $0.005 per 1,000 requests
- **S3 GET Requests**: $0.0004 per 1,000 requests
- **Data Transfer**: First 1GB free, then $0.09/GB

**Example**: 1,000 messages with 500KB images = 500MB storage = ~$0.01/month

## Rollback Plan

Si hay problemas con S3:

1. **Revertir schema.py**:
```python
image_url: Optional[str] = Field(None, max_length=500)  # Back to URL
```

2. **Revertir app.py**: Eliminar lógica de S3 upload

3. **Redeploy**:
```powershell
sam build && sam deploy --config-file samconfig.toml --profile safetrade
```

4. **Eliminar bucket** (opcional):
```powershell
aws s3 rb s3://safetrade-message-images-{AccountId} --force --profile safetrade
```
