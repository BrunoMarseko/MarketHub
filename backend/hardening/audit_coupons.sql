BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY;
SELECT 'seller discount mismatch' AS check_name,count(*) AS violations FROM seller_orders s LEFT JOIN coupon_redemptions r USING(seller_order_id) WHERE s.discount_amount IS DISTINCT FROM coalesce(r.discount_amount,0)
UNION ALL SELECT 'order discount mismatch',count(*) FROM orders o LEFT JOIN (SELECT order_id,sum(discount_amount) AS discount FROM seller_orders GROUP BY order_id) s USING(order_id) WHERE o.discount_amount IS DISTINCT FROM s.discount
UNION ALL SELECT 'coupon store mismatch',count(*) FROM coupon_redemptions r JOIN coupons c USING(coupon_id) JOIN seller_orders s USING(seller_order_id) WHERE c.store_id<>s.store_id
UNION ALL SELECT 'coupon global limit exceeded',count(*) FROM (SELECT c.coupon_id FROM coupons c JOIN coupon_redemptions r USING(coupon_id) WHERE c.usage_limit IS NOT NULL GROUP BY c.coupon_id,c.usage_limit HAVING count(*)>c.usage_limit) x
UNION ALL SELECT 'coupon user limit exceeded',count(*) FROM (SELECT c.coupon_id,o.customer_id FROM coupons c JOIN coupon_redemptions r USING(coupon_id) JOIN seller_orders s USING(seller_order_id) JOIN orders o USING(order_id) GROUP BY c.coupon_id,o.customer_id,c.per_user_limit HAVING count(*)>c.per_user_limit) x;
COMMIT;
