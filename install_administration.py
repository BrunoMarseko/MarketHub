from pathlib import Path
p=Path(__file__).resolve().parent/'backend/app/main.py'
s=p.read_text(encoding='utf-8')
a='from app.analytics import router as analytics_router'; b='    app.include_router(analytics_router)'
if 'from app.administration import router as administration_router' not in s:
    assert s.count(a)==s.count(b)==1, 'Unexpected main.py; no changes made'
    p.write_text(s.replace(a,a+'\nfrom app.administration import router as administration_router').replace(b,b+'\n    app.include_router(administration_router)'),encoding='utf-8')
