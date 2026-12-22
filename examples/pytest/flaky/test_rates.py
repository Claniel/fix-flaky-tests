import urllib.request


# region network
def test_exchange_rate_service_answers():
    with urllib.request.urlopen("http://example.com", timeout=10) as answer:
        assert answer.status == 200
# endregion
