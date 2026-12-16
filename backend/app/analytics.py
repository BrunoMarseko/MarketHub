from datetime import date, timedelta, datetime, timezone
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException, Query, Path
from app.authorization import admin, seller, business_engine, rows

router = APIRouter(prefix='/api/v1', tags=['Analytics'])

# Only constant SQL fragments are interpolated; all user values are bound.
def report(engine, sql, **params):
    return [{k: str(v) if isinstance(v, Decimal) else v for k,v in r.items()}
            for r in rows(engine, sql, **params)]

@router.get('/admin/analytics/revenue')
def revenue(user=Depends(admin), engine=Depends(business_engine)):
    return report(engine, 'SELECT * FROM public.v_marketplace_revenue ORDER BY currency_code')

@router.get('/admin/analytics/sellers')
def sellers(limit:int=Query(20,ge=1,le=100), offset:int=Query(0,ge=0,le=100000), user=Depends(admin), engine=Depends(business_engine)):
    return report(engine, 'SELECT v.*,s.store_name FROM public.v_seller_revenue v JOIN public.stores s USING(store_id) ORDER BY store_id,currency_code LIMIT :lim OFFSET :off', lim=limit,off=offset)

@router.get('/seller/analytics/revenue')
def seller_revenue(user=Depends(seller), engine=Depends(business_engine)):
    return report(engine, 'SELECT v.*,s.store_name,v.net_amount-v.net_commission AS seller_net_amount FROM public.v_seller_revenue v JOIN public.stores s USING(store_id) WHERE s.owner_id=:uid ORDER BY store_id,currency_code',uid=user['user_id'])

def dates(start,end):
    end=end or datetime.now(timezone.utc).date()
    start=start or end-timedelta(days=29)
    if start>end or (end-start).days>365: raise HTTPException(422,'Invalid reporting date range (maximum 366 days)')
    return start,end

@router.get('/admin/analytics/daily-sales')
def daily(start:date|None=None,end:date|None=None,user=Depends(admin),engine=Depends(business_engine)):
    start,end=dates(start,end)
    return report(engine,'SELECT * FROM public.v_daily_sales WHERE sales_day BETWEEN :a AND :b ORDER BY sales_day,currency_code',a=start,b=end)

@router.get('/seller/analytics/daily-sales')
def seller_daily(start:date|None=None,end:date|None=None,user=Depends(seller),engine=Depends(business_engine)):
    start,end=dates(start,end)
    return report(engine,'''SELECT (o.created_at AT TIME ZONE 'UTC')::date AS sales_day,o.currency_code,count(DISTINCT o.order_id) AS order_count,sum(so.total_amount) AS gross_amount,sum(coalesce(r.amount,0)) AS refunded_amount,sum(so.total_amount-coalesce(r.amount,0)) AS net_amount FROM public.seller_orders so JOIN public.orders o USING(order_id) JOIN public.stores s USING(store_id) LEFT JOIN public.refunds r USING(seller_order_id) WHERE s.owner_id=:uid AND (o.created_at AT TIME ZONE 'UTC')::date BETWEEN :a AND :b GROUP BY 1,2 ORDER BY 1,2''',uid=user['user_id'],a=start,b=end)

@router.get('/admin/analytics/inventory')
def inventory(limit:int=Query(20,ge=1,le=100),offset:int=Query(0,ge=0,le=100000),mismatches_only:bool=False,user=Depends(admin),engine=Depends(business_engine)):
    return report(engine,'SELECT * FROM public.v_inventory_reconciliation WHERE (NOT :bad OR NOT reconciled) ORDER BY variant_id LIMIT :lim OFFSET :off',bad=mismatches_only,lim=limit,off=offset)

LOW='SELECT l.*,p.product_id,p.name,s.store_id,s.store_name FROM public.v_low_stock l JOIN public.product_variants v USING(variant_id) JOIN public.products p USING(product_id) JOIN public.stores s USING(store_id)'
@router.get('/admin/analytics/low-stock')
def low(limit:int=Query(20,ge=1,le=100),offset:int=Query(0,ge=0,le=100000),user=Depends(admin),engine=Depends(business_engine)):
    return report(engine,LOW+' ORDER BY quantity,variant_id LIMIT :lim OFFSET :off',lim=limit,off=offset)

@router.get('/seller/analytics/low-stock')
def seller_low(limit:int=Query(20,ge=1,le=100),offset:int=Query(0,ge=0,le=100000),user=Depends(seller),engine=Depends(business_engine)):
    return report(engine,LOW+' WHERE s.owner_id=:uid ORDER BY quantity,variant_id LIMIT :lim OFFSET :off',uid=user['user_id'],lim=limit,off=offset)

STATUS='SELECT so.status,count(*) AS seller_order_count FROM public.seller_orders so JOIN public.stores s USING(store_id)'
@router.get('/admin/analytics/order-status')
def status(user=Depends(admin),engine=Depends(business_engine)):
    return report(engine,STATUS+' GROUP BY so.status ORDER BY so.status')

@router.get('/seller/analytics/order-status')
def seller_status(user=Depends(seller),engine=Depends(business_engine)):
    return report(engine,STATUS+' WHERE s.owner_id=:uid GROUP BY so.status ORDER BY so.status',uid=user['user_id'])

@router.get('/admin/analytics/refunds')
def refunds(user=Depends(admin),engine=Depends(business_engine)):
    return report(engine,'''SELECT o.currency_code,count(*) AS refund_count,sum(r.amount) AS refunded_amount FROM public.refunds r JOIN public.orders o USING(order_id) GROUP BY o.currency_code ORDER BY o.currency_code''')

@router.get('/seller/analytics/product-ratings')
def seller_ratings(limit:int=Query(20,ge=1,le=100),offset:int=Query(0,ge=0,le=100000),user=Depends(seller),engine=Depends(business_engine)):
    return report(engine,'SELECT r.*,p.name,p.store_id FROM public.v_product_ratings r JOIN public.products p USING(product_id) JOIN public.stores s USING(store_id) WHERE s.owner_id=:uid ORDER BY product_id LIMIT :lim OFFSET :off',uid=user['user_id'],lim=limit,off=offset)

@router.get('/products/{product_id}/ratings')
def ratings(product_id:int=Path(gt=0,le=9223372036854775807),engine=Depends(business_engine)):
    result=report(engine,'SELECT r.* FROM public.v_product_ratings r WHERE r.product_id=:id AND EXISTS (SELECT 1 FROM public.v_product_catalogue c WHERE c.product_id=r.product_id)',id=product_id)
    if not result: raise HTTPException(404,'Product not found')
    return result[0]
