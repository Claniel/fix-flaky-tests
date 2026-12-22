import shop


# region random
def test_total():
    quantity = shop.random_quantity()
    assert shop.total(quantity) == quantity * 10
# endregion
