"""Local web server for the human annotation tool (standard library only; binds to 127.0.0.1).

    uv run python -m human_annotation.server --data-root <package folder>

Then open the printed address in a browser. No GPU, API key, cloud service or database is used.
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import socket
import sys
import threading
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from human_annotation import GUIDELINE_VERSION, __version__
from human_annotation.store import DATASET_LABELS, Store, StoreError
from human_annotation.validation import ARGUMENT_FLAGS, ARTICLE_FLAGS, validate_work

STATIC = Path(__file__).resolve().parent / "static"
MAX_BODY = 20 * 1024 * 1024


def make_handler(store: Store) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = f"SE363HumanAnnotation/{__version__}"

        def log_message(self, fmt: str, *args: Any) -> None:  # keep the console quiet
            return

        def _send(self, status: int, body: bytes, content_type: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj: Any, status: int = 200) -> None:
            self._send(
                status, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8"
            )

        def _body(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                raise StoreError("Dữ liệu quá lớn.", 413)
            data = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(data, dict):
                raise StoreError("Dữ liệu không hợp lệ.")
            return data

        def _guard_origin(self) -> None:
            origin = self.headers.get("Origin")
            host = self.headers.get("Host", "")
            if origin and urlparse(origin).netloc != host:
                raise StoreError("Yêu cầu từ trang khác bị từ chối.", 403)

        def do_GET(self) -> None:  # noqa: N802
            self._dispatch("GET")

        def do_POST(self) -> None:  # noqa: N802
            self._dispatch("POST")

        def do_PUT(self) -> None:  # noqa: N802
            self._dispatch("PUT")

        def _dispatch(self, method: str) -> None:
            url = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(url.query).items()}
            try:
                if method != "GET":
                    self._guard_origin()
                if url.path.startswith("/api/"):
                    self._api(method, url.path[5:], q)
                elif method == "GET":
                    self._static(url.path)
                else:
                    raise StoreError("Không hỗ trợ.", 405)
            except StoreError as exc:
                self._json({"error": str(exc)}, exc.status)
            except (json.JSONDecodeError, KeyError, TypeError, ValueError, AttributeError) as exc:
                self._json({"error": f"Dữ liệu không hợp lệ: {exc}"}, 400)
            except Exception:  # pragma: no cover - last resort, keep the server alive
                traceback.print_exc()
                self._json({"error": "Lỗi nội bộ của công cụ (xem cửa sổ dòng lệnh)."}, 500)

        def _static(self, path: str) -> None:
            name = "index.html" if path in ("/", "") else path.lstrip("/")
            target = (STATIC / name).resolve()
            if STATIC.resolve() not in target.parents or not target.is_file():
                self._send(404, b"not found", "text/plain")
                return
            ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype in ("application/javascript",):
                ctype += "; charset=utf-8"
            self._send(200, target.read_bytes(), ctype)

        def _api(self, method: str, route: str, q: dict[str, str]) -> None:
            if method == "GET" and route == "config":
                self._json(
                    {
                        "tool_version": __version__,
                        "annotator": store.locked_annotator(),
                        "allow_switch": store.allow_switch,
                        "session_id": store.session_id,
                        "datasets": [
                            {"name": n, "label": DATASET_LABELS[n], "articles": len(store.order[n])}
                            for n in ("pilot", "main", "demo")
                            if n in store.order
                        ],
                        "dataset_version": store.manifest.get("dataset_version"),
                        "guideline_version": GUIDELINE_VERSION,
                        "guideline_sha256": store.guideline_sha256,
                        "article_flags": list(ARTICLE_FLAGS),
                        "argument_flags": list(ARGUMENT_FLAGS),
                        "data_root": str(store.root),
                    }
                )
            elif method == "POST" and route == "annotator":
                self._json({"annotator": store.set_annotator(self._body().get("annotator_id", "").strip())})
            elif method == "GET" and route == "guideline":
                text = (
                    store.guideline_path.read_text(encoding="utf-8") if store.guideline_path.exists() else ""
                )
                self._json({"markdown": text, "sha256": store.guideline_sha256})
            elif method == "GET" and route == "articles":
                self._json({"articles": store.listing(q["annotator"], q["dataset"])})
            elif method == "GET" and route == "article":
                article = store.article(q["dataset"], q["id"])
                work = store.load(q["annotator"], q["dataset"], q["id"])
                self._json({"article": article, "work": work, "validation": validate_work(work, article)})
            elif method == "PUT" and route == "work":
                body = self._body()
                work = store.save(q["annotator"], q["dataset"], q["id"], body)
                self._json(
                    {"work": work, "validation": validate_work(work, store.article(q["dataset"], q["id"]))}
                )
            elif method == "POST" and route == "status":
                work, result = store.set_status(
                    q["annotator"], q["dataset"], q["id"], self._body().get("status", "")
                )
                self._json({"work": work, "validation": result})
            elif method == "POST" and route == "export":
                self._json(store.export(q["annotator"], q["dataset"]))
            elif method == "POST" and route == "backup":
                store._check_annotator(q["annotator"])
                self._json({"path": str(store.backup(q["annotator"], q["dataset"]))})
            else:
                raise StoreError("Không tìm thấy API.", 404)

    return Handler


def free_port(preferred: int) -> int:
    for port in range(preferred, preferred + 50):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    raise SystemExit("Không tìm được cổng trống (8765-8814).")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="SE363 human annotation tool (local).")
    parser.add_argument(
        "--data-root",
        type=Path,
        required=True,
        help="folder containing datasets/, annotations/ and ANNOTATION_GUIDELINES_v0.5_vi.md",
    )
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument(
        "--allow-annotator-switch",
        action="store_true",
        help="testing only: let one copy hold several annotator folders",
    )
    args = parser.parse_args(argv)
    store = Store(args.data_root, allow_annotator_switch=args.allow_annotator_switch)
    if not store.order:
        print(f"Không tìm thấy dataset trong {store.root / 'datasets'}.", file=sys.stderr)
        return 2
    port = free_port(args.port)
    httpd = ThreadingHTTPServer(("127.0.0.1", port), make_handler(store))
    url = f"http://127.0.0.1:{port}/"
    print(f"SE363 Human Annotation Tool {__version__}")
    print(f"Dữ liệu: {store.root}")
    print(f"Mở trình duyệt tại: {url}")
    print("Nhấn Ctrl+C để dừng. Mọi thay đổi đã được lưu tự động.")
    if not args.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nĐã dừng.")
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
