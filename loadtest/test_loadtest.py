import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import loadtest  # noqa: E402


@pytest.fixture
def server():
    """Answers one request at a time, 50 ms each: it cannot do more than 20 a second."""
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["content-length"])))
            assert body["question"] in loadtest.QUESTIONS
            with lock:
                time.sleep(0.05)
            self.send_response(200)
            self.send_header("content-length", "0")
            self.end_headers()

        def log_message(self, *args):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


def test_it_finds_the_limit_and_stops_there(server):
    rows = loadtest.run(server, [5, 60, 100], seconds=1.5)
    assert [r["rps"] for r in rows] == [5, 60]
    assert [r["met"] for r in rows] == [True, False]
    assert rows[1]["answered_rps"] < 25           # the queue is reported, not hidden
    assert "**5 requests/s**" in loadtest.markdown(rows)


def test_failures_count_against_the_target():
    with loadtest.ThreadPoolExecutor(4) as pool:
        row = loadtest.step(pool, "127.0.0.1", 9, rps=5, seconds=1)
    assert row["failed"] == 5 and not row["met"]


def test_a_server_that_is_not_ready_is_an_error_and_not_a_result():
    with pytest.raises(SystemExit, match="not answering"):
        loadtest.run("http://127.0.0.1:9", [5], seconds=1, wait_s=0)


def test_percentile():
    values = [float(v) for v in range(1, 101)]
    assert [loadtest.percentile(values, q) for q in (0.5, 0.95, 0.99)] == [50, 95, 99]
    assert loadtest.percentile([7.0], 0.99) == 7
