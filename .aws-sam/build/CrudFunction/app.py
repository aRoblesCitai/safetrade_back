import re
import logging
from utils import resp
from db import fetch_all

# Import modular routes
from routes import trades, traders, channels, messages, users, trade_updates, combined, read_status, reference, followers, statistics

# Import IAP services
from services import apple_iap, google_iap, purchase_tokens

# ---------- Tabla de rutas (método + regex) ----------
ROUTES = []

def route(method, pattern):
    """
    Decorator to register HTTP routes for the application.
    
    This decorator function registers HTTP routes by storing them in a global ROUTES list.
    Each route consists of an HTTP method, a compiled regex pattern, and a handler function.
    
    Args:
        method (str): The HTTP method for the route (GET, POST, PUT, DELETE, etc.).
                     Will be converted to uppercase internally.
        pattern (str): The URL pattern for the route. Will be compiled as a regex
                      with anchors (^pattern$) to match the entire URL path.
    
    Returns:
        function: A decorator function that registers the decorated function as a route handler.
    
    Example:
        @route('GET', '/users/(\\d+)')
        def get_user(user_id):
            return f"User {user_id}"
        
        @route('POST', '/users')
        def create_user():
            return "User created"
    """
    """Decorator para registrar rutas."""
    def _inner(func):
        ROUTES.append((method.upper(), re.compile(f"^{pattern}$"), func))
        return func
    return _inner

# ---------- Handlers USERS (delegated to routes.users) ----------
@route("GET", r"/users")
def list_users_route(event, qs, params):
    """
    GET /users?cursor=<int>&limit=<int>
    
    Retrieve a paginated list of users.
    
    Query Parameters:
        - cursor (optional): ID of the last user from the previous page for pagination
        - limit (optional): Number of users to return (default: 20, max: 100)
    
    Response 200:
        {
            "users": [
                {
                    "user_id": 1,
                    "cognito_user_id": "us-east-1_abc123",
                    "username": "john_doe",
                    "email": "john@example.com",
                    "full_name": "John Doe",
                    "bio": "Trader bio",
                    "created_at": "2025-01-01T12:00:00Z",
                    "updated_at": "2025-01-02T12:00:00Z"
                }
            ],
            "next_cursor": 21,
            "has_more": true
        }
    """
    return users.list_users(event, qs, params)

@route("POST", r"/users")
def create_user_route(event, qs, params):
    """
    POST /users
    
    Create a new user.
    
    Request Body:
        {
            "cognito_user_id": "us-east-1_abc123",
            "username": "john_doe",
            "email": "john@example.com",
            "full_name": "John Doe",
            "bio": "Optional bio"
        }
    
    Response 201:
        {
            "user_id": 1,
            "cognito_user_id": "us-east-1_abc123",
            "username": "john_doe",
            "email": "john@example.com",
            "full_name": "John Doe",
            "bio": "Optional bio",
            "created_at": "2025-01-01T12:00:00Z",
            "updated_at": "2025-01-01T12:00:00Z"
        }
    """
    return users.create_user(event, qs, params)

@route("GET", r"/users/(?P<id>[^/]+)")
def get_user_route(event, qs, params):
    """
    GET /users/{id}
    
    Get a single user by ID.
    
    Path Parameters:
        - id: User ID
    
    Response 200:
        {
            "user_id": 1,
            "cognito_user_id": "us-east-1_abc123",
            "username": "john_doe",
            "email": "john@example.com",
            "full_name": "John Doe",
            "bio": "Trader bio",
            "created_at": "2025-01-01T12:00:00Z",
            "updated_at": "2025-01-02T12:00:00Z"
        }
    
    Response 404:
        {"message": "User not found"}
    """
    return users.get_user(event, qs, params)

