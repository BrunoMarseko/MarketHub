from pathlib import Path
p=Path(__file__).resolve().parent/'backend/app/main.py'
s=p.read_text(encoding='utf-8-sig')
a='from app.authorization import router as authorization_router'
b='    app.include_router(authorization_router)'
if 'from app.cart_api import router as cart_router' in s:
    if '    app.include_router(cart_router)' not in s: raise SystemExit('Partial installation; inspect main.py')
    print('Cart router already installed')
else:
    if s.count(a)!=1 or s.count(b)!=1: raise SystemExit('Unexpected main.py; no changes written')
    p.write_text(s.replace(a,a+'\nfrom app.cart_api import router as cart_router').replace(b,b+'\n    app.include_router(cart_router)'),encoding='utf-8')
    print('Cart router installed')
