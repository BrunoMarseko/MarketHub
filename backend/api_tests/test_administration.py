import pytest
from pydantic import ValidationError
from app.administration import Status, Assignment, Reason
@pytest.mark.parametrize('body',[{'status':'disabled','reason':'test'},{'status':'active','reason':' '},{'status':'active','reason':'test','actor':1}])
def test_invalid_status(body):
    with pytest.raises(ValidationError): Status(**body)
def test_invalid_role():
    with pytest.raises(ValidationError): Assignment(role='root',reason='test')
def test_reason():
    assert Reason(reason=' test ').reason=='test'
