# Flaky tests in pytest: before and after

The code comes from
[examples/pytest](https://github.com/Claniel/fix-flaky-tests/tree/main/examples/pytest).
CI proves that the first version of each pair is flaky and the second is not.

## Another test changes the state

Before. The first test changes a module level dictionary for all later tests:

<!-- snippet: examples/pytest/flaky/test_order.py polluter -->
```python
def test_admin_can_raise_the_discount():
    shop.settings["discount"] = 50
    assert shop.price(100) == 50


def test_default_discount():
    assert shop.price(100) == 90
```

After. A fixture in `conftest.py` puts the state back, also when the test fails:

<!-- snippet: examples/pytest/fixed/conftest.py polluter -->
```python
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
```

For a single value `monkeypatch.setitem(shop.settings, "discount", 50)` is
shorter. It also works for attributes (`setattr`) and environment variables
(`setenv`) and undoes the change by itself.

## The test needs another test to run first

Before:

<!-- snippet: examples/pytest/flaky/test_order.py helper -->
```python
def test_register():
    assert shop.register("ana")["name"] == "ana"


def test_new_account_has_no_orders():
    assert shop.accounts["ana"]["orders"] == []
```

After. Every test gets its own account from a fixture:

<!-- snippet: examples/pytest/fixed/test_order.py helper -->
```python
@pytest.fixture
def ana():
    return shop.register("ana")


def test_register(ana):
    assert ana["name"] == "ana"


def test_new_account_has_no_orders(ana):
    assert ana["orders"] == []
```

Fixtures with `scope="module"` or `"session"` are the usual way to share
state by accident. Use them for expensive things that no test changes.

## Random data

Before. Six or more pieces are cheaper, so half of the values break the test:

<!-- snippet: examples/pytest/flaky/test_random.py random -->
```python
def test_total():
    quantity = shop.random_quantity()
    assert shop.total(quantity) == quantity * 10
```

After. Both sides of the limit are tested in every run:

<!-- snippet: examples/pytest/fixed/test_random.py random -->
```python
@pytest.mark.parametrize("quantity, expected", [(1, 10), (5, 50), (6, 54), (10, 90)])
def test_total(quantity, expected):
    assert shop.total(quantity) == expected
```

If you want random data, use Hypothesis. It prints the failing example and
tries it again in the next run.

## Order of a set

Python changes the order of strings in a set with every start of the
interpreter (`PYTHONHASHSEED`). Dictionaries keep their order, sets do not.

<!-- snippet: examples/pytest/flaky/test_labels.py unordered -->
```python
def test_labels():
    assert ", ".join(shop.labels("Shirt new sale")) == "new, sale"
```

<!-- snippet: examples/pytest/fixed/test_labels.py unordered -->
```python
def test_labels():
    assert sorted(shop.labels("Shirt new sale")) == ["new", "sale"]
```

The same is true for `os.listdir()`, `glob.glob()` and SQL without `ORDER BY`:
the order is not promised, so sort it.

## Time zone

Here the test was right and the code was wrong. Before:

<!-- snippet: examples/pytest/flaky/shop.py timezone -->
```python
def receipt_date(timestamp):
    return datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d")
```

After:

<!-- snippet: examples/pytest/fixed/shop.py timezone -->
```python
def receipt_date(timestamp):
    return datetime.fromtimestamp(timestamp, timezone.utc).strftime("%Y-%m-%d")
```

Use `datetime.now(timezone.utc)`. `datetime.utcnow()` is deprecated since Python
3.12 because it returns a time without a zone.

## Calendar date

Before. This fails on one day in four years:

<!-- snippet: examples/pytest/flaky/shop.py date -->
```python
def renewal(day):
    """Same day next year."""
    return day.replace(year=day.year + 1)


def renewal_today():
    return renewal(date.today())
```

<!-- snippet: examples/pytest/flaky/test_dates.py date -->
```python
def test_renewal_is_next_year():
    assert shop.renewal_today().year > 2025
```

After. The date is an argument and the leap day is a normal test case:

<!-- snippet: examples/pytest/fixed/shop.py date -->
```python
def renewal(day):
    """Same day next year. The leap day becomes the first of March."""
    try:
        return day.replace(year=day.year + 1)
    except ValueError:
        return date(day.year + 1, 3, 1)
```

<!-- snippet: examples/pytest/fixed/test_dates.py date -->
```python
@pytest.mark.parametrize("today, expected", [
    (date(2026, 6, 1), date(2027, 6, 1)),
    (date(2028, 2, 29), date(2029, 3, 1)),        # leap day
])
def test_renewal_is_next_year(today, expected):
    assert shop.renewal(today) == expected
```

If you cannot pass the date in, use `time-machine` or `freezegun` to set it.

## Timing

Before. 150 ms are enough on a fast laptop and too short on a busy CI machine:

<!-- snippet: examples/pytest/flaky/test_thumbnail.py timing -->
```python
def test_thumbnail_is_ready():
    thumbnail = shop.Thumbnail()
    time.sleep(0.15)
    assert thumbnail.ready
```

After:

<!-- snippet: examples/pytest/fixed/test_thumbnail.py timing -->
```python
def test_thumbnail_is_ready():
    thumbnail = shop.Thumbnail()
    thumbnail.thread.join(timeout=30)     # returns as soon as the work is done
    assert thumbnail.ready
```

If there is nothing to join, let the code set a `threading.Event` and use
`event.wait(timeout=30)`. For another process or a server, poll with a deadline:

```python
def wait_until(check, timeout=30, pause=0.05):
    deadline = time.monotonic() + timeout
    while not check():
        assert time.monotonic() < deadline, "still not true after %s s" % timeout
        time.sleep(pause)
```

With pytest-asyncio, await the task itself. A created task that nobody awaits
can still run while the next test starts.

## Fixed port and shared file

Before:

<!-- snippet: examples/pytest/flaky/test_shared.py port -->
```python
def test_server_starts():
    server = shop.serve(18765)
    time.sleep(0.4)                       # stands for a few real requests
    assert server.server_port == 18765
    server.server_close()
```

<!-- snippet: examples/pytest/flaky/test_shared.py file -->
```python
def test_export():
    path = os.path.join(tempfile.gettempdir(), "orders-export.csv")
    shop.export_orders(path, range(40))
    with open(path, encoding="utf-8") as fh:
        assert len(fh.readlines()) == 40
    os.remove(path)
```

After:

<!-- snippet: examples/pytest/fixed/test_shared.py port -->
```python
def test_server_starts():
    server = shop.serve(0)                # the system picks a free port
    time.sleep(0.4)
    assert server.server_port > 0
    server.server_close()
```

<!-- snippet: examples/pytest/fixed/test_shared.py file -->
```python
def test_export(tmp_path):                # a new folder for every test
    path = tmp_path / "orders-export.csv"
    shop.export_orders(path, range(40))
    assert len(path.read_text(encoding="utf-8").splitlines()) == 40
```

With pytest-xdist the fixture `worker_id` (`gw0`, `gw1`, ... or `master`) gives
each worker its own database name.

## Network

Before:

<!-- snippet: examples/pytest/flaky/test_rates.py network -->
```python
def test_exchange_rate_service_answers():
    with urllib.request.urlopen("http://example.com", timeout=10) as answer:
        assert answer.status == 200
```

After. A small local server answers instead:

<!-- snippet: examples/pytest/fixed/test_rates.py network -->
```python
@pytest.fixture
def rate_service():
    """A local stand in for the real service."""
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield "http://127.0.0.1:%d" % server.server_port
    server.shutdown()
    server.server_close()


def test_exchange_rate_service_answers(rate_service):
    with urllib.request.urlopen(rate_service, timeout=10) as answer:
        assert answer.status == 200
```
