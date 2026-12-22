"""Tests that look suspicious but are fine. The scripts must leave them alone."""
import random
import socket
import tempfile
import time
from datetime import date
from pathlib import Path

import shop


def test_uses_random_data_but_any_value_is_fine():
    quantity = random.randint(1, 5)
    assert shop.total(quantity) == quantity * 10


def test_compares_a_set_as_a_set():
    assert shop.labels("Shirt new sale") == {"sale", "new"}


def test_uses_utc():
    assert shop.receipt_date_utc(1780356600) == "2026-06-01"


def test_fixed_date():
    assert shop.renewal(date(2026, 3, 1)) == date(2027, 3, 1)


def test_waits_for_the_thread():
    thumbnail = shop.Thumbnail()
    thumbnail.thread.join()
    assert thumbnail.ready


def test_sleep_that_proves_nothing_happens():
    start = time.monotonic()
    time.sleep(0.02)
    assert time.monotonic() - start >= 0.02


def test_free_port_and_loopback():
    server = shop.serve(0)
    with socket.create_connection(server.server_address, timeout=10):
        pass
    server.shutdown()
    server.server_close()


def test_temporary_folder(tmp_path):
    shop.export_orders(tmp_path / "orders.csv", range(3))
    assert len((tmp_path / "orders.csv").read_text().splitlines()) == 3


def test_random_file_name():
    path = Path(tempfile.gettempdir(), "orders-%d.csv" % random.getrandbits(60))
    shop.export_orders(path, range(40))
    assert len(path.read_text().splitlines()) == 40
    path.unlink()