@route("PUT", r"/users/(?P<id>[^/]+)")
def update_user_route(event, qs, params):
    """
    PUT /users/{id}
    
    Update a user.
    
    Path Parameters:
        - id: User ID
    
    Request Body (all fields optional):
        {
            "username": "new_username",
            "email": "new@example.com",
            "full_name": "New Name",
            "bio": "Updated bio"
        }
    
    Response 200:
        {
            "user_id": 1,
            "cognito_user_id": "us-east-1_abc123",
            "username": "new_username",
            "email": "new@example.com",
            "full_name": "New Name",
            "bio": "Updated bio",
            "created_at": "2025-01-01T12:00:00Z",
            "updated_at": "2025-01-03T12:00:00Z"
        }
    """
    return users.update_user(event, qs, params)

@route("DELETE", r"/users/(?P<id>[^/]+)")
def delete_user_route(event, qs, params):
    """
    DELETE /users/{id}
    
    Delete a user.
    
    Path Parameters:
        - id: User ID
    
    Response 200:
        {"message": "User deleted successfully"}
    
    Response 404:
        {"message": "User not found"}
    """
    return users.delete_user(event, qs, params)

# ---------- Handlers TRADE UPDATES (delegated to routes.trade_updates) ----------
@route("GET", r"/trade-updates")
def list_trade_updates_route(event, qs, params):
    """
    GET /trade-updates?trade_id=<int>&cursor=<int>&limit=<int>
    
    List trade updates for a specific trade.
    
    Query Parameters:
        - trade_id (required): ID of the trade
        - cursor (optional): ID of the last update from the previous page
        - limit (optional): Number of updates to return (default: 20, max: 100)
    
    Response 200:
        {
            "updates": [
                {
                    "trade_update_id": 1,
                    "trade_id": 5,
                    "content": "Price approaching target",
                    "created_at": "2025-01-01T12:00:00Z"
                }
            ],
            "next_cursor": 21,
            "has_more": false
        }
    """
    return trade_updates.list_trade_updates(event, qs, params)

@route("POST", r"/trade-updates")
def create_trade_update_route(event, qs, params):
    """
    POST /trade-updates
    
    Create a trade update.
    
    Request Body:
        {
            "trade_id": 5,
            "content": "Price approaching target"
        }
    
    Response 201:
        {
            "trade_update_id": 1,
            "trade_id": 5,
            "content": "Price approaching target",
            "created_at": "2025-01-01T12:00:00Z"
        }
    """
    return trade_updates.create_trade_update(event, qs, params)

@route("GET", r"/trade-updates/(?P<id>\d+)")
def get_trade_update_route(event, qs, params):
    """
    GET /trade-updates/{id}
    
    Get a single trade update.
    
    Path Parameters:
        - id: Trade update ID
    
    Response 200:
        {
            "trade_update_id": 1,
            "trade_id": 5,
            "content": "Price approaching target",
            "created_at": "2025-01-01T12:00:00Z"
        }
    """
    return trade_updates.get_trade_update(event, qs, params)

@route("PUT", r"/trade-updates/(?P<id>\d+)")
def update_trade_update_route(event, qs, params):
    """
    PUT /trade-updates/{id}
    
    Update a trade update.
    
    Path Parameters:
        - id: Trade update ID
    
    Request Body:
        {
            "content": "Updated content"
        }
    
    Response 200:
        {
            "trade_update_id": 1,
            "trade_id": 5,
            "content": "Updated content",
            "created_at": "2025-01-01T12:00:00Z"
        }
    """
    return trade_updates.update_trade_update(event, qs, params)

@route("DELETE", r"/trade-updates/(?P<id>\d+)")
def delete_trade_update_route(event, qs, params):
    """
    DELETE /trade-updates/{id}
    
    Delete a trade update.
    
    Path Parameters:
        - id: Trade update ID
    
    Response 200:
        {"message": "Trade update deleted successfully"}
    """
    return trade_updates.delete_trade_update(event, qs, params)

