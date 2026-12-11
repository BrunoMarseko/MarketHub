from fastapi.testclient import TestClient
from app.main import create_app

class Result:
    def __init__(self, sql): self.sql=sql
    def one(self): return ('markethub_app', False)
    def mappings(self): return self
    def __iter__(self): return iter([{'ready':1}] if 'SELECT 1' in self.sql else [])
class Engine:
    def connect(self): return self
    def __enter__(self): return self
    def __exit__(self,*args): pass
    def execute(self,statement,params=None): return Result(str(statement))
    def dispose(self): pass

def test_health():
    with TestClient(create_app(Engine)) as c:
        assert c.get('/health').json()=={'status':'ok'}
        assert c.get('/health/ready').json()=={'status':'ready'}

def test_categories():
    with TestClient(create_app(Engine)) as c:
        assert c.get('/api/v1/categories').json()==[]

def test_product_pagination():
    with TestClient(create_app(Engine)) as c:
        assert c.get('/api/v1/products?limit=5&offset=2').json()=={'items':[],'limit':5,'offset':2}
        assert c.get('/api/v1/products?limit=101').status_code==422
        assert c.get('/api/v1/products?category_id=0').status_code==422
