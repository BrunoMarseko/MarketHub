"""Benchmark-only, rollback candidate indexes and temporary fixture edits."""
import csv
import json
import statistics
from pathlib import Path
from app.db import make_engine

OUT = Path(__file__).resolve().parents[2] / 'test_results' / 'index_benchmark'
RUNS = 7

EXPERIMENTS = [
    ('product_name', "SELECT product_id,name FROM products WHERE name='Benchmark product 04200'", 'products', 'mh_bench_name', 'CREATE INDEX mh_bench_name ON products(name)', None),
    ('customer_history', 'SELECT order_id,created_at,total_amount FROM orders WHERE customer_id={buyer} ORDER BY created_at DESC,order_id DESC LIMIT 20', 'orders', 'mh_bench_customer', 'CREATE INDEX mh_bench_customer ON orders(customer_id,created_at DESC,order_id DESC) INCLUDE (total_amount)', None),
    ('seller_history', 'SELECT seller_order_id,created_at,total_amount FROM seller_orders WHERE store_id={store} ORDER BY created_at DESC LIMIT 20', 'seller_orders', 'mh_bench_seller', 'CREATE INDEX mh_bench_seller ON seller_orders(store_id,created_at DESC) INCLUDE (seller_order_id,total_amount)', None),
    ('low_stock', 'SELECT variant_id,quantity FROM inventory WHERE quantity <= low_stock_threshold', 'inventory', 'mh_bench_low_stock', 'CREATE INDEX mh_bench_low_stock ON inventory(variant_id) INCLUDE (quantity) WHERE quantity <= low_stock_threshold', 'UPDATE inventory SET low_stock_threshold=quantity WHERE variant_id % 100=0'),
    ('jsonb_attributes', "SELECT variant_id FROM product_variants WHERE attributes @> CAST('{\"benchmark_tag\":\"rare\"}' AS jsonb)", 'product_variants', 'mh_bench_attributes', 'CREATE INDEX mh_bench_attributes ON product_variants USING gin(attributes jsonb_path_ops)', "UPDATE product_variants SET attributes=attributes || jsonb_build_object('benchmark_tag',CASE WHEN variant_id % 100=0 THEN 'rare' ELSE 'common' END)"),
    ('financial_report', 'SELECT * FROM v_marketplace_revenue', None, None, None, None),
]

def sql(c, s):
    return c.execute(__import__("sqlalchemy").text(s))

def plan(c, query):
    raw=sql(c,'EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) '+query).scalar_one()
    return (json.loads(raw) if isinstance(raw,str) else raw)[0]

def measure(c, query):
    plan(c,query)  # warm-up, excluded
    return [plan(c,query) for _ in range(RUNS)]

def summarize(plans):
    return statistics.median(p['Execution Time'] for p in plans)

def nodes(p):
    root=p['Plan']; return [root['Node Type'] + (' / '+root['Index Name'] if 'Index Name' in root else '')]+[n for child in root.get('Plans',[]) for n in nodes({'Plan':child})]

def main():
    e=make_engine(); rows=[]
    try:
        with e.connect() as c:
            if sql(c,'SELECT current_database()').scalar_one()!='markethub_benchmark':
                raise RuntimeError('Refusing to run outside markethub_benchmark')
            if sql(c,'SELECT count(*) FROM orders').scalar_one()!=20000:
                raise RuntimeError('Expected full 20,000-order benchmark dataset')
            buyer=sql(c,'SELECT customer_id FROM orders GROUP BY customer_id ORDER BY count(*) DESC,customer_id LIMIT 1').scalar_one()
            store=sql(c,'SELECT store_id FROM seller_orders GROUP BY store_id ORDER BY count(*) DESC,store_id LIMIT 1').scalar_one()
            c.rollback()
            OUT.mkdir(parents=True,exist_ok=True)
            for name,query,table,index,ddl,fixture in EXPERIMENTS:
                # Only the two history queries contain format placeholders; JSON braces are literal.
                query=query.replace('{buyer}',str(buyer)).replace('{store}',str(store))
                tx=c.begin()
                try:
                    sql(c,"SET LOCAL statement_timeout='120s'")
                    sql(c,"SET LOCAL lock_timeout='10s'")
                    if fixture: sql(c,fixture)
                    if table: sql(c,'ANALYZE '+table)
                    before=measure(c,query)
                    after=[]; size=0
                    if ddl:
                        sql(c,ddl)
                        size=sql(c,"SELECT pg_relation_size('"+index+"')").scalar_one()
                        after=measure(c,query)
                    b=summarize(before); a=summarize(after) if after else None
                    result={'experiment':name,'baseline_ms':b,'candidate_ms':a,'speedup':b/a if a else None,'index_bytes':size if ddl else None,'baseline_plan':' | '.join(nodes(before[0])),'candidate_plan':' | '.join(nodes(after[0])) if after else None,'baseline_rows':before[0]['Plan']['Actual Rows'],'candidate_rows':after[0]['Plan']['Actual Rows'] if after else None}
                    if after and result['baseline_rows']!=result['candidate_rows']: raise RuntimeError('Row count changed')
                    (OUT/(name+'.json')).write_text(json.dumps({'query':query,'temporary_fixture':fixture,'candidate_ddl':ddl,'baseline':before,'candidate':after},indent=2),encoding='utf-8')
                    rows.append(result); print(json.dumps(result),flush=True)
                finally:
                    tx.rollback()
            with (OUT/'summary.csv').open('w',newline='',encoding='utf-8') as f:
                writer=csv.DictWriter(f,fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)
            print('Completed. Candidate indexes and fixture changes rolled back. Results: '+str(OUT))
    finally:
        e.dispose()

if __name__=='__main__': main()

