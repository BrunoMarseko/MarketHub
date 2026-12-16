from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from app.authorization import admin, business_engine, rows, one_owned

router = APIRouter(prefix='/api/v1/admin', tags=['Administration'])
Role = Literal['admin','customer','seller','logistics']
FIELDS = 'u.user_id,u.email,u.full_name,u.status,u.created_at, ARRAY(SELECT r.role_name FROM public.user_roles ur JOIN public.roles r USING(role_id) WHERE ur.user_id=u.user_id ORDER BY r.role_name) AS roles'
class Reason(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    reason: str = Field(min_length=1,max_length=500)
class Status(Reason):
    status: Literal['active','suspended']
class Assignment(Reason):
    role: Role

def mutate(engine, actor, target, operation, value, reason):
    try:
        with engine.begin() as c:
            return c.execute(text('SELECT public.mh_admin_account(:a,:t,:o,:v,:r)'),dict(a=actor,t=target,o=operation,v=value,r=reason)).scalar_one()
    except DBAPIError as exc:
        code=getattr(exc.orig,'sqlstate',None)
        if code in ('42501','P0002','23514'):
            raise HTTPException({'42501':403,'P0002':404,'23514':409}[code], 'Administrative operation rejected') from None
        raise

@router.get('/users')
def users(limit:int=Query(20,ge=1,le=100),offset:int=Query(0,ge=0,le=100000),search:str=Query('',max_length=254),user=Depends(admin),engine=Depends(business_engine)):
    from app.administration_market import call
    return dict(items=call(engine,user['user_id'],'users',data={'search':search},limit=limit,offset=offset),limit=limit,offset=offset)

@router.get('/users/{user_id}')
def detail(user_id:int=Path(gt=0,le=9223372036854775807),user=Depends(admin),engine=Depends(business_engine)):
    from app.administration_market import call
    items=call(engine,user['user_id'],'users',user_id)
    if not items: raise HTTPException(404,'Account missing')
    return items[0]

@router.patch('/users/{user_id}/status')
def status(body:Status,user_id:int=Path(gt=0,le=9223372036854775807),user=Depends(admin),engine=Depends(business_engine)):
    return mutate(engine,user['user_id'],user_id,'status',body.status,body.reason)

@router.post('/users/{user_id}/roles')
def assign(body:Assignment,user_id:int=Path(gt=0,le=9223372036854775807),user=Depends(admin),engine=Depends(business_engine)):
    return mutate(engine,user['user_id'],user_id,'assign',body.role,body.reason)

@router.delete('/users/{user_id}/roles/{role}')
def revoke(role:Role,body:Reason,user_id:int=Path(gt=0,le=9223372036854775807),user=Depends(admin),engine=Depends(business_engine)):
    return mutate(engine,user['user_id'],user_id,'revoke',role,body.reason)
