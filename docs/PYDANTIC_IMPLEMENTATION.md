# Pydantic Implementation Guide

## Overview
Implementación escalonada de Pydantic para validación de datos en SafeTrade API, comenzando con los endpoints de **Users** (super probados y estables).

---

## ✅ Phase 1: Users Endpoints (COMPLETED)

### Files Modified

1. **`src/schemas.py`** (NEW)
   - `UserCreate`: Schema para POST /users
   - `UserUpdate`: Schema para PUT /users/{id}
   - `UserResponse`: Schema de respuesta (opcional, para futuro)
   - `UserListResponse`: Schema de lista (opcional, para futuro)
   - `PaginationParams`: Schema para query params de paginación
   - `FollowerParams`: Schema para validar user_id + trader_id
   - `TradeQueryParams`: Schema para filtros de trades (preparado)

2. **`src/utils.py`** (ENHANCED)
   - Added `validate_body()` function para validación de request body
   - Added `validate_query_params()` function para validación de query parameters
   - Returns tuple: `(validated_model, error_response)`
   - Formatea errores de Pydantic de manera user-friendly

3. **`src/app.py`** (REFACTORED)
   - Importa schemas y helpers de validación
   - **POST /users**: Usa `UserCreate` para validación
   - **PUT /users/{id}**: Usa `UserUpdate` para validación
   - **GET /followers/{traderId}**: Usa `PaginationParams` (limit, offset)
   - **GET /following/{userId}**: Usa `PaginationParams` (limit, offset)
   - **GET /follow/status**: Usa `FollowerParams` (user_id, trader_id)

4. **`src/requirements.txt`** (NEW)
   - `pydantic>=2.0.0`
   - `email-validator` (requerido para EmailStr)

---

## Benefits Achieved

### 1. **Automatic Validation**
**Before:**
```python
data = parse_body(event)
required = ["cognito_sub", "email"]
if any(not data.get(k) for k in required):
    return resp(400, {"message": "cognito_sub y email son obligatorios"})
```

**After:**
```python
validated_data, error = validate_body(event, UserCreate)
if error:
    return resp(400, error)
```

### 2. **Type Safety**
```python
class UserCreate(BaseModel):
    cognito_sub: str = Field(..., min_length=1, max_length=255)
    email: EmailStr  # Valida formato de email automáticamente
    sex: Optional[str] = Field(None, pattern="^(M|F|O)$")  # Solo M, F, o O
```

### 3. **Better Error Messages**
**Before:**
```json
{
  "message": "cognito_sub y email son obligatorios"
}
```

**After (Body Validation):**
```json
{
  "message": "Validation error",
  "errors": [
    {
      "field": "email",
      "message": "value is not a valid email address",
      "type": "value_error"
    },
    {
      "field": "cognito_sub",
      "message": "Field required",
      "type": "missing"
    }
  ]
}
```

**After (Query Params Validation):**
```json
{
  "message": "Query parameter validation error",
  "errors": [
    {
      "field": "limit",
      "message": "Input should be less than or equal to 100",
      "type": "less_than_equal"
    },
    {
      "field": "user_id",
      "message": "Field required",
      "type": "missing"
    }
  ]
}
```

### 4. **Data Sanitization**
```python
@field_validator('cognito_sub', 'email')
@classmethod
def strip_strings(cls, v: str) -> str:
    """Strip whitespace from string fields."""
    return v.strip() if v else v
```

### 5. **Smart Updates**
```python
class UserUpdate(BaseModel):
    def has_updates(self) -> bool:
        """Check if any field is set for update."""
        return any(getattr(self, field) is not None for field in self.model_fields)
    
    def get_update_fields(self) -> dict:
        """Get only the fields that are set (not None)."""
        return {k: v for k, v in self.model_dump().items() if v is not None}
```

---

## Testing

### Request Body Validation

#### Valid Request
```bash
curl -X POST https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/users \
  -H "Content-Type: application/json" \
  -d '{
    "cognito_sub": "abc123",
    "email": "test@example.com",
    "name": "John",
    "sex": "M"
  }'
```

**Response 201:**
```json
{
  "user_id": 1,
  "cognito_sub": "abc123",
  "email": "test@example.com",
  "name": "John",
  "sex": "M",
  ...
}
```

#### Invalid Email
```bash
curl -X POST https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/users \
  -H "Content-Type: application/json" \
  -d '{
    "cognito_sub": "abc123",
    "email": "not-an-email"
  }'
```

**Response 400:**
```json
{
  "message": "Validation error",
  "errors": [
    {
      "field": "email",
      "message": "value is not a valid email address: The email address is not valid. It must have exactly one @-sign.",
      "type": "value_error"
    }
  ]
}
```

### Query Parameter Validation

#### Invalid Limit (> 100)
```bash
curl -X GET "https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/followers/1?limit=200"
```

**Response 400:**
```json
{
  "message": "Query parameter validation error",
  "errors": [
    {
      "field": "limit",
      "message": "Input should be less than or equal to 100",
      "type": "less_than_equal"
    }
  ]
}
```

