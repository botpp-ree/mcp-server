# mcp_server/schemas.py
from pydantic import BaseModel
from datetime import datetime
from typing import List

class PricePoint(BaseModel):
    ticker: str
    price: float
    timestamp: datetime

    class Config:
        from_attributes = True

class TickerListRequest(BaseModel):
    tickers: List[str]
