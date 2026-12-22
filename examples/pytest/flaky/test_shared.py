import os
import tempfile
import time

import shop


# region port
def test_server_starts():
    server = shop.serve(18765)
    time.sleep(0.4)                       # stands for a few real requests
    assert server.server_port == 18765
    server.server_close()
# endregion


# region file
def test_export():
    path = os.path.join(tempfile.gettempdir(), "orders-export.csv")
    shop.export_orders(path, range(40))
    with open(path, encoding="utf-8") as fh:
        assert len(fh.readlines()) == 40
    os.remove(path)
# endregion
