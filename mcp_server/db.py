# mcp_server/db.py
import os
from sqlalchemy import create_engine, Column, Integer, String, Float, DateTime, Index
from sqlalchemy.orm import declarative_base, sessionmaker
from datetime import datetime, timezone

HERE = os.path.dirname(__file__)
DB_FILE = os.getenv("STOCKS_DB", os.path.join(HERE, "stocks.db"))
DATABASE_URL = f"sqlite:///{DB_FILE}"

# Engine + session
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False}, future=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)

Base = declarative_base()

class StockPrice(Base):
    __tablename__ = "stock_prices"

    id = Column(Integer, primary_key=True, index=True)
    # matches your schema: VARCHAR
    ticker = Column(String, index=True, nullable=False)
    price = Column(Float, nullable=False)
    timestamp = Column(DateTime, nullable=False)

    __table_args__ = (
        Index("ix_ticker_timestamp", "ticker", "timestamp"),
    )

def init_db():
    """Create tables if they don't exist."""
    Base.metadata.create_all(bind=engine)
