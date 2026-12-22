import shop


# region timezone
def test_receipt_date():
    late_evening = 1780356600             # 2026-06-01 23:30 UTC
    assert shop.receipt_date(late_evening) == "2026-06-01"
# endregion


# region date
def test_renewal_is_next_year():
    assert shop.renewal_today().year > 2025
# endregion
