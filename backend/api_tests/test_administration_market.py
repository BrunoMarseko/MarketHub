import pytest
from pydantic import ValidationError
from app.administration_market import router, Store, Product, CouponPatch, Rate

def test_routes():
    assert len(router.routes)==15

@pytest.mark.parametrize('model,data',[(Store,{'approval_status':'pending'}),(Product,{'status':'active'}),(CouponPatch,{'is_active':True,'discount_value':5}),(Rate,{'source_currency':'bad'})])
def test_invalid(model,data):
    with pytest.raises(ValidationError): model(reason='test',**data)
