from typing import Literal
from datetime import datetime
from decimal import Decimal
import json
from fastapi import APIRouter, Depends, HTTPException, Query, Path
from pydantic import BaseModel, Field, ConfigDict
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from app.authorization import admin, business_engine
from app.administration import Reason

router=APIRouter(prefix='/api/v1/admin',tags=['Administration'])

def call(engine, actor, operation, target=None, data=None, limit=20, offset=0):
    try:
        with engine.begin() as c:
            return c.execute(text('SELECT public.mh_admin_market(:a,:o,:t,CAST(:d AS jsonb),:l,:f)'),dict(a=actor,o=operation,t=target,d=json.dumps(data or {}),l=limit,f=offset)).scalar_one()
    except DBAPIError as exc:
        code=getattr(exc.orig,'sqlstate',None)
        if code in ('42501','P0002','23514','23505','23503','23502','22001','22003','22P02','22007'):
            raise HTTPException(403 if code=='42501' else 404 if code=='P0002' else 409,'Administrative operation rejected') from None
        raise

class Store(Reason):
    approval_status: Literal['approved','rejected','suspended']
class Product(Reason):
    status: Literal['draft','suspended']
class Category(Reason):
    parent_id: int|None=Field(None,gt=0)
    name_en: str=Field(min_length=1,max_length=100)
    name_zh_tw: str=Field(min_length=1,max_length=100)
    slug: str=Field(min_length=1,max_length=150)
    is_active: bool=True
class CategoryPatch(Reason):
    parent_id: int|None=Field(None,gt=0)
    name_en: str|None=Field(None,min_length=1,max_length=100)
    name_zh_tw: str|None=Field(None,min_length=1,max_length=100)
    slug: str|None=Field(None,min_length=1,max_length=150)
    is_active: bool|None=None
class Coupon(Reason):
    store_id: int=Field(gt=0)
    code: str=Field(pattern=r'^[A-Z0-9_-]+$',max_length=50)
    discount_type: Literal['fixed','percentage']
    discount_value: Decimal=Field(gt=0,max_digits=20,decimal_places=4)
    minimum_amount: Decimal=Field(Decimal(0),ge=0,max_digits=20,decimal_places=4)
    maximum_discount: Decimal|None=Field(None,gt=0,max_digits=20,decimal_places=4)
    usage_limit: int|None=Field(None,gt=0)
    per_user_limit: int=Field(1,gt=0)
    starts_at: datetime
    ends_at: datetime
    is_active: bool=True
class CouponPatch(Reason):
    is_active: bool
class Rate(Reason):
    source_currency: str=Field(pattern=r'^[A-Z]{3}$')
    target_currency: str=Field(pattern=r'^[A-Z]{3}$')
    rate: Decimal=Field(gt=0,max_digits=24,decimal_places=12)
    effective_at: datetime
    rate_source: str=Field(min_length=1,max_length=100)

@router.get('/dashboard')
def dashboard(user=Depends(admin),engine=Depends(business_engine)):
    return call(engine,user['user_id'],'dashboard')

def list_endpoint(entity):
    def endpoint(limit:int=Query(20,ge=1,le=100),offset:int=Query(0,ge=0,le=100000),user=Depends(admin),engine=Depends(business_engine)):
        return dict(items=call(engine,user['user_id'],'list_'+entity,limit=limit,offset=offset),limit=limit,offset=offset)
    endpoint.__name__='list_'+entity
    return endpoint

def mutation_endpoint(entity, model, create=False):
    if create:
        def endpoint(body:model,user=Depends(admin),engine=Depends(business_engine)):
            return call(engine,user['user_id'],'create_'+entity,data=body.model_dump(mode='json'))
    else:
        def endpoint(body:model,entity_id:int=Path(gt=0,le=9223372036854775807),user=Depends(admin),engine=Depends(business_engine)):
            return call(engine,user['user_id'],'patch_'+entity,entity_id,body.model_dump(mode='json',exclude_unset=True))
    endpoint.__name__=('create_' if create else 'patch_')+entity
    return endpoint

for entity in ('stores','products','categories','coupons','exchange_rates','audit_logs'):
    router.add_api_route('/'+entity.replace('_','-'),list_endpoint(entity),methods=['GET'])
for entity,model in [('stores',Store),('products',Product),('categories',CategoryPatch),('coupons',CouponPatch)]:
    router.add_api_route('/'+entity+'/{entity_id}'+('/status' if entity in ('stores','products') else ''),mutation_endpoint(entity,model),methods=['PATCH'])
for entity,model in [('categories',Category),('coupons',Coupon),('exchange_rates',Rate)]:
    router.add_api_route('/'+entity.replace('_','-'),mutation_endpoint(entity,model,True),methods=['POST'],status_code=201)
@router.get('/audit-logs/{entity_id}')
def audit_detail(entity_id:int=Path(gt=0,le=9223372036854775807),user=Depends(admin),engine=Depends(business_engine)):
    items=call(engine,user['user_id'],'list_audit_logs',entity_id)
    if not items: raise HTTPException(404,'Audit record missing')
    return items[0]
