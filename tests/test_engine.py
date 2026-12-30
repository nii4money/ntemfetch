"""Run: python -m pytest tests -q   (or python tests/test_engine.py)"""
import hashlib
import os
import re
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))
from ntemfetch.engine import DownloadEngine, DownloadTask, Status, category_for, sanitize_filename

DATA = os.urandom(3 * 1024 * 1024 + 12345)


class RangeHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, head=False):
        range_header = self.headers.get("Range", "")
        m = re.match(r"bytes=(\d+)-(\d*)", range_header)
        if m:
            start = int(m.group(1))
            end = int(m.group(2)) if m.group(2) else len(DATA) - 1
            body = DATA[start:end + 1]
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{end}/{len(DATA)}")
        else:
            body = DATA
            self.send_response(200)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Disposition", 'attachment; filename="test file.bin"')
        self.end_headers()
        if not head:
            self.wfile.write(body)

    def do_HEAD(self):
        self._send(head=True)

    def do_GET(self):
        self._send()


def serve():
    server = ThreadingHTTPServer(("127.0.0.1", 0), RangeHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}/file.bin"


def test_helpers():
    assert sanitize_filename('a/b:c?.mp4') == "a_b_c_.mp4"
    assert category_for("movie.MP4") == "Videos"
    assert category_for("notes.pdf") == "Documents"
    assert category_for("thing.xyz") == "Other"


def test_segmented_download_and_hash(tmp_path=None):
    import tempfile
    server, url = serve()
    out = Path(tmp_path or tempfile.mkdtemp())
    task = DownloadTask(url=url, dest_dir=out, connections=4,
                        sha256=hashlib.sha256(DATA).hexdigest())
    DownloadEngine().run(task)
    server.shutdown()
    assert task.status is Status.COMPLETED, task.error
    assert task.final_path.read_bytes() == DATA
    assert task.final_path.parent.name == "Other"  # .bin category


def test_pause_then_resume(tmp_path=None):
    import tempfile, time
    server, url = serve()
    out = Path(tmp_path or tempfile.mkdtemp())
    task = DownloadTask(url=url, dest_dir=out, connections=4, speed_limit_kbps=300)
    thread = threading.Thread(target=lambda: DownloadEngine().run(task))
    thread.start()
    time.sleep(0.8)
    task.pause()
    thread.join(timeout=10)
    assert task.status is Status.PAUSED, task.status
    assert 0 < task.downloaded_bytes < len(DATA)
    task.speed_limit_kbps = 0
    DownloadEngine().run(task)  # same task object resumes from part files
    server.shutdown()
    assert task.status is Status.COMPLETED, task.error
    assert task.final_path.read_bytes() == DATA


if __name__ == "__main__":
    test_helpers()
    test_segmented_download_and_hash()
    test_pause_then_resume()
    print("All tests passed.")
