"""Public catalogue and seller-owned catalogue mutations."""
import json
from decimal import Decimal
from typing import Annotated, Literal, Any
from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator, StringConstraints
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from app.authorization import seller, business_engine

router = APIRouter(prefix='/api/v1', tags=['Catalogue and seller management'])
ID = Annotated[int, Path(gt=0, le=9223372036854775807)]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=100000)]
Name150 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]
Name200 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Slug = Annotated[str, StringConstraints(min_length=1, max_length=180, pattern=r'^[a-z0-9]+(?:-[a-z0-9]+)*$')]
Price = Annotated[Decimal, Field(gt=0, max_digits=20, decimal_places=4, allow_inf_nan=False)]
Currency = Literal['TWD','USD','ZAR']
CategoryID = Annotated[int, Field(gt=0, le=9223372036854775807)]

class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid')

class Patch(Strict):
    @model_validator(mode='after')
    def nonempty(self):
        if not self.model_fields_set:
            raise ValueError('At least one field is required')
        return self

class StoreCreate(Strict):
    store_name: Name150
    slug: Slug
    description: str | None = Field(None, max_length=10000)
    logo_url: str | None = Field(None, max_length=2048, pattern=r'^https?://')
    currency_code: Currency = 'TWD'

class StorePatch(Patch):
    store_name: Name150 | None = None
    slug: Slug | None = None
    description: str | None = Field(None, max_length=10000)
    logo_url: str | None = Field(None, max_length=2048, pattern=r'^https?://')

class ProductCreate(Strict):
    category_id: CategoryID
    name: Name200
    description: str = Field(min_length=1, max_length=20000)
    name_zh_tw: Name200 | None = None
    description_zh_tw: str | None = Field(None, max_length=20000)
    brand: str | None = Field(None, max_length=100)

class ProductPatch(Patch):
    category_id: CategoryID | None = None
    name: Name200 | None = None
    description: str | None = Field(None, min_length=1, max_length=20000)
    name_zh_tw: Name200 | None = None
    description_zh_tw: str | None = Field(None, max_length=20000)
    brand: str | None = Field(None, max_length=100)
    status: Literal['draft','active','archived'] | None = None

class VariantCreate(Strict):
    sku: str = Field(min_length=1, max_length=100)
    variant_name: Name150
    attributes: dict[str, Any] = Field(default_factory=dict)
    price: Price
    is_active: bool = True

class VariantPatch(Patch):
    sku: str | None = Field(None, min_length=1, max_length=100)
    variant_name: Name150 | None = None
    attributes: dict[str, Any] | None = None
    price: Price | None = None
    is_active: bool | None = None

class StockChange(Strict):
    delta: int = Field(ge=-2147483647, le=2147483647, strict=True)
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
    @model_validator(mode='after')
    def nonzero(self):
        if not self.delta: raise ValueError('Stock delta cannot be zero')
        return self

STORE = 'store_id,store_name,slug,description,logo_url,currency_code,approval_status'
PRODUCT = 'product_id,store_id,category_id,name,description,name_zh_tw,description_zh_tw,brand,status'
VARIANT = 'variant_id,product_id,sku,variant_name,attributes,CAST(price AS text) AS price,is_active'
PUBLIC_JOIN = ''' FROM public.products p JOIN public.stores s USING(store_id)
JOIN public.categories c USING(category_id) JOIN public.product_variants v USING(product_id)
JOIN public.inventory i USING(variant_id) '''
VISIBLE = "p.status='active' AND s.approval_status='approved' AND c.is_active AND v.is_active"

def query(c, sql, **params):
    return c.execute(text(sql), params)

def allrows(c, sql, **params):
    return [dict(r) for r in query(c,sql,**params).mappings()]

def one(c, sql, **params):
    r = query(c,sql,**params).mappings().one_or_none()
    if r is None: raise HTTPException(404,'Resource not found')
    return dict(r)

def page(items, limit, offset): return {'items':items,'limit':limit,'offset':offset}

