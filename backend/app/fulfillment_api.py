"""Ownership-scoped fulfillment endpoints using the existing transaction engine."""
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.exc import IntegrityError
from app.authorization import customer, seller, admin, require_roles, business_engine, rows, one_owned
from app.fulfillment import change_status, FulfillmentError

router=APIRouter(prefix='/api/v1',tags=['Order fulfillment'])
logistics=require_roles('logistics')
MAX=9223372036854775807
FIELDS='so.seller_order_id,so.order_id,so.store_id,so.status,CAST(so.total_amount AS text) AS total_amount,so.created_at'
JOIN=' FROM seller_orders so JOIN orders o USING(order_id) JOIN stores s USING(store_id) '
class Transition(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    status: Literal['processing','packed','shipped','delivered','completed','cancelled']
    carrier: str | None=Field(None,min_length=1,max_length=100)
    tracking_number: str | None=Field(None,min_length=1,max_length=150)
    @model_validator(mode='after')
    def shipping(self):
        if self.status=='shipped':
            if not self.carrier or not self.tracking_number: raise ValueError('Carrier and tracking required')
        elif self.carrier is not None or self.tracking_number is not None: raise ValueError('Shipping fields only allowed for shipped')
        return self

def scope(role):
    return {'customer':'o.customer_id=:uid','seller':'s.owner_id=:uid','admin':'TRUE','logistics':"so.status IN ('shipped','delivered')"}[role]

def register(role,dependency,targets):
    prefix='/'+role+'/seller-orders'
    def listing(limit:int=Query(20,ge=1,le=100),offset:int=Query(0,ge=0,le=100000),user=Depends(dependency),engine=Depends(business_engine)):
        return {'items':rows(engine,'SELECT '+FIELDS+JOIN+'WHERE '+scope(role)+' ORDER BY so.seller_order_id DESC LIMIT :lim OFFSET :off',uid=user['user_id'],lim=limit,off=offset),'limit':limit,'offset':offset}
    def detail(seller_order_id:int=Path(gt=0,le=MAX),user=Depends(dependency),engine=Depends(business_engine)):
        return one_owned(engine,'SELECT '+FIELDS+JOIN+'WHERE so.seller_order_id=:id AND '+scope(role),id=seller_order_id,uid=user['user_id'])
    def history(seller_order_id:int=Path(gt=0,le=MAX),user=Depends(dependency),engine=Depends(business_engine)):
        detail(seller_order_id,user,engine)
        return rows(engine,'SELECT previous_status,new_status,created_at FROM order_status_history WHERE seller_order_id=:id ORDER BY history_id',id=seller_order_id)
    def shipment(seller_order_id:int=Path(gt=0,le=MAX),user=Depends(dependency),engine=Depends(business_engine)):
        detail(seller_order_id,user,engine)
        return one_owned(engine,'SELECT carrier,tracking_number,status,shipped_at,delivered_at FROM shipments WHERE seller_order_id=:id',id=seller_order_id)
    def transition(body:Transition,seller_order_id:int=Path(gt=0,le=MAX),user=Depends(dependency),engine=Depends(business_engine)):
        if body.status not in targets: raise HTTPException(403,'Transition not permitted for this role')
        detail(seller_order_id,user,engine)
        try:
            status=change_status(engine,seller_order_id,user['user_id'],body.status,carrier=body.carrier,tracking_number=body.tracking_number)
        except FulfillmentError as exc:
            if str(exc)=='Not authorized': raise HTTPException(403,'Transition not permitted') from exc
            if str(exc)=='Unknown seller order': raise HTTPException(404,'Resource not found') from exc
            raise HTTPException(409,'Invalid fulfillment transition') from exc
        except IntegrityError as exc: raise HTTPException(409,'Fulfillment constraint conflict') from exc
        return {'seller_order_id':seller_order_id,'status':status}
    for suffix,fn,method in [('',listing,'GET'),('/{seller_order_id}',detail,'GET'),('/{seller_order_id}/history',history,'GET'),('/{seller_order_id}/shipment',shipment,'GET'),('/{seller_order_id}/status',transition,'PATCH')]:
        router.add_api_route(prefix+suffix,fn,methods=[method],name=role+'_'+fn.__name__)
register('customer',customer,{'completed','cancelled'})
register('seller',seller,{'processing','packed','shipped','cancelled'})
register('logistics',logistics,{'delivered'})
register('admin',admin,{'processing','packed','shipped','delivered','completed','cancelled'})