# ---------- Handlers TRADE ----------
@route("GET", r"/trade")
def list_trades_route(event, qs, params):
    """
    GET /trade?channel_id=<int>&cursor=<int>&limit=<int>
    
    List trades for a specific channel.
    
    Query Parameters:
        - channel_id (required): ID of the channel
        - cursor (optional): ID of the last trade from the previous page
        - limit (optional): Number of trades to return (default: 20, max: 100)
    
    Response 200:
        {
            "trades": [
                {
                    "trade_id": 89,
                    "channel_id": 6,
                    "action": "BUY",
                    "confidence": 85,
                    "stake": 5,
                    "description": "Strong uptrend",
                    "entry_price": "45000.00",
                    "stop_loss": "43000.00",
                    "status_id": 1,
                    "status_name": "Active",
                    "asset_id": 3,
                    "asset_name": "Bitcoin",
                    "asset_type_id": 1,
                    "asset_type_name": "Cryptocurrency",
                    "trade_type_id": 2,
                    "trade_type_name": "Swing Trade",
                    "created_at": "2025-01-01T12:00:00Z",
                    "details": [
                        {
                            "trade_details_id": 1,
                            "take_profit": "50000.00",
                            "status_id": 1,
                            "status_name": "Active"
                        }
                    ]
                }
            ],
            "next_cursor": 90,
            "has_more": false
        }
    """
    return trades.list_trades(event, qs, params)

@route("POST", r"/trade")
def create_trade_route(event, qs, params):
    """
    POST /trade
    
    Create a new trade and send WebSocket notification to channel subscribers.
    
    Request Body:
        {
            "channel_id": 6,
            "trade_type_id": 2,
            "action": "BUY",
            "confidence": 85,
            "stake": 5,
            "description": "Strong uptrend",
            "entry_price": "45000.00",
            "stop_loss": "43000.00",
            "asset_id": 3,
            "take_profits": [
                {"take_profit": "50000.00"},
                {"take_profit": "55000.00"}
            ]
        }
    
    Response 201:
        {
            "trade_id": 89,
            "channel_id": 6,
            "action": "BUY",
            "confidence": 85,
            "stake": 5,
            "description": "Strong uptrend",
            "entry_price": "45000.00",
            "stop_loss": "43000.00",
            "status_id": 1,
            "status_name": "Active",
            "asset_id": 3,
            "asset_name": "Bitcoin",
            "asset_type_id": 1,
            "asset_type_name": "Cryptocurrency",
            "trade_type_id": 2,
            "trade_type_name": "Swing Trade",
            "created_at": "2025-01-01T12:00:00Z",
            "details": [
                {
                    "trade_details_id": 1,
                    "take_profit": "50000.00",
                    "status_id": 1,
                    "status_name": "Active"
                },
                {
                    "trade_details_id": 2,
                    "take_profit": "55000.00",
                    "status_id": 1,
                    "status_name": "Active"
                }
            ]
        }
    
    Note: Sends WebSocket notification of type "new_trade" to all connected clients subscribed to the channel.
    """
    return trades.create_trade(event, qs, params)

@route("PUT", r"/trade/(?P<id>\d+)")
def update_trade_route(event, qs, params):
    """
    PUT /trade/{id}
    
    Update a trade and send WebSocket notification to channel subscribers.
    
    Path Parameters:
        - id: Trade ID
    
    Request Body (all fields optional):
        {
            "action": "SELL",
            "confidence": 90,
            "stake": 7,
            "description": "Updated analysis",
            "entry_price": "46000.00",
            "stop_loss": "44000.00",
            "asset_id": 3,
            "status_id": 1
        }
    
    Response 200:
        {
            "trade_id": 89,
            "channel_id": 6,
            "action": "SELL",
            "confidence": 90,
            ... (same structure as create_trade response)
        }
    
    Note: Sends WebSocket notification of type "trade_update" to all connected clients subscribed to the channel.
    """
    return trades.update_trade(event, qs, params)

