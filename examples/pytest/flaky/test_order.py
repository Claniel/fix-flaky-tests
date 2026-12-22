import shop


# region polluter
def test_admin_can_raise_the_discount():
    shop.settings["discount"] = 50
    assert shop.price(100) == 50


def test_default_discount():
    assert shop.price(100) == 90
# endregion


# region helper
def test_register():
    assert shop.register("ana")["name"] == "ana"


def test_new_account_has_no_orders():
    assert shop.accounts["ana"]["orders"] == []
# endregion