def values(body, nonnull=()):
    data = body.model_dump(exclude_unset=isinstance(body,Patch))
    if any(k in data and data[k] is None for k in nonnull):
        raise HTTPException(422,'Required field cannot be null')
    if 'attributes' in data:
        try: data['attributes'] = json.dumps(data['attributes'],allow_nan=False)
        except (ValueError,TypeError): raise HTTPException(422,'Invalid attributes') from None
    return data

def expr(k): return 'CAST(:attributes AS jsonb)' if k=='attributes' else ':'+k

def insert(c, table, data, fields):
    return one(c, f"INSERT INTO public.{table} ({','.join(data)}) VALUES ({','.join(map(expr,data))}) RETURNING {fields}", **data)

def update(c, table, idcol, rid, data, fields):
    return one(c, f"UPDATE public.{table} SET "+','.join(k+'='+expr(k) for k in data)+f' WHERE {idcol}=:rid RETURNING {fields}',rid=rid,**data)

def mutate(engine, operation):
    try:
        with engine.begin() as c: return operation(c)
    except IntegrityError as e:
        code = getattr(e.orig,'sqlstate',None) or getattr(e.orig,'pgcode',None)
        if code=='23505': raise HTTPException(409,'Duplicate resource') from None
        if code in ('23503','23514','23502'): raise HTTPException(422,'Resource violates database constraints') from None
        raise

def lock_store(c, uid, rid):
    return one(c,'SELECT '+STORE+' FROM public.stores WHERE store_id=:rid AND owner_id=:uid FOR UPDATE',rid=rid,uid=uid)

def lock_product(c, uid, rid):
    return one(c,'''SELECT p.product_id,p.status,p.store_id,p.category_id,s.approval_status
        FROM public.products p JOIN public.stores s USING(store_id)
        WHERE p.product_id=:rid AND s.owner_id=:uid FOR UPDATE OF p,s''',rid=rid,uid=uid)

def lock_variant(c, uid, rid):
    return one(c,'''SELECT v.variant_id,p.status,s.approval_status FROM public.product_variants v
        JOIN public.products p USING(product_id) JOIN public.stores s USING(store_id)
        WHERE v.variant_id=:rid AND s.owner_id=:uid FOR UPDATE OF v,p,s''',rid=rid,uid=uid)

def editable(row):
    if row.get('status') in ('suspended','archived') or row.get('approval_status') in ('suspended','rejected'):
        raise HTTPException(409,'Resource is not editable')

def active_category(c, cid):
    if not query(c,'SELECT 1 FROM public.categories WHERE category_id=:cid AND is_active FOR SHARE',cid=cid).first():
        raise HTTPException(422,'Category unavailable')

@router.get('/products')
def products(q: Annotated[str | None, Query(max_length=100)]=None,
             category_id: Annotated[int | None, Query(gt=0,le=9223372036854775807)]=None,
             store_id: Annotated[int | None, Query(gt=0,le=9223372036854775807)]=None,
             currency: Currency | None=None, min_price: Price | None=None, max_price: Price | None=None,
             in_stock: bool=False, sort: Literal['default','price_asc','price_desc','newest']='default',
             limit: Limit=20, offset: Offset=0, engine=Depends(business_engine)):
    if min_price is not None and max_price is not None and min_price>max_price: raise HTTPException(422,'Invalid price range')
    if (min_price is not None or max_price is not None or sort.startswith('price_')) and currency is None:
        raise HTTPException(422,'Currency required for price filtering or sorting')
    filters=[VISIBLE]; params={'limit':limit,'offset':offset}
    for k,v,col,op in [('category_id',category_id,'p.category_id','='),('store_id',store_id,'p.store_id','='),('currency',currency,'s.currency_code','='),('min_price',min_price,'v.price','>='),('max_price',max_price,'v.price','<=')]:
        if v is not None: filters.append(f'{col}{op}:{k}'); params[k]=v
    if q:
        filters.append("(strpos(lower(p.name),lower(:q))>0 OR strpos(lower(coalesce(p.name_zh_tw,'')),lower(:q))>0 OR strpos(lower(coalesce(p.brand,'')),lower(:q))>0)"); params['q']=q
    if in_stock: filters.append('i.quantity>0')
    order={'default':'p.product_id,v.variant_id','price_asc':'v.price,p.product_id,v.variant_id','price_desc':'v.price DESC,p.product_id,v.variant_id','newest':'p.created_at DESC,p.product_id,v.variant_id'}[sort]
    with engine.connect() as c:
        items=allrows(c,'''SELECT p.product_id,p.name,p.name_zh_tw,p.category_id,s.store_id,s.store_name,s.currency_code,
        v.variant_id,v.variant_name,v.attributes,CAST(v.price AS text) AS price,i.quantity AS stock'''+PUBLIC_JOIN+' WHERE '+' AND '.join(filters)+' ORDER BY '+order+' LIMIT :limit OFFSET :offset',**params)
    return page(items,limit,offset)

