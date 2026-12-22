from datetime import date

import pytest

import shop


# region timezone
def test_receipt_date():
    late_evening = 1780356600             # 2026-06-01 23:30 UTC
    assert shop.receipt_date(late_evening) == "2026-06-01"
# endregion


# region date
@pytest.mark.parametrize("today, expected", [
    (date(2026, 6, 1), date(2027, 6, 1)),
    (date(2028, 2, 29), date(2029, 3, 1)),        # leap day
])
def test_renewal_is_next_year(today, expected):
    assert shop.renewal(today) == expected
# endregion
