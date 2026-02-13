"""
Pydantic models for request/response validation.
"""
from typing import Optional
from datetime import datetime
from decimal import Decimal
from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator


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


# Removed unused response schemas (UserResponse, UserListResponse)


# ============================================
# QUERY PARAMETER MODELS
# ============================================

class CursorPaginationParams(BaseModel):
    """Schema for unified cursor-based pagination query parameters."""
    limit: int = Field(default=50, ge=1, le=100, description="Number of items to return (max: 100)")
    after_timestamp: Optional[str] = Field(None, description="ISO 8601 timestamp for cursor pagination")
    after_id: Optional[str] = Field(None, description="Cursor ID for pagination (format: 'type:123')")
    
    @field_validator('after_timestamp')
    @classmethod
    def validate_timestamp(cls, v: Optional[str]) -> Optional[str]:
        """Validate timestamp format if provided."""
        if v:
            try:
                # Try to parse as ISO 8601
                from datetime import datetime
                datetime.fromisoformat(v.replace('Z', '+00:00'))
            except ValueError:
                raise ValueError('after_timestamp must be a valid ISO 8601 timestamp')
        return v
    
    @field_validator('after_id')
    @classmethod
    def validate_after_id(cls, v: Optional[str]) -> Optional[str]:
        """Validate cursor ID format if provided."""
        if v:
            if ':' not in v:
                raise ValueError('after_id must be in format "type:id" (e.g., "trade:123")')
            parts = v.split(':', 1)
            if len(parts) != 2 or not parts[1].isdigit():
                raise ValueError('after_id must be in format "type:id" with numeric ID')
        return v


class PaginationParams(BaseModel):
    """Schema for offset-based pagination query parameters (deprecated - use CursorPaginationParams)."""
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
    stake: int = Field(..., ge=1, le=100, description="Stake level 1-100")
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


class TradeListQuery(CursorPaginationParams):
    """Schema for trade list query parameters with cursor-based pagination."""
    channel_id: Optional[int] = Field(None, ge=1, description="Filter by channel ID")
    trade_type_id: Optional[int] = Field(None, ge=1, description="Filter by trade type ID")
    product_id: Optional[int] = Field(None, ge=1, description="Filter by product ID")
    asset_id: Optional[int] = Field(None, ge=1, description="Filter by asset ID")
    status_id: Optional[int] = Field(None, ge=1, description="Filter by status ID")
    action: Optional[str] = Field(None, pattern="^(BUY|SELL)$", description="Filter by action")
    include_trader_details: bool = Field(default=False, description="Include trader details in each trade")
    
    @field_validator('action')
    @classmethod
    def uppercase_action(cls, v: Optional[str]) -> Optional[str]:
        """Convert action to uppercase."""
        return v.upper() if v else v


class TraderListQuery(CursorPaginationParams):
    """Schema for trader list query parameters with cursor-based pagination."""
    user_id: Optional[int] = Field(None, ge=1, description="Filter by user ID")
    trader_type_id: Optional[int] = Field(None, ge=1, description="Filter by trader type ID")
    trader_id: Optional[int] = Field(None, ge=1, description="Filter by single trader ID (mutually exclusive with trader_ids)")
    search: Optional[str] = Field(None, max_length=100, description="Search by trader name (name + last_name) or nickname")


class TradeMessageChannelQuery(CursorPaginationParams):
    """Schema for trade-message-channel query parameters."""
    trade_type_id: Optional[int] = Field(None, ge=1, description="Filter by trade type ID")
    product_id: Optional[int] = Field(None, ge=1, description="Filter by product ID")
    asset_id: Optional[int] = Field(None, ge=1, description="Filter by asset ID")
    status_id: Optional[int] = Field(None, ge=1, description="Filter by status ID (exclusive with status_ids)")
    action: Optional[str] = Field(None, pattern="^(BUY|SELL)$", description="Filter by trade action")
    include_trader_details: bool = Field(default=False, description="Include trader details in each trade")
    
    @field_validator('action')
    @classmethod
    def uppercase_action(cls, v: Optional[str]) -> Optional[str]:
        """Convert action to uppercase."""
        return v.upper() if v else v


# Removed unused query schema (TradeChannelQuery)


# ============================================
# MESSAGE MODELS
# ============================================