@router.get('/products/{product_id}')
def product_detail(product_id:ID,engine=Depends(business_engine)):
    with engine.connect() as c:
        result=one(c,'''SELECT DISTINCT p.product_id,p.name,p.description,p.name_zh_tw,p.description_zh_tw,p.brand,p.category_id,s.store_id,s.store_name,s.currency_code'''+PUBLIC_JOIN+' WHERE '+VISIBLE+' AND p.product_id=:rid',rid=product_id)
        result['variants']=allrows(c,'SELECT v.variant_id,v.variant_name,v.attributes,CAST(v.price AS text) AS price,i.quantity AS stock'+PUBLIC_JOIN+' WHERE '+VISIBLE+' AND p.product_id=:rid ORDER BY v.variant_id',rid=product_id)
        result['images']=allrows(c,'SELECT image_url,alt_text,display_order FROM public.product_images WHERE product_id=:rid ORDER BY display_order',rid=product_id)
        return result

@router.get('/stores/{store_id}')
def public_store(store_id:ID,engine=Depends(business_engine)):
    with engine.connect() as c: return one(c,"SELECT "+STORE+" FROM public.stores WHERE store_id=:rid AND approval_status='approved'",rid=store_id)

@router.post('/seller/stores',status_code=201)
def create_store(body:StoreCreate,user=Depends(seller),engine=Depends(business_engine)):
    return mutate(engine,lambda c:insert(c,'stores',dict(values(body),owner_id=user['user_id']),STORE))

@router.patch('/seller/stores/{store_id}')
def patch_store(store_id:ID,body:StorePatch,user=Depends(seller),engine=Depends(business_engine)):
    def op(c):
        editable(lock_store(c,user['user_id'],store_id))
        return update(c,'stores','store_id',store_id,values(body,('store_name','slug')),STORE)
    return mutate(engine,op)

@router.get('/seller/stores/{store_id}/products')
def seller_products(store_id:ID,limit:Limit=20,offset:Offset=0,user=Depends(seller),engine=Depends(business_engine)):
    with engine.connect() as c:
        one(c,'SELECT store_id FROM public.stores WHERE store_id=:rid AND owner_id=:uid',rid=store_id,uid=user['user_id'])
        return page(allrows(c,'SELECT '+','.join('p.'+k for k in PRODUCT.split(','))+' FROM public.products p JOIN public.stores s USING(store_id) WHERE p.store_id=:rid AND s.owner_id=:uid ORDER BY p.product_id LIMIT :limit OFFSET :offset',rid=store_id,uid=user['user_id'],limit=limit,offset=offset),limit,offset)

@router.post('/seller/stores/{store_id}/products',status_code=201)
def create_product(store_id:ID,body:ProductCreate,user=Depends(seller),engine=Depends(business_engine)):
    def op(c):
        editable(lock_store(c,user['user_id'],store_id)); active_category(c,body.category_id)
        return insert(c,'products',dict(values(body),store_id=store_id),PRODUCT)
    return mutate(engine,op)