@route("DELETE", r"/trade/(?P<id>\d+)")
def delete_trade_route(event, qs, params):
    """
    DELETE /trade/{id}
    
    Delete a trade.
    
    Path Parameters:
        - id: Trade ID
    
    Response 200:
        {"message": "Trade deleted successfully"}
    """
    return trades.delete_trade(event, qs, params)

@route("PATCH", r"/trade/(?P<id>\d+)/close")
def close_trade_route(event, qs, params):
    """
    PATCH /trade/{id}/close
    
    Close a trade by setting its status to completed.
    
    Path Parameters:
        - id: Trade ID
    
    Request Body:
        {
            "exit_price": "48000.00",
            "exit_reason": "Target reached"
        }
    
    Response 200:
        {
            "trade_id": 89,
            "status_id": 4,
            "status_name": "Completed",
            "exit_price": "48000.00",
            "exit_reason": "Target reached",
            ... (full trade data)
        }
    """
    return trades.close_trade(event, qs, params)

@route("GET", r"/trade-message-channel/(?P<id>\d+)")
def get_trade_message_by_channel_route(event, qs, params):
    """
    GET /trade-message-channel/{id}?cursor=<int>&limit=<int>
    
    Get combined trades and messages for a channel, sorted by timestamp descending.
    
    Path Parameters:
        - id: Channel ID
    
    Query Parameters:
        - cursor (optional): Timestamp cursor for pagination
        - limit (optional): Number of items to return (default: 20, max: 100)
    
    Response 200:
        {
            "items": [
                {
                    "type": "trade",
                    "trade_id": 89,
                    "channel_id": 6,
                    "action": "BUY",
                    "created_at": "2025-01-01T14:00:00Z",
                    ... (full enriched trade data)
                },
                {
                    "type": "message",
                    "message_id": 45,
                    "channel_id": 6,
                    "trader_id": 2,
                    "content": "Market analysis",
                    "image_url": null,
                    "created_at": "2025-01-01T13:00:00Z"
                }
            ],
            "next_cursor": "2025-01-01T12:00:00Z",
            "has_more": true
        }
    
    Note: Each item has a 'type' field ('trade' or 'message') to differentiate.
    """
    return combined.get_trade_message_by_channel(event, qs, params)

# ---------- Read Tracking: mark items as read (delegated to routes.read_status) ----------
@route("POST", r"/read")
def mark_items_read(event, qs, params):
    """
    POST /read
    
    Mark trades or messages as read for a user.
    
    Request Body:
        {
            "user_id": 5,
            "trade_ids": [89, 90, 91],
            "message_ids": [45, 46]
        }
    
    Response 200:
        {
            "message": "Items marked as read",
            "trades_marked": 3,
            "messages_marked": 2
        }
    """
    return read_status.mark_items_read(event, qs, params)


@route("GET", r"/unread-counts/(?P<channelId>\d+)")
def get_unread_counts(event, qs, params):
    """
    GET /unread-counts/{channelId}?user_id=<int>
    
    Get unread counts and IDs for trades and messages for a user within a channel.
    
    Path Parameters:
        - channelId: Channel ID
    
    Query Parameters:
        - user_id (required): User ID
    
    Response 200:
        {
            "channel_id": 6,
            "user_id": 5,
            "unread_trades": {
                "count": 3,
                "ids": [89, 90, 91]
            },
            "unread_messages": {
                "count": 2,
                "ids": [45, 46]
            }
        }
    """
    return read_status.get_unread_counts(event, qs, params)

@route("GET", r"/assets")
def list_assets(event, qs, params):
    """
    GET /assets
    
    Retrieve all assets with asset types.
    
    Response 200:
        {
            "assets": [
                {
                    "asset_id": 3,
                    "asset_name": "Bitcoin",
                    "asset_type_id": 1,
                    "asset_type_name": "Cryptocurrency",
                    "symbol": "BTC"
                },
                {
                    "asset_id": 5,
                    "asset_name": "Apple Inc.",
                    "asset_type_id": 2,
                    "asset_type_name": "Stock",
                    "symbol": "AAPL"
                }
            ]
        }
    """
    return reference.list_assets(event, qs, params)

