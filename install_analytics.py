from pathlib import Path
p=Path(__file__).resolve().parent/'backend/app/main.py'
s=p.read_text(encoding='utf-8-sig')
a='from app.fulfillment_api import router as fulfillment_router'
b='    app.include_router(fulfillment_router)'
x='from app.analytics import router as analytics_router'
y='    app.include_router(analytics_router)'
if x in s and y in s: print('Analytics router already installed')
elif x in s or y in s or s.count(a)!=1 or s.count(b)!=1: raise SystemExit('Unexpected main.py; no changes written')
else:
    p.write_text(s.replace(a,a+'\n'+x).replace(b,b+'\n'+y),encoding='utf-8')
    print('Analytics router installed')
