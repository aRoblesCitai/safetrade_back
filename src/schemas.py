"""
Pydantic models for request/response validation.
"""
from typing import Optional
from datetime import datetime
from decimal import Decimal
from pydantic import BaseModel, EmailStr, Field, field_validator


# ============================================
# USER MODELS
# ============================================

class UserCreate(BaseModel):
    """Schema for creating a new user."""
    cognito_sub: str = Field(..., min_length=1, max_length=255, description="Cognito subject ID")
    email: EmailStr = Field(..., description="User email address")
    nickname: Optional[str] = Field(None, max_length=100, description="User nickname")
    name: Optional[str] = Field(None, max_length=100, description="User first name")
    last_name: Optional[str] = Field(None, max_length=100, description="User last name")
    phone: Optional[str] = Field(None, max_length=20, description="User phone number")
    avatar_url: Optional[str] = Field(None, max_length=500, description="URL to user avatar")
    sex: Optional[str] = Field(None, pattern="^(Male|Female|N/A)$", description="User sex: Male, Female, or N/A")
    
    @field_validator('cognito_sub', 'email')
    @classmethod
    def strip_strings(cls, v: str) -> str:
        """Strip whitespace from string fields."""
        return v.strip() if v else v


class UserUpdate(BaseModel):
    """Schema for updating an existing user."""
    nickname: Optional[str] = Field(None, max_length=100)
    name: Optional[str] = Field(None, max_length=100)
    last_name: Optional[str] = Field(None, max_length=100)
    phone: Optional[str] = Field(None, max_length=20)
    email: Optional[EmailStr] = None
    avatar_url: Optional[str] = Field(None, max_length=500)
    sex: Optional[str] = Field(None, pattern="^(Male|Female|N/A)$")
    country_id: Optional[int] = Field(None, ge=1, description="Country ID")
    
    @field_validator('email')
    @classmethod
    def strip_email(cls, v: Optional[str]) -> Optional[str]:
        """Strip whitespace from email."""
        return v.strip() if v else v
    
    def has_updates(self) -> bool:
        """Check if any field is set for update."""
        return any(getattr(self, field) is not None for field in self.model_fields)
    
    def get_update_fields(self) -> dict:
        """Get only the fields that are set (not None)."""
        return {k: v for k, v in self.model_dump().items() if v is not None}


class UserResponse(BaseModel):
    """Schema for user response."""
    user_id: int
    cognito_sub: str
    nickname: Optional[str] = None
    name: Optional[str] = None
    last_name: Optional[str] = None
    phone: Optional[str] = None
    email: str
    avatar_url: Optional[str] = None
    sex: Optional[str] = None
    country_id: Optional[int] = None
    country_name: Optional[str] = None
    flag_url: Optional[str] = None
    is_trader: Optional[bool] = None
    trader_id: Optional[int] = None
    created_at: datetime
    updated_at: datetime
    
    class Config:
        from_attributes = True


class UserListResponse(BaseModel):
    """Schema for paginated user list response."""
    items: list[UserResponse]
    
    class Config:
        from_attributes = True


# ============================================
# QUERY PARAMETER MODELS
# ============================================

class PaginationParams(BaseModel):
    """Schema for pagination query parameters."""
    limit: int = Field(default=20, ge=1, le=100, description="Number of items per page")
    offset: int = Field(default=0, ge=0, description="Number of items to skip")


class FollowerParams(BaseModel):
    """Schema for follower/following query parameters."""
    user_id: int = Field(..., ge=1, description="User ID")
    trader_id: int = Field(..., ge=1, description="Trader ID")


class TradeQueryParams(BaseModel):
    """Schema for trade query parameters."""
    limit: int = Field(default=20, ge=1, le=100, description="Number of trades to return")
    channel_id: Optional[int] = Field(None, ge=1, description="Filter by channel ID")
    status_id: Optional[int] = Field(None, ge=1, description="Filter by status ID")


# ============================================
# TRADE MODELS
# ============================================

class TakeProfit(BaseModel):
    """Schema for take profit detail."""
    status_id: int = Field(..., ge=1, description="Status ID for this take profit")
    take_profit: Decimal = Field(..., gt=0, description="Take profit price")
    
    class Config:
        from_attributes = True


