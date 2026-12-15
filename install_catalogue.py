from pathlib import Path
p=Path(__file__).resolve().parent/'backend/app/main.py'
s=p.read_text(encoding='utf-8-sig')
if 'app.include_router(catalogue_router)' in s:
    print('Already installed'); raise SystemExit(0)
a='from app.authorization import router as authorization_router'
b='    app.include_router(authorization_router)'
c="    @app.get('/api/v1/products')\n"
d='    return app\n'
assert all(s.count(x)==1 for x in (a,b,c,d)), 'Unexpected main.py structure; no changes written'
start=s.index(c); end=s.index(d,start)
s=s[:start]+s[end:]
s=s.replace(a,a+'\nfrom app.catalogue import router as catalogue_router').replace(b,b+'\n    app.include_router(catalogue_router)')
p.write_text(s,encoding='utf-8',newline='\n')
print('Catalogue router installed; previous products route replaced.')
