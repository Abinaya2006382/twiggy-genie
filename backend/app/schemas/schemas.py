from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field

DietType = Literal["veg", "nonveg", "jain", "eggetarian"]


class UserRegisterRequest(BaseModel):
    email: str
    password: str = Field(min_length=6)
    full_name: str = "Twiggy User"
    diet: DietType = "veg"
    allergens: List[str] = Field(default_factory=list)
    default_budget: int = Field(default=500, ge=50)
    city: str = "Bengaluru"


class UserLoginRequest(BaseModel):
    email: str
    password: str


class EvalTokenRequest(BaseModel):
    diet: DietType = "veg"
    allergens: List[str] = Field(default_factory=list)
    city: str = "Bengaluru"
    budget: int = Field(default=500, ge=1)


class TokenResponse(BaseModel):
    token: str
    token_type: str = "bearer"


class ProfileUpdateRequest(BaseModel):
    diet: Optional[DietType] = None
    allergens: Optional[List[str]] = None
    default_budget: Optional[int] = Field(default=None, ge=50)
    city: Optional[str] = None


class ProfileResponse(BaseModel):
    user_id: int
    email: str
    full_name: str
    diet: str
    allergens: List[str]
    default_budget: int
    city: str


class AddressCreateRequest(BaseModel):
    label: str = "Home"
    address_line: str
    city: str
    lat: Optional[float] = None
    lng: Optional[float] = None
    is_default: bool = True


class AddressResponse(BaseModel):
    id: int
    label: str
    address_line: str
    city: str
    lat: float
    lng: float
    is_default: bool


class DishResponse(BaseModel):
    id: str
    restaurant_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: List[str]
    price: int
    prep_minutes: int
    rating: float


class RestaurantResponse(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    description: str
    lat: float
    lng: float
    rating: float
    open_hours: str
    is_open: bool
    price_band: int
    estimated_eta_minutes: Optional[int] = None


class CartItemAddRequest(BaseModel):
    dish_id: str
    quantity: int = Field(default=1, ge=1, le=20)


class CartItemUpdateRequest(BaseModel):
    quantity: int = Field(ge=0, le=20)


class CartItemResponse(BaseModel):
    dish_id: str
    dish_name: str
    restaurant_id: str
    quantity: int
    unit_price: int
    line_total: int
    veg_type: str
    jain_friendly: bool
    allergens: List[str]


class CartResponse(BaseModel):
    restaurant_id: Optional[str] = None
    restaurant_name: Optional[str] = None
    items: List[CartItemResponse]
    subtotal: int
    delivery_fee: int
    total: int
    estimated_eta_minutes: int


class OrderPreviewResponse(BaseModel):
    confirmation_id: str
    expires_at: datetime
    restaurant_id: str
    restaurant_name: str
    items: List[CartItemResponse]
    subtotal: int
    delivery_fee: int
    total: int
    estimated_eta_minutes: int
    requires_high_value_confirmation: bool = False
    delivery_address: str


class PlaceOrderRequest(BaseModel):
    confirmation_id: str
    high_value_confirmed: bool = False


class OrderStatusHistoryResponse(BaseModel):
    status: str
    note: str
    changed_at: datetime


class OrderItemResponse(BaseModel):
    dish_id: Optional[str]
    dish_name: str
    quantity: int
    unit_price: int


class OrderResponse(BaseModel):
    id: int
    restaurant_id: Optional[str]
    status: str
    subtotal: int
    delivery_fee: int
    total: int
    eta_minutes: int
    delivery_address: str
    created_at: datetime
    updated_at: datetime
    items: List[OrderItemResponse]
    history: List[OrderStatusHistoryResponse]


class ChatRequest(BaseModel):
    message: str
    session_id: Optional[str] = None


class ChatResponse(BaseModel):
    session_id: str
    reply: str
    tool_calls: List[Dict[str, Any]] = Field(default_factory=list)
