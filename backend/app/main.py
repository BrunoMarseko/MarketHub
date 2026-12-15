import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from app.auth import router as auth_router, auth_config
from app.authorization import router as authorization_router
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

def create_app(engine_factory=runtime_engine, auth_factory=None):
    if auth_factory is None and engine_factory is runtime_engine:
        auth_factory = auth_config
    @asynccontextmanager
    async def lifespan(app):
        engine = engine_factory()
        auth_engine = None
        try:
            with engine.connect() as c:
                role, superuser = c.execute(text('SELECT current_user, rolsuper FROM pg_roles WHERE rolname=current_user')).one()
                if role != 'markethub_app' or superuser:
                    raise RuntimeError('Unsafe runtime identity')
            app.state.engine = engine
            app.state.auth_engine = None
            if auth_factory is not None:
                auth_engine, key = auth_factory()
                with auth_engine.connect() as c:
                    role, unsafe, db = c.execute(text('SELECT current_user, (rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls), current_database() FROM pg_roles WHERE rolname=current_user')).one()
                    if role != 'markethub_auth' or unsafe or db != engine.url.database:
                        raise RuntimeError('Unsafe authentication identity or database mismatch')
                app.state.auth_engine = auth_engine
                app.state.auth_key = key
            yield
        finally:
            if auth_engine is not None:
                auth_engine.dispose()
            engine.dispose()

    app = FastAPI(title='MarketHub API', version='0.3.0-dev', lifespan=lifespan)

    app.include_router(auth_router)
    app.include_router(authorization_router)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        # Never echo password/token input or exception context in validation responses.
        return JSONResponse(status_code=422, content={'detail':[{'loc':list(e['loc']),'type':e['type'],'msg':e['msg']} for e in exc.errors()]})

    @app.exception_handler(SQLAlchemyError)
    async def database_error(request: Request, exc: SQLAlchemyError):
        return JSONResponse(status_code=503,content={'detail':'Database temporarily unavailable'})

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
