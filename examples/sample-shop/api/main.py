import json
import os

import redis
from fastapi import FastAPI
from sqlalchemy import create_engine, text

DB_URL = os.getenv("DATABASE_URL", "postgresql+psycopg2://orbit:orbit@toxiproxy:5433/shop")
REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")

# AUTOCOMMIT: one network round trip per query, so a latency toxic of L ms adds about L ms.
# pool_size is fixed and max_overflow=0, so the pool blocks when exhausted (needed for FR-4 later).
engine = create_engine(
    DB_URL, isolation_level="AUTOCOMMIT", pool_size=5, max_overflow=0, pool_timeout=30
)
cache = redis.Redis.from_url(REDIS_URL, socket_timeout=1)
app = FastAPI()


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/orders")
def list_orders():
    with engine.connect() as conn:
        rows = (
            conn.execute(text("SELECT id, item, qty FROM orders ORDER BY id DESC LIMIT 20"))
            .mappings()
            .all()
        )
    return {"orders": [dict(r) for r in rows]}


@app.post("/orders")
def create_order():
    with engine.connect() as conn:
        row = conn.execute(
            text("INSERT INTO orders (item, qty) VALUES ('widget', 1) RETURNING id")
        ).first()
    return {"id": row[0]}


@app.get("/products")
def products():
    cached = cache.get("products")
    if cached:
        return {"source": "cache", "items": json.loads(cached)}
    with engine.connect() as conn:
        rows = conn.execute(text("SELECT id, name, price_cents FROM products")).mappings().all()
    items = [dict(r) for r in rows]
    cache.setex("products", 30, json.dumps(items))
    return {"source": "db", "items": items}