class TradeCreate(BaseModel):
    """Schema for creating a new trade."""
    channel_id: int = Field(..., ge=1, description="Channel ID")
    trade_type_id: int = Field(..., ge=1, description="Trade type ID")
    product_id: int = Field(..., ge=1, description="Product ID")
    action: str = Field(..., pattern="^(BUY|SELL)$", description="Trade action: BUY or SELL")
    confidence: int = Field(..., ge=0, le=100, description="Confidence level 0-100")
    stake: int = Field(..., ge=1, le=10, description="Stake level 1-10")
    description: Optional[str] = Field(None, max_length=1000, description="Trade description")
    entry_price: Decimal = Field(..., gt=0, description="Entry price (must be positive)")
    stop_loss: Decimal = Field(..., gt=0, description="Stop loss price (must be positive)")
    asset_id: int = Field(..., ge=1, description="Asset ID")
    status_id: int = Field(default=4, ge=1, description="Status ID (default: 4 - Active)")
    details: Optional[list[TakeProfit]] = Field(
        default=None, 
        alias="take_profits",
        description="List of take profit targets"
    )
    
    class Config:
        populate_by_name = True  # Accept both 'details' and 'take_profits'
    
    @field_validator('action')
    @classmethod
    def uppercase_action(cls, v: str) -> str:
        """Convert action to uppercase."""
        return v.upper() if v else v
    
    @field_validator('stop_loss')
    @classmethod
    def validate_stop_loss(cls, v: Decimal, info) -> Decimal:
        """Validate stop loss is reasonable (basic check)."""
        if v <= 0:
            raise ValueError('Stop loss must be greater than 0')
        return v


class TradeUpdate(BaseModel):
    """Schema for updating an existing trade."""
    channel_id: Optional[int] = Field(None, ge=1)
    trade_type_id: Optional[int] = Field(None, ge=1)
    product_id: Optional[int] = Field(None, ge=1)
    action: Optional[str] = Field(None, pattern="^(BUY|SELL)$")
    confidence: Optional[int] = Field(None, ge=0, le=100)
    stake: Optional[int] = Field(None, ge=1, le=10)
    description: Optional[str] = Field(None, max_length=1000)
    entry_price: Optional[Decimal] = Field(None, gt=0)
    stop_loss: Optional[Decimal] = Field(None, gt=0)
    asset_id: Optional[int] = Field(None, ge=1)
    status_id: Optional[int] = Field(None, ge=1)
    
    @field_validator('action')
    @classmethod
    def uppercase_action(cls, v: Optional[str]) -> Optional[str]:
        """Convert action to uppercase."""
        return v.upper() if v else v
    
    def has_updates(self) -> bool:
        """Check if any field is set for update."""
        return any(getattr(self, field) is not None for field in self.model_fields)
    
    def get_update_fields(self) -> dict:
        """Get only the fields that are set (not None)."""
        return {k: v for k, v in self.model_dump().items() if v is not None}


class TradeListQuery(BaseModel):
    """Schema for trade list query parameters."""
    limit: int = Field(default=50, ge=1, le=100, description="Number of trades to return")
    after_id: Optional[str] = Field(None, description="Cursor-based pagination (format: 'trade:123')")
    channel_id: Optional[int] = Field(None, ge=1, description="Filter by channel ID")
    trade_type_id: Optional[int] = Field(None, ge=1, description="Filter by trade type ID")
    product_id: Optional[int] = Field(None, ge=1, description="Filter by product ID")
    asset_id: Optional[int] = Field(None, ge=1, description="Filter by asset ID")
    status_id: Optional[int] = Field(None, ge=1, description="Filter by status ID")
    action: Optional[str] = Field(None, pattern="^(BUY|SELL)$", description="Filter by action")
    
    @field_validator('action')
    @classmethod
    def uppercase_action(cls, v: Optional[str]) -> Optional[str]:
        """Convert action to uppercase."""
        return v.upper() if v else v


class TradeChannelQuery(BaseModel):
    """Schema for trade channel query parameters."""
    limit: int = Field(default=50, ge=1, le=100, description="Number of trades to return")
    after_id: Optional[str] = Field(None, description="Cursor-based pagination (format: 'trade:123')")
    trade_type_id: Optional[int] = Field(None, ge=1, description="Filter by trade type ID")
    product_id: Optional[int] = Field(None, ge=1, description="Filter by product ID")
    asset_id: Optional[int] = Field(None, ge=1, description="Filter by asset ID")
    status_id: Optional[int] = Field(None, ge=1, description="Filter by status ID")
    action: Optional[str] = Field(None, pattern="^(BUY|SELL)$", description="Filter by action")
    
    @field_validator('action')
    @classmethod
    def uppercase_action(cls, v: Optional[str]) -> Optional[str]:
        """Convert action to uppercase."""
        return v.upper() if v else v
