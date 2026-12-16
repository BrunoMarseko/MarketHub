from pathlib import Path
root=Path(__file__).resolve().parent
p=root/'backend/app/main.py'; a=root/'backend/app/administration.py'
s=p.read_text(encoding='utf-8'); t=a.read_text(encoding='utf-8')
anchor='from app.administration import router as administration_router'; include='    app.include_router(administration_router)'
assert s.count(anchor)==s.count(include)==1
if 'from app.administration_market import router as administration_market_router' not in s:
    s=s.replace(anchor,anchor+'\nfrom app.administration_market import router as administration_market_router').replace(include,include+'\n    app.include_router(administration_market_router)')
start=t.index('@router.get(\'/users\')'); end=t.index('@router.patch(\'/users/{user_id}/status\')')
t=t[:start]+'''@router.get('/users')
def users(limit:int=Query(20,ge=1,le=100),offset:int=Query(0,ge=0,le=100000),search:str=Query('',max_length=254),user=Depends(admin),engine=Depends(business_engine)):
    from app.administration_market import call
    return dict(items=call(engine,user['user_id'],'users',data={'search':search},limit=limit,offset=offset),limit=limit,offset=offset)

@router.get('/users/{user_id}')
def detail(user_id:int=Path(gt=0,le=9223372036854775807),user=Depends(admin),engine=Depends(business_engine)):
    from app.administration_market import call
    items=call(engine,user['user_id'],'users',user_id)
    if not items: raise HTTPException(404,'Account missing')
    return items[0]

'''+t[end:]
compile(s,str(p),'exec'); compile(t,str(a),'exec'); p.write_text(s,encoding='utf-8'); a.write_text(t,encoding='utf-8')