class MessageCreate(BaseModel):
    """Schema for creating a new message."""
    channel_id: int = Field(..., ge=1, description="Channel ID")
    trade_id: Optional[int] = Field(None, ge=1, description="Related trade ID (optional)")
    content: Optional[str] = Field(None, max_length=2000, description="Message content")
    image: Optional[str] = Field(None, description="Base64 encoded image (e.g., 'data:image/jpeg;base64,...')")

    @model_validator(mode='after')
    def at_least_one_content(self):
        """Ensure at least content or image is provided."""
        if not self.content and not self.image:
            raise ValueError('Debe proporcionar al menos contenido o una imagen')
        return self


# ============================================
# READ TRACKING MODELS
# ============================================

class MarkReadRequest(BaseModel):
    """Schema for marking trades/messages as read."""
    user_id: int = Field(..., ge=1, description="User ID marking items as read")
    item_type: str = Field(..., description="Item type: trade or message")
    item_id: Optional[int] = Field(None, ge=1, description="Single item ID to mark as read")
    item_ids: Optional[list[int] | str] = Field(
        default=None,
        description="List of item IDs or comma-separated string of IDs"
    )
    channel_id: Optional[int] = Field(None, ge=1, description="Channel ID context (optional)")

    @field_validator('item_type')
    @classmethod
    def normalize_item_type(cls, v: str) -> str:
        v = (v or '').strip().lower()
        if v not in ('trade', 'message'):
            raise ValueError("item_type must be 'trade' or 'message'")
        return v

    @field_validator('item_ids')
    @classmethod
    def parse_item_ids(cls, v):
        if v is None:
            return v
        if isinstance(v, str):
            try:
                parts = [p.strip() for p in v.split(',') if p.strip()]
                return [int(p) for p in parts]
            except Exception:
                raise ValueError('item_ids must be a comma-separated list of integers')
        if isinstance(v, list):
            try:
                return [int(x) for x in v]
            except Exception:
                raise ValueError('item_ids must be a list of integers')
        raise ValueError('item_ids must be a list of integers or a comma-separated string')

    @model_validator(mode='after')
    def ensure_ids_present(self):
        # If only item_id provided, coalesce into item_ids list for simpler handling
        if (self.item_ids is None or len(self.item_ids) == 0) and self.item_id is not None:
            self.item_ids = [self.item_id]
        if not self.item_ids:
            raise ValueError('Provide item_id or item_ids')
        return self

    def get_ids(self) -> list[int]:
        return list(self.item_ids or ([] if self.item_id is None else [self.item_id]))


class UnreadCountsQuery(BaseModel):
    """Schema for unread counts query parameters."""
    user_id: int = Field(..., ge=1, description="User ID for unread counts")


# ============================================
# APPLE STOREKIT 2 NOTIFICATION MODELS
# ============================================

class AppleTransactionInfo(BaseModel):
    """Schema for Apple transaction information (decoded from JWS)."""
    originalTransactionId: str = Field(..., description="Original transaction ID from Apple")
    transactionId: str = Field(..., description="Unique transaction ID for this event")
    productId: str = Field(..., description="Apple product ID (e.g., com.app.trader1)")
    purchaseDate: Optional[int] = Field(None, description="Purchase timestamp (milliseconds)")
    expiresDate: Optional[int] = Field(None, description="Expiration timestamp (milliseconds)")
    transactionReason: Optional[str] = Field(None, description="Reason for transaction")
    type: Optional[str] = Field(None, description="Transaction type")


class AppleRenewalInfo(BaseModel):
    """Schema for Apple renewal information (decoded from JWS)."""
    originalTransactionId: str = Field(..., description="Original transaction ID")
    autoRenewProductId: Optional[str] = Field(None, description="Product ID for auto-renewal")
    autoRenewStatus: Optional[int] = Field(None, description="Auto-renew status (1=on, 0=off)")
    expirationIntent: Optional[int] = Field(None, description="Reason for expiration")


class AppleNotificationData(BaseModel):
    """Schema for the data field in Apple Server Notifications."""
    signedTransactionInfo: str = Field(..., description="JWS-encoded transaction info")
    signedRenewalInfo: Optional[str] = Field(None, description="JWS-encoded renewal info")
    status: Optional[int] = Field(None, description="Subscription status")
    environment: Optional[str] = Field(None, description="Sandbox or Production")