@route("GET", r"/countries")
def list_countries(event, qs, params):
    """
    GET /countries
    
    Retrieve all countries from the database.
    
    Response 200:
        {
            "countries": [
                {
                    "country_id": 1,
                    "country_name": "United States",
                    "country_code": "US"
                },
                {
                    "country_id": 2,
                    "country_name": "Mexico",
                    "country_code": "MX"
                }
            ]
        }
    """
    return reference.list_countries(event, qs, params)

# ---------- Handlers TRADER (delegated to routes.traders) ----------
@route("GET", r"/traders")
def list_traders_route(event, qs, params):
    """
    GET /traders?cursor=<int>&limit=<int>
    
    Retrieve a paginated list of traders.
    
    Query Parameters:
        - cursor (optional): ID of the last trader from the previous page
        - limit (optional): Number of traders to return (default: 20, max: 100)
    
    Response 200:
        {
            "traders": [
                {
                    "trader_id": 1,
                    "user_id": 5,
                    "display_name": "CryptoMaster",
                    "bio": "Expert in crypto trading",
                    "performance_score": 95.5,
                    "total_followers": 1250,
                    "created_at": "2025-01-01T12:00:00Z",
                    "updated_at": "2025-01-05T12:00:00Z"
                }
            ],
            "next_cursor": 2,
            "has_more": false
        }
    """
    return traders.list_traders(event, qs, params)

@route("PUT", r"/traders/(?P<id>\d+)")
def update_trader_route(event, qs, params):
    """
    PUT /traders/{id}
    
    Update trader information.
    
    Path Parameters:
        - id: Trader ID
    
    Request Body (all fields optional):
        {
            "display_name": "NewName",
            "bio": "Updated bio",
            "performance_score": 98.5
        }
    
    Response 200:
        {
            "trader_id": 1,
            "user_id": 5,
            "display_name": "NewName",
            "bio": "Updated bio",
            "performance_score": 98.5,
            "total_followers": 1250,
            "created_at": "2025-01-01T12:00:00Z",
            "updated_at": "2025-01-06T12:00:00Z"
        }
    """
    return traders.update_trader(event, qs, params)

@route("GET", r"/trader-statistics")
def get_trader_statistics_route(event, qs, params):
    """
    GET /trader-statistics?trader_id=<int>&period=<str>&limit=<int>&after_id=<str>
    
    Retrieve trader performance statistics with period-based filtering.
    
    Query Parameters:
        - trader_id (optional): Filter by specific trader ID
        - period (optional): Time period for statistics (WEEKLY, MONTHLY, QUARTERLY, ANNUAL; default: MONTHLY)
        - limit (optional): Number of results (1-100, default: 50)
        - after_id (optional): Cursor ID for pagination (format: trader:ID)
        - after_timestamp (optional): Cursor timestamp for pagination
    
    Response 200:
        {
            "data": [
                {
                    "trader_id": 1,
                    "username": "crypto_trader",
                    "period": "MONTHLY",
                    "total_pnl_percent": 15.5,
                    "total_portfolio_impact_percent": 9.3,
                    "winning_trades": 12,
                    "losing_trades": 3,
                    "total_trades": 15,
                    "avg_win_percent": 2.5,
                    "avg_loss_percent": -1.8,
                    "avg_portfolio_impact_percent": 0.62,
                    "max_drawdown_percent": 5.2,
                    "period_start": "2025-12-01T00:00:00",
                    "period_end": "2025-12-31T23:59:59"
                }
            ],
            "pagination": {
                "limit": 50,
                "has_more": false,
                "next_cursor": "trader:2"
            }
        }
    """
    return statistics.get_trader_statistics(event, qs, params)

