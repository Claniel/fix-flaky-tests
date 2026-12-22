import pytest

import shop


# region random
@pytest.mark.parametrize("quantity, expected", [(1, 10), (5, 50), (6, 54), (10, 90)])
def test_total(quantity, expected):
    assert shop.total(quantity) == expected
# endregion
