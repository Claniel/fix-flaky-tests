import shop


# region unordered
def test_labels():
    assert sorted(shop.labels("Shirt new sale")) == ["new", "sale"]
# endregion
