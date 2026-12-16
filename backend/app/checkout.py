"""Local simulated checkout. Caller must authenticate customer before invoking."""
import hashlib, json, uuid
from decimal import Decimal, ROUND_HALF_UP
from sqlalchemy import text

class CheckoutError(ValueError): pass

def normalize_coupons(coupons):
    if coupons is None: coupons={}
    if not isinstance(coupons,dict): raise CheckoutError('Coupons must map store IDs to codes')
    selected={}
    for sid,code in coupons.items():
        if type(sid) is not int or sid<=0 or not isinstance(code,str) or not code.strip(): raise CheckoutError('Invalid coupon selection')
        selected[sid]=code.strip().upper()
    return selected

def query(connection,sql,**params): return connection.execute(text(sql),params)

def calculate(c,user_id,address_id,currency,selected):
    if not query(c,"SELECT 1 FROM users u JOIN user_roles ur USING(user_id) JOIN roles r USING(role_id) WHERE u.user_id=:u AND u.status='active' AND r.role_name='customer'",u=user_id).first(): raise CheckoutError('Customer not authorized')
    addr=query(c,'SELECT to_jsonb(a) FROM addresses a WHERE address_id=:a AND user_id=:u',a=address_id,u=user_id).scalar_one_or_none()
    if addr is None: raise CheckoutError('Invalid address')
    places=query(c,'SELECT decimal_places FROM currencies WHERE currency_code=:x AND is_active',x=currency).scalar_one_or_none()
    if places is None: raise CheckoutError('Invalid currency')
    quantum=Decimal(1).scaleb(-places)
    def rounded(x): return x.quantize(quantum,rounding=ROUND_HALF_UP)
    cart=query(c,'SELECT cart_id FROM carts WHERE user_id=:u FOR UPDATE',u=user_id).scalar_one_or_none()
    if cart is None: raise CheckoutError('Empty cart')
    rows=query(c,"""SELECT ci.variant_id,ci.quantity,v.price,v.sku,v.attributes,v.is_active,p.name,p.status,s.store_id,s.currency_code,s.commission_rate,s.approval_status,cat.is_active AS category_active,i.quantity AS stock FROM cart_items ci JOIN product_variants v USING(variant_id) JOIN products p USING(product_id) JOIN stores s USING(store_id) JOIN categories cat USING(category_id) JOIN inventory i USING(variant_id) WHERE ci.cart_id=:cart ORDER BY ci.variant_id FOR UPDATE OF i,ci,v,p,s,cat""",cart=cart).mappings().all()
    if not rows: raise CheckoutError('Empty cart')
    groups={}
    for r in rows:
        if not r['is_active'] or not r['category_active'] or r['status']!='active' or r['approval_status']!='approved' or r['stock']<r['quantity']: raise CheckoutError('Unavailable product or insufficient stock')
        g=groups.get(r['store_id'])
        if g is None:
            fxid=None; rate=Decimal(1)
            if r['currency_code']!=currency:
                fx=query(c,'SELECT exchange_rate_id,rate FROM exchange_rates WHERE source_currency=:s AND target_currency=:t AND effective_at<=now() ORDER BY effective_at DESC LIMIT 1',s=r['currency_code'],t=currency).first()
                if fx is None: raise CheckoutError('Missing exchange rate')
                fxid,rate=fx
            g=groups[r['store_id']]={'source':r['currency_code'],'rate':rate,'fxid':fxid,'commission':r['commission_rate'],'items':[],'subtotal':Decimal(0)}
        price=rounded(r['price']*g['rate']); line=price*r['quantity']; g['items'].append((r,price,line)); g['subtotal']+=line
    if not selected.keys() <= groups.keys(): raise CheckoutError('Coupon store not in cart')
    # Locks are acquired in store-ID order; database trigger independently checks redemption.
    for sid,g in sorted(groups.items()):
        g['discount']=Decimal(0)
        if sid not in selected: continue
        if g['source']!=currency: raise CheckoutError('Coupon requires seller currency')
        cp=query(c,"SELECT *, (is_active AND now()>=starts_at AND now()<ends_at) AS eligible FROM coupons WHERE store_id=:s AND code=:code FOR UPDATE",s=sid,code=selected[sid]).mappings().one_or_none()
        if cp is None or not cp['eligible'] or g['subtotal']<cp['minimum_amount']: raise CheckoutError('Coupon not eligible')
        used,user_used=query(c,"SELECT count(*),count(*) FILTER (WHERE o.customer_id=:u) FROM coupon_redemptions cr JOIN seller_orders so USING(seller_order_id) JOIN orders o USING(order_id) WHERE cr.coupon_id=:id",u=user_id,id=cp['coupon_id']).one()
        if (cp['usage_limit'] is not None and used>=cp['usage_limit']) or user_used>=cp['per_user_limit']: raise CheckoutError('Coupon usage limit reached')
        raw=cp['discount_value'] if cp['discount_type']=='fixed' else g['subtotal']*cp['discount_value']/100
        g['discount']=rounded(min(raw,g['subtotal'],cp['maximum_discount'] if cp['maximum_discount'] is not None else g['subtotal']))
        if g['discount']<=0: raise CheckoutError('Coupon discount rounds to zero')
        g['coupon_id']=cp['coupon_id']
    subtotal=sum(g['subtotal'] for g in groups.values())
    discount=sum(g['discount'] for g in groups.values())
    total=subtotal-discount
    return addr, cart, groups, subtotal, discount, total, rounded