# ---------- Handlers CHANNELS (delegated to routes.channels) ----------
@route("GET", r"/channels/(?P<id>\d+)")
def get_channel_route(event, qs, params):
    """
    GET /channels/{id}
    
    Retrieve channel information.
    
    Path Parameters:
        - id: Channel ID
    
    Response 200:
        {
            "channel_id": 6,
            "channel_name": "Bitcoin Signals",
            "description": "Premium crypto trading signals",
            "created_by": 1,
            "is_private": false,
            "created_at": "2025-01-01T12:00:00Z",
            "updated_at": "2025-01-01T12:00:00Z"
        }
    
    Response 404:
        {"message": "Channel not found"}
    """
    return channels.get_channel(event, qs, params)

# ---------- Handlers MESSAGES (delegated to routes.messages) ----------
@route("POST", r"/messages")
def create_channel_message_route(event, qs, params):
    """
    POST /messages
    
    Create a new message in a channel.
    
    Request Body:
        {
            "channel_id": 6,
            "trader_id": 1,
            "content": "Market update: BTC looking strong",
            "image_url": "https://s3.amazonaws.com/bucket/image.jpg"  // optional
        }
    
    Response 201:
        {
            "message_id": 45,
            "channel_id": 6,
            "trader_id": 1,
            "trade_id": null,
            "content": "Market update: BTC looking strong",
            "image_url": "https://s3.amazonaws.com/bucket/image.jpg",
            "created_at": "2025-01-01T13:00:00Z"
        }
    
    Note: Sends WebSocket notification to all connected clients subscribed to the channel.
    """
    return messages.create_channel_message(event, qs, params)


@route("GET", r"/messages/(?P<channelId>\d+)")
# -----------ESTE ENDPOINT ESTÁ EN DESUSO - usar /trade-message-channel/<id> -----------
def list_channel_messages_route(event, qs, params):
    """
    GET /messages/{channelId}?cursor=<int>&limit=<int>
    
    DEPRECATED: Use /trade-message-channel/{id} instead.
    
    Get paginated list of messages from a channel.
    
    Path Parameters:
        - channelId: Channel ID
    
    Query Parameters:
        - cursor (optional): ID of the last message from the previous page
        - limit (optional): Number of messages to return (default: 20, max: 100)
    
    Response 200:
        {
            "messages": [
                {
                    "message_id": 45,
                    "channel_id": 6,
                    "trader_id": 1,
                    "content": "Market update",
                    "image_url": null,
                    "created_at": "2025-01-01T13:00:00Z"
                }
            ],
            "next_cursor": 46,
            "has_more": false
        }
    """
    return messages.list_channel_messages(event, qs, params)

@route("POST", r"/follow")
def follow_trader(event, qs, params):
    """
    POST /follow
    
    Follow a trader.
    
    Request Body:
        {
            "user_id": 5,
            "trader_id": 1
        }
    
    Response 201:
        {
            "follower_id": 123,
            "user_id": 5,
            "trader_id": 1,
            "followed_at": "2025-01-01T12:00:00Z",
            "is_active": true
        }
    
    Response 400:
        {"message": "Already following this trader"}
    """
    return followers.follow_trader(event, qs, params)

@route("POST", r"/unfollow")
def unfollow_trader(event, qs, params):
    """
    POST /unfollow
    
    Unfollow a trader.
    
    Request Body:
        {
            "user_id": 5,
            "trader_id": 1
        }
    
    Response 200:
        {
            "message": "Successfully unfollowed trader",
            "user_id": 5,
            "trader_id": 1
        }
    
    Response 404:
        {"message": "Follow relationship not found"}
    """
    return followers.unfollow_trader(event, qs, params)

@route("GET", r"/followers/(?P<traderId>\d+)")
def get_trader_followers(event, qs, params):
    """
    GET /followers/{traderId}?cursor=<int>&limit=<int>
    
    Get list of active followers for a trader with cursor-based pagination.
    
    Path Parameters:
        - traderId: Trader ID
    
    Query Parameters:
        - cursor (optional): follower_id cursor for pagination
        - limit (optional): Number of followers to return (default: 20, max: 100)
    
    Response 200:
        {
            "trader_id": 1,
            "followers": [
                {
                    "follower_id": 123,
                    "user_id": 5,
                    "username": "john_doe",
                    "full_name": "John Doe",
                    "followed_at": "2025-01-01T12:00:00Z"
                }
            ],
            "next_cursor": 124,
            "has_more": false,
            "total_count": 1250
        }
    """
    return followers.get_trader_followers(event, qs, params)

