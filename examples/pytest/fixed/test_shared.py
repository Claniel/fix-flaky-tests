import time

import shop


# region port
def test_server_starts():
    server = shop.serve(0)                # the system picks a free port
    time.sleep(0.4)
    assert server.server_port > 0
    server.server_close()
# endregion


# region file
def test_export(tmp_path):                # a new folder for every test
    path = tmp_path / "orders-export.csv"
    shop.export_orders(path, range(40))
    assert len(path.read_text(encoding="utf-8").splitlines()) == 40
# endregion
