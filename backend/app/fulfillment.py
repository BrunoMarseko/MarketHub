"""Transactional order fulfillment. Actor IDs must originate from authenticated API context."""
import uuid
from sqlalchemy import text

class FulfillmentError(ValueError): pass

def change_status(engine, seller_order_id, actor_id, target, *, carrier=None, tracking_number=None):
    with engine.begin() as conn:
        def q(sql, **params): return conn.execute(text(sql),params)
        order=q('SELECT so.*,o.customer_id,s.owner_id FROM seller_orders so JOIN orders o USING(order_id) JOIN stores s USING(store_id) WHERE so.seller_order_id=:i FOR UPDATE OF so',i=seller_order_id).mappings().one_or_none()
        if order is None: raise FulfillmentError('Unknown seller order')
        roles=set(q("SELECT r.role_name FROM users u JOIN user_roles ur USING(user_id) JOIN roles r USING(role_id) WHERE u.user_id=:a AND u.status='active'",a=actor_id).scalars())
        admin='admin' in roles
        seller='seller' in roles and order['owner_id']==actor_id
        buyer='customer' in roles and order['customer_id']==actor_id
        allowed=admin or (seller and target in ('processing','packed','shipped','cancelled')) or (buyer and target in ('completed','cancelled')) or ('logistics' in roles and target=='delivered')
        if not allowed: raise FulfillmentError('Not authorized')
        old=order['status']
        if old==target: return target
        transitions={'paid':{'processing','cancelled'},'processing':{'packed','cancelled'},'packed':{'shipped'},'shipped':{'delivered'},'delivered':{'completed'}}
        if target not in transitions.get(old,set()): raise FulfillmentError('Invalid status transition')
        if target=='cancelled':
            payment=q('SELECT payment_id FROM payments WHERE order_id=:o FOR UPDATE',o=order['order_id']).scalar_one()
            q("INSERT INTO refunds(payment_id,seller_order_id,order_id,refund_reference,amount,reason) VALUES (:p,:i,:o,:r,:t,'Order cancelled')",p=payment,i=seller_order_id,o=order['order_id'],r=uuid.uuid4().hex,t=order['total_amount'])
            items=q('SELECT order_item_id,variant_id,quantity FROM order_items WHERE seller_order_id=:i ORDER BY variant_id',i=seller_order_id).mappings().all()
            for item in items:
                reason='cancel:'+str(item['order_item_id'])
                q("SELECT adjust_inventory(:v,:d,'cancellation',:a,:r)",v=item['variant_id'],d=item['quantity'],a=actor_id,r=reason)
                result=q('UPDATE inventory_movements SET order_item_id=:i WHERE variant_id=:v AND reason=:r AND order_item_id IS NULL',i=item['order_item_id'],v=item['variant_id'],r=reason)
                if result.rowcount!=1: raise FulfillmentError('Inventory movement mismatch')
        elif target=='shipped':
            if not carrier or not tracking_number: raise FulfillmentError('Carrier and tracking required')
            q('INSERT INTO shipments(seller_order_id,carrier,tracking_number) VALUES (:i,:c,:t)',i=seller_order_id,c=carrier,t=tracking_number)
        elif target=='delivered':
            if q("UPDATE shipments SET status='delivered',delivered_at=now() WHERE seller_order_id=:i AND status='shipped'",i=seller_order_id).rowcount!=1: raise FulfillmentError('Shipment missing')
        q("SELECT set_config('markethub.actor_id',:a,true)",a=str(actor_id))
        q('UPDATE seller_orders SET status=:s WHERE seller_order_id=:i',s=target,i=seller_order_id)
        q("SELECT set_config('markethub.actor_id','',true)")
        q("INSERT INTO audit_logs(actor_id,action,entity_type,entity_id,old_values,new_values) VALUES (:a,'status_change','seller_order',:i,jsonb_build_object('status',CAST(:old AS text)),jsonb_build_object('status',CAST(:new AS text)))",a=actor_id,i=str(seller_order_id),old=old,new=target)
        return target
