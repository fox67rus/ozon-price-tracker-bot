from dataclasses import dataclass
from datetime import datetime
from typing import Optional


@dataclass
class User:
    telegram_id: int
    username: Optional[str] = None


@dataclass
class TrackedProduct:
    id: Optional[int]
    user_id: int
    product_name: str
    product_url: str
    current_price: float
    target_price: float
    check_interval_hours: int
    last_checked: Optional[datetime] = None
    product_image_url: Optional[str] = None


@dataclass
class PriceHistory:
    id: Optional[int]
    product_id: int
    price: float
    checked_at: datetime
