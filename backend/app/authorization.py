"""Authorization helpers and ownership-scoped read endpoints.

Role membership comes from the database-backed identity dependency. Resource
ownership is enforced in SQL, never by trusting a client-supplied owner ID.
"""
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from sqlalchemy import text
from app.auth import identity

router = APIRouter(prefix='/api/v1', tags=['Authorization and account resources'])
ROLES = frozenset({'customer', 'seller', 'admin', 'logistics'})


def require_roles(*allowed):
    """Require any listed role; no implicit administrator bypass."""
    required = frozenset(allowed)
    if not required or not required <= ROLES:
        raise ValueError('Unknown or empty authorization policy')

    def check(current=Depends(identity)):
        profile, _ = current
        if not required.intersection(profile['roles']):
            raise HTTPException(403, 'Insufficient permissions')
        return profile
    return check


customer = require_roles('customer')
seller = require_roles('seller')
admin = require_roles('admin')


def business_engine(request: Request):
    return request.app.state.engine


def rows(engine, sql, **params):
    with engine.connect() as c:
        return [dict(row) for row in c.execute(text(sql), params).mappings()]


def one_owned(engine, sql, **params):
    result = rows(engine, sql, **params)
    if not result:
        # Do not reveal whether an inaccessible resource exists.
        raise HTTPException(404, 'Resource not found')
    return result[0]


ORDER_FIELDS = '''order_id, order_number, currency_code,
CAST(subtotal AS text) AS subtotal, CAST(discount_amount AS text) AS discount_amount,
CAST(total_amount AS text) AS total_amount, created_at'''
STORE_FIELDS = 'store_id, store_name, slug, currency_code, approval_status'


@router.get('/customer/orders')
def customer_orders(limit: int = Query(20, ge=1, le=100),
                    offset: int = Query(0, ge=0, le=100000),
                    user=Depends(customer), engine=Depends(business_engine)):
    items = rows(engine, 'SELECT '+ORDER_FIELDS+' FROM public.orders WHERE customer_id=:uid ORDER BY order_id DESC LIMIT :limit OFFSET :offset', uid=user['user_id'], limit=limit, offset=offset)
    return {'items': items, 'limit': limit, 'offset': offset}


@router.get('/customer/orders/{order_id}')
def customer_order(order_id: int = Path(gt=0, le=9223372036854775807),
                   user=Depends(customer), engine=Depends(business_engine)):
    return one_owned(engine, 'SELECT '+ORDER_FIELDS+' FROM public.orders WHERE order_id=:rid AND customer_id=:uid', rid=order_id, uid=user['user_id'])


@router.get('/seller/stores')
def seller_stores(limit: int = Query(20, ge=1, le=100),
                  offset: int = Query(0, ge=0, le=100000),
                  user=Depends(seller), engine=Depends(business_engine)):
    items = rows(engine, 'SELECT '+STORE_FIELDS+' FROM public.stores WHERE owner_id=:uid ORDER BY store_id LIMIT :limit OFFSET :offset', uid=user['user_id'], limit=limit, offset=offset)
    return {'items': items, 'limit': limit, 'offset': offset}


@router.get('/seller/stores/{store_id}')
def seller_store(store_id: int = Path(gt=0, le=9223372036854775807),
                 user=Depends(seller), engine=Depends(business_engine)):
    return one_owned(engine, 'SELECT '+STORE_FIELDS+' FROM public.stores WHERE store_id=:rid AND owner_id=:uid', rid=store_id, uid=user['user_id'])


@router.get('/admin/roles')
def list_roles(user=Depends(admin), engine=Depends(business_engine)):
    return rows(engine, 'SELECT role_id, role_name FROM public.roles ORDER BY role_id')