@route("GET", r"/following/(?P<userId>\d+)")
def get_user_following(event, qs, params):
    """
    GET /following/{userId}?cursor=<int>&limit=<int>
    
    Get list of traders followed by a user with cursor-based pagination.
    
    Path Parameters:
        - userId: User ID
    
    Query Parameters:
        - cursor (optional): follower_id cursor for pagination
        - limit (optional): Number of traders to return (default: 20, max: 100)
    
    Response 200:
        {
            "user_id": 5,
            "following": [
                {
                    "follower_id": 123,
                    "trader_id": 1,
                    "trader_name": "CryptoMaster",
                    "trader_bio": "Expert in crypto",
                    "followed_at": "2025-01-01T12:00:00Z"
                }
            ],
            "next_cursor": 124,
            "has_more": false,
            "total_count": 15
        }
    """
    return followers.get_user_following(event, qs, params)

@route("GET", r"/follow/status")
def check_follow_status(event, qs, params):
    """
    GET /follow/status?user_id=<int>&trader_id=<int>
    
    Check if a user is following a trader.
    
    Query Parameters:
        - user_id (required): User ID
        - trader_id (required): Trader ID
    
    Response 200:
        {
            "user_id": 5,
            "trader_id": 1,
            "is_following": true,
            "followed_at": "2025-01-01T12:00:00Z"
        }
    
    Response 200 (not following):
        {
            "user_id": 5,
            "trader_id": 1,
            "is_following": false
        }
    """
    return followers.check_follow_status(event, qs, params)

# ---------- DEBUG: Listar tablas y estructura ----------
@route("GET", r"/debug/tables")
def debug_tables(event, qs, params):
    """Lista todas las tablas de la DB con sus columnas"""
    tables = fetch_all("""
        SELECT table_name 
        FROM information_schema.tables 
        WHERE table_schema = 'public' 
        ORDER BY table_name;
    """)
    
    result = {}
    for t in tables:
        table_name = t['table_name']
        columns = fetch_all("""
            SELECT column_name, data_type, is_nullable
            FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = %s
            ORDER BY ordinal_position;
        """, (table_name,))
        result[table_name] = columns
    
    return resp(200, result)


@route("POST", r"/apple/notifications")
def handle_apple_notification(event, qs, params):
    """
    POST /apple/notifications
    
    Handle Apple App Store Server Notifications V2.
    Called by Apple when subscription events occur (purchase, renewal, expiration, refund).
    
    Request Body:
        {
            "signedPayload": "eyJhbGciOiJFUzI1NiIsIng1YyI6W1..." // JWS token from Apple
        }
    
    Supported Events:
        - SUBSCRIBED: New subscription created
        - DID_RENEW: Subscription renewed
        - EXPIRED: Subscription expired
        - REFUND: Subscription refunded
    
    Response 200:
        {"message": "Notification processed successfully"}
    
    Response 400:
        {"message": "Invalid notification payload"}
    
    Note: Updates user_access table and creates payment_transaction records.
    """
    return apple_iap.handle_apple_notification(event, qs, params)


# ============================================
# GOOGLE PLAY BILLING NOTIFICATION HANDLERS  
# ============================================

