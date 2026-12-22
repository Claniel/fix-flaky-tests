import pytest

import shop


def test_admin_can_raise_the_discount():
    shop.settings["discount"] = 50
    assert shop.price(100) == 50


def test_default_discount():
    assert shop.price(100) == 90


# region helper
@pytest.fixture
def ana():
    return shop.register("ana")


def test_register(ana):
    assert ana["name"] == "ana"


def test_new_account_has_no_orders(ana):
    assert ana["orders"] == []
# endregion