@router.patch('/seller/products/{product_id}')
def patch_product(product_id:ID,body:ProductPatch,user=Depends(seller),engine=Depends(business_engine)):
    def op(c):
        row=lock_product(c,user['user_id'],product_id); editable(row)
        data=values(body,('category_id','name','description','status'))
        if 'category_id' in data or data.get('status')=='active': active_category(c,data.get('category_id',row['category_id']))
        if data.get('status')=='active':
            if row['approval_status']!='approved': raise HTTPException(409,'Store not approved')
            if not query(c,'SELECT 1 FROM public.product_variants WHERE product_id=:rid AND is_active',rid=product_id).first(): raise HTTPException(409,'Active variant required')
        return update(c,'products','product_id',product_id,data,PRODUCT)
    return mutate(engine,op)

@router.post('/seller/products/{product_id}/variants',status_code=201)
def create_variant(product_id:ID,body:VariantCreate,user=Depends(seller),engine=Depends(business_engine)):
    def op(c):
        editable(lock_product(c,user['user_id'],product_id))
        return insert(c,'product_variants',dict(values(body),product_id=product_id),VARIANT)
    return mutate(engine,op)

@router.patch('/seller/variants/{variant_id}')
def patch_variant(variant_id:ID,body:VariantPatch,user=Depends(seller),engine=Depends(business_engine)):
    def op(c):
        editable(lock_variant(c,user['user_id'],variant_id))
        return update(c,'product_variants','variant_id',variant_id,values(body,('sku','variant_name','attributes','price','is_active')),VARIANT)
    return mutate(engine,op)

@router.post('/seller/variants/{variant_id}/stock')
def change_stock(variant_id:ID,body:StockChange,user=Depends(seller),engine=Depends(business_engine)):
    def op(c):
        editable(lock_variant(c,user['user_id'],variant_id))
        quantity=query(c,"SELECT public.adjust_inventory(:rid,:delta,:kind,:uid,:reason)",rid=variant_id,delta=body.delta,kind='restock' if body.delta>0 else 'adjustment',uid=user['user_id'],reason=body.reason).scalar_one()
        return {'variant_id':variant_id,'quantity':quantity}
    return mutate(engine,op)

@router.get('/seller/variants/{variant_id}/movements')
def movements(variant_id:ID,limit:Limit=20,offset:Offset=0,user=Depends(seller),engine=Depends(business_engine)):
    with engine.connect() as c:
        one(c,'SELECT v.variant_id FROM public.product_variants v JOIN public.products p USING(product_id) JOIN public.stores s USING(store_id) WHERE v.variant_id=:rid AND s.owner_id=:uid',rid=variant_id,uid=user['user_id'])
        items=allrows(c,'''SELECT m.movement_id,m.variant_id,m.movement_type,m.quantity_change,m.quantity_before,m.quantity_after,m.reason,m.created_at
        FROM public.inventory_movements m JOIN public.product_variants v USING(variant_id) JOIN public.products p USING(product_id) JOIN public.stores s USING(store_id)
        WHERE m.variant_id=:rid AND s.owner_id=:uid ORDER BY m.movement_id DESC LIMIT :limit OFFSET :offset''',rid=variant_id,uid=user['user_id'],limit=limit,offset=offset)
        return page(items,limit,offset)

@router.get('/seller/products/{product_id}/variants')
def seller_variants(product_id:ID,limit:Limit=20,offset:Offset=0,user=Depends(seller),engine=Depends(business_engine)):
    with engine.connect() as c:
        one(c,'SELECT p.product_id FROM public.products p JOIN public.stores s USING(store_id) WHERE p.product_id=:rid AND s.owner_id=:uid',rid=product_id,uid=user['user_id'])
        items=allrows(c,'''SELECT v.variant_id,v.product_id,v.sku,v.variant_name,v.attributes,CAST(v.price AS text) AS price,v.is_active,i.quantity AS stock
        FROM public.product_variants v JOIN public.products p USING(product_id) JOIN public.stores s USING(store_id) JOIN public.inventory i USING(variant_id)
        WHERE v.product_id=:rid AND s.owner_id=:uid ORDER BY v.variant_id LIMIT :limit OFFSET :offset''',rid=product_id,uid=user['user_id'],limit=limit,offset=offset)
        return page(items,limit,offset)
