import pytest

import shop


# region polluter
@pytest.fixture(autouse=True)
def fresh_shop():
    """Every test starts with the same settings, whatever ran before."""
    settings = dict(shop.settings)
    accounts = dict(shop.accounts)
    yield
    shop.settings.clear()
    shop.settings.update(settings)
    shop.accounts.clear()
    shop.accounts.update(accounts)
# endregion