@route("POST", r"/google/notifications")
def handle_google_notification(event, qs, params):
    """
    POST /google/notifications
    
    Handle Google Play Real-Time Developer Notifications via Cloud Pub/Sub.
    Called by Google when subscription events occur.
    
    Request Body (Pub/Sub format):
        {
            "message": {
                "data": "eyJ2ZXJzaW9uIjoi...",  // base64-encoded notification
                "messageId": "123456789",
                "publishTime": "2025-01-01T12:00:00Z"
            },
            "subscription": "projects/PROJECT/subscriptions/SUB"
        }
    
    Supported Notification Types:
        - Type 1: SUBSCRIPTION_RECOVERED
        - Type 2: SUBSCRIPTION_RENEWED
        - Type 3: SUBSCRIPTION_CANCELED
        - Type 4: SUBSCRIPTION_PURCHASED
        - Type 5: SUBSCRIPTION_ON_HOLD
        - Type 6: SUBSCRIPTION_IN_GRACE_PERIOD
        - Type 7: SUBSCRIPTION_RESTARTED
        - Type 8: SUBSCRIPTION_PRICE_CHANGE_CONFIRMED
        - Type 9: SUBSCRIPTION_DEFERRED
        - Type 10: SUBSCRIPTION_PAUSED
        - Type 11: SUBSCRIPTION_PAUSE_SCHEDULE_CHANGED
        - Type 12: SUBSCRIPTION_REVOKED (refund)
        - Type 13: SUBSCRIPTION_EXPIRED
    
    Response 200:
        {"message": "Notification processed successfully"}
    
    Response 400:
        {"message": "Invalid notification format"}
    
    Note: Requires purchase_token mapping to exist (see POST /purchase-tokens).
    """
    return google_iap.handle_google_notification(event, qs, params)


@route("POST", r"/purchase-tokens")
def register_purchase_token(event, qs, params):
    """
    POST /purchase-tokens
    
    Register a Google Play purchase_token with user_id.
    Android app must call this immediately after successful purchase.
    
    Request Body:
        {
            "user_id": 5,
            "purchase_token": "abcdefghijklmnop.AO-J1Ox...",
            "product_id_google": "trader5_monthly",
            "platform": "google_play"  // optional, defaults to "google_play"
        }
    
    Response 201:
        {
            "purchase_token": "abcdefghijklmnop.AO-J1Ox...",
            "user_id": 5,
            "product_id_google": "trader5_monthly",
            "platform": "google_play",
            "created_at": "2025-01-01T12:00:00Z"
        }
    
    Response 409:
        {"message": "Purchase token already registered"}
    
    Note: This mapping is required because Google notifications don't include user_id.
    """
    return purchase_tokens.register_purchase_token(event, qs, params)


@route("GET", r"/purchase-tokens/(?P<purchase_token>[^/]+)")
def get_purchase_token_mapping(event, qs, params):
    """
    GET /purchase-tokens/{purchase_token}
    
    Query the mapping of a specific purchase_token to find the associated user.
    
    Path Parameters:
        - purchase_token: Google Play purchase token
    
    Response 200:
        {
            "purchase_token": "abcdefghijklmnop.AO-J1Ox...",
            "user_id": 5,
            "product_id_google": "trader5_monthly",
            "platform": "google_play",
            "created_at": "2025-01-01T12:00:00Z"
        }
    
    Response 404:
        {"message": "Purchase token not found"}
    """
    return purchase_tokens.get_purchase_token_mapping(event, qs, params)


# ---------- Despachador ----------
def dispatch(method, path):
    for m, pattern, func in ROUTES:
        if m == method:
            mobj = pattern.match(path)
            if mobj:
                return func, mobj.groupdict()
    return None, {}

import logging

def handler(event, context):
    http = event.get("requestContext", {}).get("http", {})
    method = http.get("method", "GET").upper()
    path = event.get("rawPath", "") or ""
    qs = event.get("queryStringParameters") or {}
    if path.startswith("/dev"):
        path = path.replace("/dev", "", 1)

    try:
        func, params = dispatch(method, path)
        if func:
            return func(event, qs, params)
        return resp(404, {"message": "Ruta no encontrada"})
    except Exception as e:
        logging.exception("Unhandled exception in handler")
        return resp(500, {"message": "Error interno", "detail": str(e)})
