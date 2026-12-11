import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated
from fastapi import FastAPI, HTTPException, Query
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from dotenv import dotenv_values

BASE = Path(__file__).resolve().parents[2]

def runtime_engine():
    raw = os.environ.get('APP_DATABASE_URL') or dotenv_values(BASE / '.env').get('APP_DATABASE_URL')
    if not raw:
        raise RuntimeError('APP_DATABASE_URL is required')
    url = make_url(raw)
    if url.username != 'markethub_app' or url.database not in ('markethub', 'markethub_hardening', 'markethub_benchmark'):
        raise RuntimeError('Unexpected runtime role or database')
    return create_engine(url, pool_pre_ping=True, connect_args={'connect_timeout': 5}, hide_parameters=True)

def create_app(engine_factory=runtime_engine):
    @asynccontextmanager
    async def lifespan(app):
        engine = engine_factory()
        try:
            with engine.connect() as c:
                role, superuser = c.execute(text('SELECT current_user, rolsuper FROM pg_roles WHERE rolname=current_user')).one()
                if role != 'markethub_app' or superuser:
                    raise RuntimeError('Unsafe runtime identity')
            app.state.engine = engine
            yield
        finally:
            engine.dispose()

    app = FastAPI(title='MarketHub API', version='0.3.0-dev', lifespan=lifespan)

    def read(sql, params=None):
        try:
            with app.state.engine.connect() as c:
                return [dict(r) for r in c.execute(text(sql), params or {}).mappings()]
        except SQLAlchemyError:
            raise HTTPException(503, 'Database temporarily unavailable') from None

    @app.get('/health')
    def health():
        return {'status': 'ok'}

    @app.get('/health/ready')
    def ready():
        read('SELECT 1 AS ready')
        return {'status': 'ready'}

    @app.get('/api/v1/categories')
    def categories():
        return read('SELECT category_id,parent_id,name_en,name_zh_tw,slug FROM categories WHERE is_active ORDER BY category_id')

    @app.get('/api/v1/products')
    def products(q: Annotated[str | None, Query(max_length=100)] = None,
                 category_id: Annotated[int | None, Query(gt=0)] = None,
                 limit: Annotated[int, Query(ge=1, le=100)] = 20,
                 offset: Annotated[int, Query(ge=0, le=100000)] = 0):
        filters = ["p.status='active'", "s.approval_status='approved'", 'c.is_active', 'v.is_active']
        params = {'limit': limit, 'offset': offset}
        if q:
            filters.append('(strpos(lower(p.name),lower(:q)) > 0 OR strpos(lower(coalesce(p.name_zh_tw,\'\')),lower(:q)) > 0)')
            params['q'] = q
        if category_id is not None:
            filters.append('p.category_id=:category_id')
            params['category_id'] = category_id
        rows = read('''SELECT p.product_id,p.name,p.name_zh_tw,p.category_id,s.store_id,s.store_name,s.currency_code,
            v.variant_id,v.variant_name,v.attributes,CAST(v.price AS text) AS price,i.quantity AS stock
            FROM products p JOIN stores s USING(store_id) JOIN categories c USING(category_id)
            JOIN product_variants v USING(product_id) JOIN inventory i USING(variant_id) WHERE ''' + ' AND '.join(filters) + ' ORDER BY p.product_id,v.variant_id LIMIT :limit OFFSET :offset', params)
        return {'items': rows, 'limit': limit, 'offset': offset}

    return app

app = create_app()
