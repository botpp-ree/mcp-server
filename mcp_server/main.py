# mcp_server/main.py
from fastapi import FastAPI, Depends, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from typing import List, Optional
from datetime import datetime, timezone
import logging

from mcp_server.db import SessionLocal, init_db, StockPrice
from mcp_server.schemas import PricePoint, TickerListRequest
from mcp_server.seed_prices import fetch_latest_close_for_tickers, store_prices

# ensure tables exist
init_db()

app = FastAPI(title="Stocks MCP - API", version="0.2")
logger = logging.getLogger("mcp_server")

# CORS for dev
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# DB dependency
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@app.get("/", tags=["health"])
def root():
    """
    Health Check Endpoint
    """
    return {"status": "ok", "msg": "Stocks API is running"}


@app.get("/api/tickers", 
         response_model=List[str], 
        tags=["tickers"], 
        operation_id="list_tickers",
        summary="list out the all tickers available")
def list_tickers(db=Depends(get_db)):
    """
    List Available Tickers
    """
    rows = db.query(StockPrice.ticker).distinct().all()
    return sorted(r[0] for r in rows)


@app.get("/api/tickers/{ticker}/latest", response_model=PricePoint, tags=["tickers"])
def ticker_latest(ticker: str, db=Depends(get_db)):
    """
    Get Latest Price for Single Ticker
    """
    t = ticker.upper()
    row = (
        db.query(StockPrice)
        .filter(StockPrice.ticker == t)
        .order_by(StockPrice.timestamp.desc())
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail=f"Ticker {t} not found")
    return PricePoint(ticker=row.ticker, price=row.price, timestamp=row.timestamp)


@app.get(
    "/api/tickers/latest",
    response_model=List[PricePoint],
    tags=["tickers"],
    operation_id="get_multiple_latest", 
    summary="Get the latest price of tickers"
)
def multiple_latest(
    tickers: List[str] = Query(..., description="List of tickers to fetch"),
    db=Depends(get_db),
):
    """
    Batch Fetch Latest Prices for Multiple Tickers
    Example: /api/tickers/latest?tickers=AAPL&tickers=MSFT
    """
    normalized = []
    for t in [x.upper() for x in tickers]:
        row = (
            db.query(StockPrice)
            .filter(StockPrice.ticker == t)
            .order_by(StockPrice.timestamp.desc())
            .first()
        )
        if row:
            normalized.append(
                PricePoint(ticker=row.ticker, price=row.price, timestamp=row.timestamp)
            )
    if not normalized:
        raise HTTPException(status_code=404, detail="No valid tickers found")
    return normalized


@app.post("/api/tickers/refresh", tags=["tickers"])
def refresh_tickers(payload: TickerListRequest):
    """
    Refresh Market Data from External Source
    """
    tickers = [t.upper() for t in payload.tickers]
    if not tickers:
        raise HTTPException(status_code=400, detail="No tickers provided")

    fetched = fetch_latest_close_for_tickers(tickers)
    if not fetched:
        raise HTTPException(status_code=502, detail="No prices fetched from upstream")

    # normalize to {ticker: (price, ts)}
    normalized = {}
    for k, v in fetched.items():
        if isinstance(v, tuple) and len(v) >= 1:
            price = float(v[0])
            ts = v[1] if len(v) > 1 else datetime.now(timezone.utc)
        else:
            price = float(v)
            ts = datetime.now(timezone.utc)
        normalized[k] = (price, ts)

    inserted = store_prices(normalized)
    return {"status": "ok", "fetched": list(normalized.keys()), "inserted": inserted}


server = None  

try:
    from fastapi_mcp import FastApiMCP

    mcp = FastApiMCP(
        app,
        name="Stock MCP",
        description="Expose only the multi-ticker latest-prices endpoint as an MCP tool",
        include_operations=["get_multiple_latest", "list_tickers"],  # only expose this operation
    )

    # For HTTP transport (mounts SSE/HTTP endpoints under /mcp)
    mcp.mount_http()
    logger.info("fastapi-mcp mounted at /mcp (HTTP/SSE) and exposing get_multiple_latest")

    # Export server object so fastmcp CLI can run stdio MCP when requested
    server = mcp

except Exception as e:
    logger.warning(
        "fastapi_mcp not installed or failed to import; MCP not mounted. "
        "Install with: `uv add fastapi-mcp` or `pip install fastapi-mcp`. Error: %s",
        e,
    )


# run with `uv run -m mcp_server.main`
if __name__ == "__main__":
    import uvicorn

    uvicorn.run("mcp_server.main:app", host="0.0.0.0", port=8000, reload=True)