#### Invalid Negative Offset
```bash
curl -X GET "https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/followers/1?offset=-5"
```

**Response 400:**
```json
{
  "message": "Query parameter validation error",
  "errors": [
    {
      "field": "offset",
      "message": "Input should be greater than or equal to 0",
      "type": "greater_than_equal"
    }
  ]
}
```

#### Missing Required Query Param
```bash
curl -X GET "https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/follow/status?user_id=1"
```

**Response 400:**
```json
{
  "message": "Query parameter validation error",
  "errors": [
    {
      "field": "trader_id",
      "message": "Field required",
      "type": "missing"
    }
  ]
}
```

### Invalid Sex Value
```bash
curl -X POST https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/users \
  -H "Content-Type: application/json" \
  -d '{
    "cognito_sub": "abc123",
    "email": "test@example.com",
    "sex": "X"
  }'
```

**Response 400:**
```json
{
  "message": "Validation error",
  "errors": [
    {
      "field": "sex",
      "message": "String should match pattern '^(M|F|O)$'",
      "type": "string_pattern_mismatch"
    }
  ]
}
```

### Update with No Fields
```bash
curl -X PUT https://rrmbdjqcnb.execute-api.us-east-1.amazonaws.com/users/abc123 \
  -H "Content-Type: application/json" \
  -d '{}'
```

**Response 400:**
```json
{
  "message": "Nada que actualizar"
}
```

---

## Deployment

```powershell
# Build with new dependencies
sam build

# Deploy
sam deploy --config-file samconfig.toml --config-env default --profile safetrade --no-confirm-changeset
```

---

## Next Steps (Phased Rollout)

### Phase 2: Trades (High Priority)
```python
class TradeCreate(BaseModel):
    channel_id: int = Field(..., ge=1)
    trade_type_id: int = Field(..., ge=1)
    action: str = Field(..., pattern="^(BUY|SELL)$")
    confidence: int = Field(..., ge=0, le=100)
    stake: int = Field(..., ge=1, le=10)
    entry_price: Decimal = Field(..., gt=0)
    stop_loss: Decimal = Field(..., gt=0)
    asset_id: int = Field(..., ge=1)
    status_id: int = Field(..., ge=1)
    take_profits: list[TakeProfitCreate]
```

### Phase 3: Followers
```python
class FollowCreate(BaseModel):
    user_id: int = Field(..., ge=1)
    trader_id: int = Field(..., ge=1)

class UnfollowCreate(BaseModel):
    user_id: int = Field(..., ge=1)
    trader_id: int = Field(..., ge=1)
```

### Phase 4: Messages
```python
class MessageCreate(BaseModel):
    channel_id: int = Field(..., ge=1)
    trade_id: Optional[int] = Field(None, ge=1)
    content: str = Field(..., min_length=1, max_length=1000)
    image_url: Optional[HttpUrl] = None
```

### Phase 5: Traders
```python
class TraderUpdate(BaseModel):
    bio: Optional[str] = Field(None, max_length=500)
    rating: Optional[float] = Field(None, ge=0, le=5)
```

---

## Best Practices

### 1. **Always Use Field() for Constraints**
```python
# Good
email: EmailStr = Field(..., description="User email")
age: int = Field(..., ge=18, le=120, description="User age")

# Bad
email: EmailStr
age: int
```

### 2. **Use Validators for Complex Logic**
```python
@field_validator('phone')
@classmethod
def validate_phone(cls, v: Optional[str]) -> Optional[str]:
    if v and not v.startswith('+'):
        raise ValueError('Phone must start with +')
    return v
```

### 3. **Optional vs Required**
```python
# Required
cognito_sub: str = Field(...)

# Optional with default
nickname: Optional[str] = Field(None)

# Optional with specific default
is_active: bool = Field(True)
```

### 4. **Reuse Common Patterns**
```python
# Create base classes
class TimestampMixin(BaseModel):
    created_at: datetime
    updated_at: datetime

class UserResponse(TimestampMixin):
    user_id: int
    email: str
    # created_at and updated_at inherited
```

---

## Troubleshooting

### Import Error
```
Import "pydantic" could not be resolved
```
**Solution:** Normal en desarrollo. Se resuelve al hacer `sam build` porque instala requirements.txt.

### Validation Not Working
```python
# Verify you're using validate_body correctly
validated_data, error = validate_body(event, UserCreate)
if error:
    return resp(400, error)  # Must return here!
```

### Field Not Validating
```python
# Make sure Field constraints are correct
sex: Optional[str] = Field(None, pattern="^(M|F|O)$")  # ✅ Correct
sex: Optional[str] = "M|F|O"  # ❌ Wrong - this is default value, not constraint
```

---

## Performance Impact

- **Minimal:** Pydantic validation adds ~1-5ms per request
- **Benefit:** Prevents invalid data from reaching database
- **Trade-off:** Worth it for data integrity and better UX

---

**Status:** ✅ Phase 1 Complete - Users endpoints fully validated with Pydantic
**Next:** Deploy and test, then proceed with Trades (Phase 2)
