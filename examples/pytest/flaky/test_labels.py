import shop


# region unordered
def test_labels():
    assert ", ".join(shop.labels("Shirt new sale")) == "new, sale"
# endregion
