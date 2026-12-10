"""Synthetic benchmark only. Run from backend with python -m hardening.generate_benchmark."""
import argparse, random, time, uuid
from sqlalchemy import text
from app.db import make_engine
from app.checkout import checkout

def q(c, sql, **params):
    return c.execute(text(sql), params)

def main():
    p=argparse.ArgumentParser(); p.add_argument('--products',type=int,default=10000); p.add_argument('--orders',type=int,default=20000); p.add_argument('--customers',type=int,default=5000); p.add_argument('--stores',type=int,default=100); args=p.parse_args()
    if min(args.products,args.customers,args.stores)<1 or args.orders<0: p.error('Invalid counts')
    e=make_engine(); rng=random.Random(42); start=time.perf_counter()
    try:
        with e.begin() as c:
            if e.url.database!='markethub_benchmark' or q(c,'SELECT current_database()').scalar_one()!='markethub_benchmark': raise RuntimeError('Refusing to write outside benchmark database')
            if any(q(c,f'SELECT EXISTS(SELECT 1 FROM {t})').scalar_one() for t in ('users','products','orders')): raise RuntimeError('Benchmark database must be empty; use a fresh database')
            cats=q(c,'SELECT category_id FROM categories WHERE is_active ORDER BY category_id').scalars().all()
            stores=[]; buyers=[]; variants=[]
            for i in range(args.stores):
                u=q(c,"INSERT INTO users(email,password_hash,full_name,preferred_currency) VALUES (:email,'disabled-synthetic','Synthetic seller','TWD') RETURNING user_id",email=f'seller{i}@example.invalid').scalar_one()
                q(c,"INSERT INTO user_roles(user_id,role_id) SELECT :u,role_id FROM roles WHERE role_name='seller'",u=u)
                stores.append(q(c,"INSERT INTO stores(owner_id,store_name,slug,currency_code,approval_status) VALUES (:u,:name,:slug,'TWD','approved') RETURNING store_id",u=u,name=f'Benchmark store {i}',slug=f'benchmark-store-{i}').scalar_one())
            for i in range(args.customers):
                u=q(c,"INSERT INTO users(email,password_hash,full_name,preferred_currency) VALUES (:email,'disabled-synthetic','Synthetic customer','TWD') RETURNING user_id",email=f'buyer{i}@example.invalid').scalar_one()
                q(c,"INSERT INTO user_roles(user_id,role_id) SELECT :u,role_id FROM roles WHERE role_name='customer'",u=u)
                a=q(c,"INSERT INTO addresses(user_id,recipient_name,phone_number,country_code,region,city,address_line) VALUES (:u,'Synthetic','000','TW','Test','Test','Test') RETURNING address_id",u=u).scalar_one()
                cart=q(c,'INSERT INTO carts(user_id) VALUES (:u) RETURNING cart_id',u=u).scalar_one(); buyers.append((u,a,cart))
            for i in range(args.products):
                pid=q(c,"INSERT INTO products(store_id,category_id,name,description,status) VALUES (:s,:cat,:n,'Synthetic benchmark product','active') RETURNING product_id",s=stores[i%len(stores)],cat=rng.choice(cats),n=f'Benchmark product {i:05d}').scalar_one()
                for j in range(2):
                    v=q(c,'INSERT INTO product_variants(product_id,sku,variant_name,price) VALUES (:p,:sku,:n,:price) RETURNING variant_id',p=pid,sku=f'BENCH-{i}-{j}',n=f'Variant {j}',price=rng.randrange(100,5001)).scalar_one()
                    variants.append(v)
            # Pre-plan exact demand to avoid stock shortages even for the small smoke dataset.
            plan=[(rng.choice(buyers),rng.sample(variants,min(2,len(variants)))) for _ in range(args.orders)]
            from collections import Counter
            demand=Counter(v for _,vs in plan for v in vs)
            for v in variants: q(c,"SELECT adjust_inventory(:v,:qty,'restock')",v=v,qty=demand[v]+10)
        print(f'Catalogue committed: {len(variants)} variants',flush=True)
        for i,((u,a,cart),vs) in enumerate(plan,1):
            with e.begin() as c:
                for v in vs: q(c,'INSERT INTO cart_items(cart_id,variant_id,quantity) VALUES (:cart,:v,1)',cart=cart,v=v)
            checkout(e,u,a,'TWD',uuid.uuid5(uuid.NAMESPACE_URL,f'markethub-benchmark-{i}'))
            if i%500==0 or i==args.orders: print(f'Orders: {i}/{args.orders}',flush=True)
        with e.connect() as c:
            for t in ('users','stores','products','product_variants','inventory','orders','seller_orders','order_items','payments','inventory_movements'):
                print(f'{t}: {q(c,f"SELECT count(*) FROM {t}").scalar_one()}')
        print(f'Elapsed seconds: {time.perf_counter()-start:.2f}')
    finally: e.dispose()

if __name__=='__main__': main()
