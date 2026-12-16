"""Customer-owned carts, addresses and simulated checkout endpoints."""
from typing import Annotated, Literal
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Path, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import text
from app.authorization import customer, business_engine
from app.checkout import checkout, preview, CheckoutError

router=APIRouter(prefix='/api/v1/customer',tags=['Cart and checkout'])
ID=Annotated[int,Field(gt=0,le=9223372036854775807)]
RID=Annotated[int,Path(gt=0,le=9223372036854775807)]
Qty=Annotated[int,Field(strict=True,gt=0,le=2147483647)]
Currency=Literal['TWD','USD','ZAR']
class Strict(BaseModel):
    model_config=ConfigDict(extra='forbid')
class Quantity(Strict):
    quantity:Qty
class AddItem(Quantity):
    variant_id:ID
Name=Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=150)]
Place=Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=100)]
Phone=Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=30)]
Line=Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=2000)]
Country=Annotated[str,StringConstraints(pattern=r'^[A-Z]{2}$')]
class Address(Strict):
    recipient_name:Name
    phone_number:Phone
    country_code:Country
    region:Place
    city:Place
    district:Place|None=None
    address_line:Line
    postal_code:str|None=Field(None,max_length=20)
    is_default:bool=False
class AddressPatch(Strict):
    recipient_name:Name|None=None
    phone_number:Phone|None=None
    country_code:Country|None=None
    region:Place|None=None
    city:Place|None=None
    district:Place|None=None
    address_line:Line|None=None
    postal_code:str|None=Field(None,max_length=20)
    is_default:bool|None=None
    @model_validator(mode='after')
    def validate_patch(self):
        if not self.model_fields_set or any(getattr(self,k) is None for k in self.model_fields_set-{'district','postal_code'}):
            raise ValueError('Nonempty patch with non-null required fields expected')
        return self
Code=Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=50,pattern=r'^[A-Za-z0-9_-]+$')]
class Quote(Strict):
    address_id:ID
    currency:Currency='TWD'
    coupons:dict[ID,Code]=Field(default_factory=dict,max_length=100)
class Purchase(Quote):
    idempotency_key:UUID
    simulate_success:bool=True

def q(c,sql,**params): return c.execute(text(sql),params)
def maps(result): return [dict(r) for r in result.mappings()]
def missing(): raise HTTPException(404,'Resource not found')
def lock_cart(c,uid):
    q(c,'INSERT INTO carts(user_id) VALUES (:uid) ON CONFLICT(user_id) DO NOTHING',uid=uid)
    return q(c,'SELECT cart_id FROM carts WHERE user_id=:uid FOR UPDATE',uid=uid).scalar_one()

def cart_view(c,uid):
    cart=q(c,'SELECT cart_id FROM carts WHERE user_id=:uid',uid=uid).scalar_one_or_none()
    items=maps(q(c,"""SELECT ci.variant_id,ci.quantity,p.product_id,p.name,v.variant_name,s.store_id,s.store_name,s.currency_code,CAST(v.price AS text) AS price, i.quantity AS stock,
       (p.status='active' AND s.approval_status='approved' AND cat.is_active AND v.is_active AND i.quantity>=ci.quantity) AS available
       FROM cart_items ci JOIN product_variants v USING(variant_id) JOIN products p USING(product_id) JOIN stores s USING(store_id) JOIN categories cat USING(category_id) JOIN inventory i USING(variant_id) WHERE ci.cart_id=:cart ORDER BY ci.variant_id""",cart=cart)) if cart is not None else []
    return {'cart_id':cart,'items':items}

@router.get('/cart')
def get_cart(user=Depends(customer),engine=Depends(business_engine)):
    with engine.connect() as c: return cart_view(c,user['user_id'])

def set_item(engine,uid,vid,quantity,add):
    with engine.begin() as c:
        cart=lock_cart(c,uid)
        existing=q(c,'SELECT quantity FROM cart_items WHERE cart_id=:cart AND variant_id=:vid',cart=cart,vid=vid).scalar_one_or_none()
        if not add and existing is None: missing()
        qty=quantity+(existing or 0) if add else quantity
        stock=q(c,"""SELECT i.quantity FROM inventory i JOIN product_variants v USING(variant_id) JOIN products p USING(product_id) JOIN stores s USING(store_id) JOIN categories cat USING(category_id) WHERE v.variant_id=:vid AND v.is_active AND p.status='active' AND s.approval_status='approved' AND cat.is_active""",vid=vid).scalar_one_or_none()
        if stock is None: missing()
        if qty>stock: raise HTTPException(409,'Insufficient stock')
        q(c,'INSERT INTO cart_items(cart_id,variant_id,quantity) VALUES (:cart,:vid,:qty) ON CONFLICT(cart_id,variant_id) DO UPDATE SET quantity=EXCLUDED.quantity',cart=cart,vid=vid,qty=qty)
        q(c,'UPDATE carts SET updated_at=now() WHERE cart_id=:cart',cart=cart)
        return cart_view(c,uid)

@router.post('/cart/items',status_code=200)
def add_item(body:AddItem,user=Depends(customer),engine=Depends(business_engine)):
    return set_item(engine,user['user_id'],body.variant_id,body.quantity,True)