class AppleNotificationPayload(BaseModel):
    """Schema for Apple App Store Server Notification V2."""
    notificationType: str = Field(..., description="Type of notification (SUBSCRIBED, DID_RENEW, EXPIRED, etc.)")
    subtype: Optional[str] = Field(None, description="Notification subtype")
    notificationUUID: str = Field(..., description="Unique identifier for this notification")
    data: AppleNotificationData = Field(..., description="Notification data containing signed JWS")
    version: Optional[str] = Field(None, description="Notification version")
    signedDate: Optional[int] = Field(None, description="Date notification was signed")


# ============================================
# GOOGLE PLAY BILLING NOTIFICATION MODELS
# ============================================

class GoogleSubscriptionNotification(BaseModel):
    """Schema for Google Play subscription notification."""
    version: str = Field(..., description="Version of the notification (1.0)")
    notificationType: int = Field(..., description="Type of notification (1-13)")
    purchaseToken: str = Field(..., description="Purchase token identifying the subscription")
    subscriptionId: str = Field(..., description="Product ID (e.g., trader1_monthly)")


class GoogleOneTimeProductNotification(BaseModel):
    """Schema for Google Play one-time product notification."""
    version: str = Field(..., description="Version of the notification (1.0)")
    notificationType: int = Field(..., description="Type of notification (1-4)")
    purchaseToken: str = Field(..., description="Purchase token identifying the purchase")
    sku: str = Field(..., description="Product SKU")


class GoogleDeveloperNotification(BaseModel):
    """Schema for Google Play Developer Notification (Real-Time Developer Notifications)."""
    version: str = Field(..., description="API version of the notification")
    packageName: str = Field(..., description="Package name of the app")
    eventTimeMillis: str = Field(..., description="Timestamp when event occurred (milliseconds)")
    subscriptionNotification: Optional[GoogleSubscriptionNotification] = Field(None, description="Subscription notification data")
    oneTimeProductNotification: Optional[GoogleOneTimeProductNotification] = Field(None, description="One-time product notification data")
    testNotification: Optional[dict] = Field(None, description="Test notification from Google")


class GooglePubSubMessage(BaseModel):
    """Schema for Google Cloud Pub/Sub message wrapper."""
    message: dict = Field(..., description="Pub/Sub message containing data and attributes")
    subscription: str = Field(..., description="Pub/Sub subscription name")


class GoogleNotificationPayload(BaseModel):
    """Schema for the outer Google Pub/Sub payload."""
    message: dict = Field(..., description="Contains 'data' (base64 encoded DeveloperNotification) and 'messageId'")
    subscription: str = Field(..., description="Pub/Sub subscription path")


# ============================================
# TRADER STATISTICS MODELS
# ============================================

class TraderStatistics(BaseModel):
    """Schema for trader performance statistics."""
    trader_id: int = Field(..., ge=1, description="Trader ID")
    username: str = Field(..., max_length=100, description="Trader username")
    period: str = Field(..., pattern="^(WEEKLY|MONTHLY|QUARTERLY|ANNUAL)$", description="Time period")
    total_pnl_percent: Decimal = Field(..., description="Total PnL percentage (sum of all trades)")
    total_portfolio_impact_percent: Decimal = Field(..., description="Total portfolio impact percentage across closed trades in period")
    winning_trades: int = Field(..., ge=0, description="Number of trades with positive PnL")
    losing_trades: int = Field(..., ge=0, description="Number of trades with negative PnL")
    total_trades: int = Field(..., ge=0, description="Total number of closed trades")
    avg_win_percent: Optional[Decimal] = Field(None, description="Average PnL % for winning trades")
    avg_loss_percent: Optional[Decimal] = Field(None, description="Average PnL % for losing trades (negative value)")
    avg_portfolio_impact_percent: Optional[Decimal] = Field(None, description="Average portfolio impact percentage across closed trades in period")
    max_drawdown_percent: Decimal = Field(..., description="Maximum drawdown in percentage")
    period_start: datetime = Field(..., description="Start date of the period")
    period_end: datetime = Field(..., description="End date of the period")


class TraderStatisticsQuery(CursorPaginationParams):
    """Schema for trader statistics query parameters."""
    trader_id: Optional[int] = Field(None, ge=1, description="Filter by single trader ID")
    period: Optional[str] = Field(
        default="MONTHLY",
        pattern="^(WEEKLY|MONTHLY|QUARTERLY|ANNUAL)$",
        description="Time period for statistics (WEEKLY, MONTHLY, QUARTERLY, ANNUAL)"
    )
    
    @field_validator('period')
    @classmethod
    def uppercase_period(cls, v: Optional[str]) -> Optional[str]:
        """Convert period to uppercase."""
        return v.upper() if v else v
