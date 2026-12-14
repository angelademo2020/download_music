"""Simple local web UI for downloading music as M4A with download_music.py."""

from __future__ import annotations

import argparse
import html
import json
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import download_music

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765

# new add line
def render_html(dest_dir: Path) -> str:
    """Render the single-page HTML form."""
    escaped_dest = html.escape(str(dest_dir))
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Music Downloader</title>
  <style>
    :root {{
      color-scheme: light dark;
      --bg: #f5f5f7;
      --card: #ffffff;
      --text: #1d1d1f;
      --muted: #6e6e73;
      --border: #d2d2d7;
      --accent: #fa243c;
      --accent-hover: #e01b32;
      --log-bg: #111215;
      --log-text: #e5e7eb;
    }}
    @media (prefers-color-scheme: dark) {{
      :root {{
        --bg: #141416;
        --card: #1e1e22;
        --text: #f5f5f7;
        --muted: #a1a1a6;
        --border: #38383d;
        --log-bg: #0c0c0e;
      }}
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      min-height: 100vh;
      display: grid;
      place-items: center;
      padding: 24px;
      background: var(--bg);
      color: var(--text);
      font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", "Segoe UI", sans-serif;
    }}
    .card {{
      width: 100%;
      max-width: 680px;
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 16px;
      padding: 28px;
      box-shadow: 0 12px 32px rgba(0, 0, 0, 0.08);
    }}
    h1 {{
      margin: 0 0 6px;
      font-size: 22px;
      font-weight: 650;
    }}
    .subtitle {{
      margin: 0 0 20px;
      font-size: 13px;
      color: var(--muted);
      word-break: break-all;
    }}
    form {{
      display: flex;
      gap: 10px;
    }}
    input[type="url"] {{
      flex: 1;
      padding: 11px 14px;
      font-size: 15px;
      border-radius: 10px;
      border: 1px solid var(--border);
      background: transparent;
      color: var(--text);
      outline: none;
    }}
    input[type="url"]:focus {{
      border-color: var(--accent);
      box-shadow: 0 0 0 3px rgba(250, 36, 60, 0.18);
    }}
    button {{
      padding: 11px 20px;
      font-size: 15px;
      font-weight: 600;
      border: none;
      border-radius: 10px;
      background: var(--accent);
      color: #fff;
      cursor: pointer;
      white-space: nowrap;
    }}
    button:hover:not(:disabled) {{ background: var(--accent-hover); }}
    button:disabled {{ opacity: 0.55; cursor: not-allowed; }}
    .status-row {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      margin: 18px 0 8px;
      font-size: 13px;
      color: var(--muted);
    }}
    .badge {{
      padding: 3px 10px;
      border-radius: 999px;
      font-weight: 600;
      font-size: 12px;
      border: 1px solid var(--border);
    }}
    .badge.running {{ color: #d97706; border-color: #d97706; }}
    .badge.ok {{ color: #16a34a; border-color: #16a34a; }}
    .badge.err {{ color: #dc2626; border-color: #dc2626; }}
    pre {{
      margin: 0;
      padding: 14px;
      height: 280px;
      overflow: auto;
      border-radius: 10px;
      background: var(--log-bg);
      color: var(--log-text);
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 12px;
      line-height: 1.45;
      white-space: pre-wrap;
      word-break: break-word;
    }}
  </style>
</head>
<body>
  <main class="card">
    <h1>Music Downloader</h1>
    <p class="subtitle">Downloads M4A with tags &amp; 1:1 cover art, then moves to: <code>{escaped_dest}</code></p>
    <form id="download-form">
      <input
        id="url-input"
        type="url"
        placeholder="Paste YouTube or YouTube Music URL..."
        autocomplete="off"
        required
        autofocus
      />
      <button id="submit-btn" type="submit">Download</button>
    </form>
    <div class="status-row">
      <span>Output log</span>
      <span id="status-badge" class="badge">Idle</span>
    </div>
    <pre id="log-box">Ready. Paste a URL above and click Download.</pre>
  </main>

  <script>
    const form = document.getElementById("download-form");
    const input = document.getElementById("url-input");
    const btn = document.getElementById("submit-btn");
    const badge = document.getElementById("status-badge");
    const logBox = document.getElementById("log-box");
    let pollTimer = null;

    function setBadge(text, cls) {{
      badge.textContent = text;
      badge.className = cls ? "badge " + cls : "badge";
    }}

    function renderState(data) {{
      if (data.logs && data.logs.length > 0) {{
        logBox.textContent = data.logs.join("\\n");
        logBox.scrollTop = logBox.scrollHeight;
      }}
      if (data.running) {{
        btn.disabled = true;
        input.disabled = true;
        setBadge("Downloading...", "running");
      }} else {{
        btn.disabled = false;
        input.disabled = false;
        if (data.returncode === 0) {{
          setBadge("Completed", "ok");
        }} else if (data.returncode !== null) {{
          setBadge("Failed (code " + data.returncode + ")", "err");
        }} else {{
          setBadge("Idle", "");
        }}
        if (pollTimer) {{
          clearInterval(pollTimer);
          pollTimer = null;
        }}
      }}
    }}

    async function fetchStatus() {{
      try {{
        const res = await fetch("/api/status");
        if (!res.ok) return;
        const data = await res.json();
        renderState(data);
      }} catch (_) {{}}
    }}

    form.addEventListener("submit", async (e) => {{
      e.preventDefault();
      const url = input.value.trim();
      if (!url) return;

      btn.disabled = true;
      setBadge("Starting...", "running");
      logBox.textContent = "Starting download...";

      try {{
        const res = await fetch("/api/download", {{
          method: "POST",
          headers: {{ "Content-Type": "application/json" }},
          body: JSON.stringify({{ url }}),
        }});
        const payload = await res.json();
        if (!res.ok) {{
          btn.disabled = false;
          setBadge("Error", "err");
          logBox.textContent = payload.error || "Request failed.";
          return;
        }}
        await fetchStatus();
        if (!pollTimer) {{
          pollTimer = setInterval(fetchStatus, 400);
        }}
      }} catch (err) {{
        btn.disabled = false;
        setBadge("Error", "err");
        logBox.textContent = "Network error: " + err;
      }}
    }});

    fetchStatus();
  </script>
</body>
</html>
"""


class DownloadManager:
    """Thread-safe state container for background downloads."""

    def __init__(self, output_dir: Path | None = None, dest_dir: Path = download_music.MUSIC_AUTO_ADD_DIR) -> None:
        self._lock = threading.Lock()
        self._output_dir = output_dir or Path.cwd()
        self._dest_dir = dest_dir
        self._running = False
        self._returncode: int | None = None
        self._url = ""
        self._logs: list[str] = []

    def status(self) -> dict[str, Any]:
        """Return a snapshot of the current download job state."""
        with self._lock:
            return {
                "running": self._running,
                "returncode": self._returncode,
                "url": self._url,
                "logs": list(self._logs),
            }

    def start(self, url: str) -> tuple[bool, str, HTTPStatus]:
        """Validate url and start a background download if idle."""
        cleaned = url.strip()
        if not download_music.is_valid_http_url(cleaned):
            return False, "Please enter a valid http:// or https:// URL.", HTTPStatus.BAD_REQUEST

        with self._lock:
            if self._running:
                return False, "A download is already in progress.", HTTPStatus.CONFLICT
            self._running = True
            self._returncode = None
            self._url = cleaned
            self._logs = []

        thread = threading.Thread(target=self._run, args=(cleaned,), daemon=True)
        thread.start()
        return True, "Download started.", HTTPStatus.ACCEPTED

    def _append_log(self, line: str) -> None:
        with self._lock:
            self._logs.append(line)

    def _run(self, url: str) -> None:
        rc = 1
        try:
            rc = download_music.download_and_move(
                url,
                output_dir=self._output_dir,
                dest_dir=self._dest_dir,
                on_output=self._append_log,
            )
        except Exception as exc:  # pragma: no cover - defensive guard for worker thread
            self._append_log(f"Unexpected error: {exc}")
            rc = 1
        finally:
            with self._lock:
                self._returncode = rc
                self._running = False


def make_handler(manager: DownloadManager, html_body: bytes) -> type[BaseHTTPRequestHandler]:
    """Create an HTTP handler bound to the given DownloadManager."""

    class Handler(BaseHTTPRequestHandler):
        def _send_json(self, status: HTTPStatus, payload: dict[str, Any]) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            if self.path == "/":
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html_body)))
                self.end_headers()
                self.wfile.write(html_body)
                return

            if self.path == "/api/status":
                self._send_json(HTTPStatus.OK, manager.status())
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

        def do_POST(self) -> None:
            if self.path != "/api/download":
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
                return

            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid Content-Length"})
                return

            raw = self.rfile.read(length)
            try:
                data = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid JSON body"})
                return

            url = data.get("url")
            if not isinstance(url, str):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Missing 'url' field"})
                return

            ok, message, status = manager.start(url)
            self._send_json(status, {"ok": ok, "message": message} if ok else {"error": message})

        def log_message(self, format: str, *args: Any) -> None:
            """Silence default stderr access logs."""

    return Handler


def create_server(
    manager: DownloadManager,
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
) -> ThreadingHTTPServer:
    """Create a ThreadingHTTPServer, falling back to an ephemeral port if port is busy."""
    html_body = render_html(download_music.MUSIC_AUTO_ADD_DIR).encode("utf-8")
    handler_cls = make_handler(manager, html_body)
    try:
        return ThreadingHTTPServer((host, port), handler_cls)
    except OSError:
        return ThreadingHTTPServer((host, 0), handler_cls)


def main(argv: list[str] | None = None) -> int:
    """Start the local web UI server and open it in the browser."""
    parser = argparse.ArgumentParser(description="Local web UI for download_music.py")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="Preferred port")
    parser.add_argument("--no-browser", action="store_true", help="Do not auto-open browser")
    args = parser.parse_args(argv)

    manager = DownloadManager(output_dir=Path.cwd(), dest_dir=download_music.MUSIC_AUTO_ADD_DIR)
    server = create_server(manager, port=args.port)
    actual_port = server.server_address[1]
    ui_url = f"http://{DEFAULT_HOST}:{actual_port}"
    print(f"Music Downloader UI running at {ui_url} (Ctrl+C to stop)", flush=True)

    if not args.no_browser:
        webbrowser.open(ui_url)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping server.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