def preview(engine,user_id,address_id,currency,*,coupons=None):
    with engine.begin() as c:
        _, _, groups, subtotal, discount, total, rounded = calculate(c,user_id,address_id,currency,normalize_coupons(coupons))
        return {"currency_code":currency,"subtotal":str(subtotal),"discount_amount":str(discount),"shipping_fee":"0","total_amount":str(total),"stores":[{"store_id":sid,"source_currency":g["source"],"exchange_rate":str(g["rate"]),"subtotal":str(g["subtotal"]),"discount_amount":str(g["discount"]),"total_amount":str(g["subtotal"]-g["discount"]),"items":[{"variant_id":r["variant_id"],"name":r["name"],"quantity":r["quantity"],"unit_price":str(price),"line_total":str(line)} for r,price,line in g["items"]]} for sid,g in sorted(groups.items())]}

def checkout(engine, user_id, address_id, currency, key, simulate_success=True, *, coupons=None):
    selected=normalize_coupons(coupons)
    payload=[address_id,currency,simulate_success]
    if selected: payload.append(sorted(selected.items()))
    key=uuid.UUID(str(key)); signature=hashlib.sha256(json.dumps(payload).encode()).hexdigest()
    with engine.begin() as c:
        query(c,"INSERT INTO checkout_requests(user_id,idempotency_key,request_hash) VALUES (:u,:k,:h) ON CONFLICT(user_id,idempotency_key) DO NOTHING",u=user_id,k=key,h=signature)
        req=query(c,"SELECT * FROM checkout_requests WHERE user_id=:u AND idempotency_key=:k FOR UPDATE",u=user_id,k=key).mappings().one()
        if req['request_hash']!=signature: raise CheckoutError('Idempotency key reused with different parameters')
        rid=req['checkout_request_id']
        if req['status']=='succeeded': return query(c,'SELECT order_id FROM orders WHERE checkout_request_id=:r',r=rid).scalar_one()
        if req['status']=='failed': raise CheckoutError('Previous checkout failed; use a new key')
        if not simulate_success:
            query(c,"UPDATE checkout_requests SET status='failed',error_code='payment_failed',completed_at=now() WHERE checkout_request_id=:r",r=rid)
            return None
        addr, cart, groups, subtotal, discount, total, rounded = calculate(c,user_id,address_id,currency,selected)
        oid=query(c,"INSERT INTO orders(order_number,customer_id,checkout_request_id,currency_code,subtotal,discount_amount,total_amount,delivery_address) VALUES (:n,:u,:r,:x,:sub,:d,:t,CAST(:a AS jsonb)) RETURNING order_id",n='MH-'+uuid.uuid4().hex,u=user_id,r=rid,x=currency,sub=subtotal,d=discount,t=total,a=json.dumps(addr)).scalar_one()
        for sid,g in groups.items():
            net=g['subtotal']-g['discount']
            so=query(c,"INSERT INTO seller_orders(order_id,store_id,source_currency,exchange_rate_id,exchange_rate_snapshot,subtotal,discount_amount,total_amount,commission_rate,commission_amount) VALUES (:o,:s,:src,:fx,:rate,:sub,:d,:t,:cr,:ca) RETURNING seller_order_id",o=oid,s=sid,src=g['source'],fx=g['fxid'],rate=g['rate'],sub=g['subtotal'],d=g['discount'],t=net,cr=g['commission'],ca=rounded(net*g['commission'])).scalar_one()
            if 'coupon_id' in g:
                query(c,"INSERT INTO coupon_redemptions(coupon_id,seller_order_id,discount_amount) VALUES (:id,:s,:d)",id=g['coupon_id'],s=so,d=g['discount'])
            for r,price,line in g['items']:
                item=query(c,"INSERT INTO order_items(seller_order_id,variant_id,product_name_snapshot,sku_snapshot,variant_snapshot,quantity,source_unit_price,unit_price,line_total) VALUES (:s,:v,:n,:sku,CAST(:a AS jsonb),:q,:p,:up,:l) RETURNING order_item_id",s=so,v=r['variant_id'],n=r['name'],sku=r['sku'],a=json.dumps(r['attributes']),q=r['quantity'],p=r['price'],up=price,l=line).scalar_one()
                query(c,"SELECT adjust_inventory(:v,:d,'sale',:u,:reason)",v=r['variant_id'],d=-r['quantity'],u=user_id,reason='checkout:'+str(item))
                query(c,"UPDATE inventory_movements SET order_item_id=:i WHERE variant_id=:v AND reason=:reason AND order_item_id IS NULL",i=item,v=r['variant_id'],reason='checkout:'+str(item))
        query(c,'INSERT INTO payments(order_id,payment_reference,amount) VALUES (:o,:r,:t)',o=oid,r=uuid.uuid4().hex,t=total)
        query(c,'DELETE FROM cart_items WHERE cart_id=:c',c=cart)
        query(c,"UPDATE checkout_requests SET status='succeeded',completed_at=now() WHERE checkout_request_id=:r",r=rid)
        return oid
