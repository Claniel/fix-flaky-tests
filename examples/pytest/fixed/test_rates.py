import http.server
import threading
import urllib.request

import pytest


# region network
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
# endregion
