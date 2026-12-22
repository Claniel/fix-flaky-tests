"""A tiny shop, just enough code to have something to test."""
import csv
import http.server
import random
import threading
import time
from datetime import date, datetime, timezone

settings = {"discount": 10}
accounts = {}


def price(amount):
    return amount * (100 - settings["discount"]) // 100


def register(name):
    accounts[name] = {"name": name, "orders": []}
    return accounts[name]


def total(quantity, unit_price=10):
    """Six or more pieces get ten percent off."""
    amount = quantity * unit_price
    return amount * 90 // 100 if quantity >= 6 else amount


def random_quantity():
    return random.randint(1, 10)


def labels(product):
    return {word for word in product.split() if word.islower()}


# region timezone
def receipt_date(timestamp):
    return datetime.fromtimestamp(timestamp, timezone.utc).strftime("%Y-%m-%d")
# endregion


def receipt_date_utc(timestamp):
    return datetime.fromtimestamp(timestamp, timezone.utc).strftime("%Y-%m-%d")


# region date
def renewal(day):
    """Same day next year. The leap day becomes the first of March."""
    try:
        return day.replace(year=day.year + 1)
    except ValueError:
        return date(day.year + 1, 3, 1)
# endregion


class Thumbnail:
    """Makes a picture in a background thread. Needs about 60 ms of CPU time."""

    def __init__(self):
        self.ready = False
        self.thread = threading.Thread(target=self._work)
        self.thread.start()

    def _work(self):
        start = time.thread_time()
        while time.thread_time() - start < 0.06:
            pass
        self.ready = True


def export_orders(path, orders):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        for order in orders:
            writer.writerow([order])
            fh.flush()
            time.sleep(0.01)


def serve(port):
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), http.server.SimpleHTTPRequestHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