@router.patch('/cart/items/{variant_id}')
def update_item(variant_id:RID,body:Quantity,user=Depends(customer),engine=Depends(business_engine)):
    return set_item(engine,user['user_id'],variant_id,body.quantity,False)
@router.delete('/cart/items/{variant_id}',status_code=204)
def remove_item(variant_id:RID,user=Depends(customer),engine=Depends(business_engine)):
    with engine.begin() as c:
        cart=lock_cart(c,user['user_id'])
        if not q(c,'DELETE FROM cart_items WHERE cart_id=:cart AND variant_id=:vid',cart=cart,vid=variant_id).rowcount: missing()
        q(c,'UPDATE carts SET updated_at=now() WHERE cart_id=:cart',cart=cart)
    return Response(status_code=204)
@router.delete('/cart/items',status_code=204)
def clear_cart(user=Depends(customer),engine=Depends(business_engine)):
    with engine.begin() as c:
        cart=lock_cart(c,user['user_id'])
        q(c,'DELETE FROM cart_items WHERE cart_id=:cart',cart=cart)
        q(c,'UPDATE carts SET updated_at=now() WHERE cart_id=:cart',cart=cart)
    return Response(status_code=204)

FIELDS='address_id,recipient_name,phone_number,country_code,region,city,district,address_line,postal_code,is_default'
@router.get('/addresses')
def addresses(user=Depends(customer),engine=Depends(business_engine)):
    with engine.connect() as c: return maps(q(c,'SELECT '+FIELDS+' FROM addresses WHERE user_id=:uid ORDER BY is_default DESC,address_id',uid=user['user_id']))
@router.post('/addresses',status_code=201)
def create_address(body:Address,user=Depends(customer),engine=Depends(business_engine)):
    uid=user['user_id']; values=body.model_dump()
    with engine.begin() as c:
        lock_cart(c,uid) # serialize default-address changes for this user
        if body.is_default: q(c,'UPDATE addresses SET is_default=false WHERE user_id=:uid AND is_default',uid=uid)
        cols=','.join(values); binds=','.join(':'+k for k in values)
        return dict(q(c,f'INSERT INTO addresses(user_id,{cols}) VALUES (:uid,{binds}) RETURNING '+FIELDS,uid=uid,**values).mappings().one())
@router.patch('/addresses/{address_id}')
def edit_address(address_id:RID,body:AddressPatch,user=Depends(customer),engine=Depends(business_engine)):
    uid=user['user_id']; values=body.model_dump(exclude_unset=True)
    with engine.begin() as c:
        lock_cart(c,uid)
        if not q(c,'SELECT 1 FROM addresses WHERE user_id=:uid AND address_id=:aid',uid=uid,aid=address_id).first(): missing()
        if values.get('is_default'): q(c,'UPDATE addresses SET is_default=false WHERE user_id=:uid AND is_default',uid=uid)
        assignments=','.join(k+'=:'+k for k in values)
        return dict(q(c,'UPDATE addresses SET '+assignments+' WHERE user_id=:uid AND address_id=:aid RETURNING '+FIELDS,uid=uid,aid=address_id,**values).mappings().one())

@router.post('/checkout/preview')
def quote(body:Quote,user=Depends(customer),engine=Depends(business_engine)):
    try: return preview(engine,user['user_id'],body.address_id,body.currency,coupons=body.coupons)
    except CheckoutError as exc: raise HTTPException(409,str(exc)) from None
@router.post('/checkout')
def purchase(body:Purchase,user=Depends(customer),engine=Depends(business_engine)):
    try: oid=checkout(engine,user['user_id'],body.address_id,body.currency,body.idempotency_key,body.simulate_success,coupons=body.coupons)
    except CheckoutError as exc: raise HTTPException(409,str(exc)) from None
    if oid is None: raise HTTPException(402,'Simulated payment failed; use a new key')
    return {'order_id':oid,'status':'succeeded'}

@router.get('/orders/{order_id}/items')
def order_items(order_id:RID,user=Depends(customer),engine=Depends(business_engine)):
    with engine.connect() as c:
        if not q(c,'SELECT 1 FROM orders WHERE order_id=:oid AND customer_id=:uid',oid=order_id,uid=user['user_id']).first(): missing()
        return maps(q(c,'''SELECT oi.order_item_id,so.seller_order_id,so.store_id,oi.variant_id,oi.product_name_snapshot,oi.sku_snapshot,oi.variant_snapshot,oi.quantity,CAST(oi.unit_price AS text) AS unit_price,CAST(oi.line_total AS text) AS line_total FROM order_items oi JOIN seller_orders so USING(seller_order_id) JOIN orders o USING(order_id) WHERE o.order_id=:oid AND o.customer_id=:uid ORDER BY oi.order_item_id''',oid=order_id,uid=user['user_id']))
@router.get('/orders/{order_id}/payment')
def payment(order_id:RID,user=Depends(customer),engine=Depends(business_engine)):
    with engine.connect() as c:
        row=q(c,'''SELECT p.payment_id,p.payment_reference,CAST(p.amount AS text) AS amount,p.payment_method,p.status,p.paid_at,o.currency_code FROM payments p JOIN orders o USING(order_id) WHERE o.order_id=:oid AND o.customer_id=:uid''',oid=order_id,uid=user['user_id']).mappings().one_or_none()
        if row is None: missing()
        return dict(row)
