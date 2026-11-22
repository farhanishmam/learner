"""`uv run harness projects` — Learner Projects, the research project board, at http://127.0.0.1:8768/ (localhost only, no auth; any other --host needs --allow-remote).

  /                 static/index.html (the app; /?demo=1 plays static/demo.json in memory, no server writes)
  /static/...       harness/projects/static/   the app's own front end
  /assets/...       harness/assets/            style.css, app.js, fonts — shared with the other two apps

  GET  /api/health                         {ok, app: "learner-projects", urls: {research, general, projects}, data}
  GET  /api/board                          {board}        the file minus the trash, plus trash_count
  POST /api/projects            {name, venue?, links?, team?, events?, start?}        -> 201 {board, id}
  POST /api/projects/order      {ids}                      every project id, in the new order    -> {board}
  POST /api/projects/<pid>      {name?, venue?, links?, team?, events?, start?, archived?}    -> {board}   (a patch; team and events replaced whole)
  POST /api/projects/<pid>/delete                          -> {board, trash_id}
  POST /api/projects/<pid>/tasks {text, assignee?, due?, note?, index?}               -> 201 {board, id}
  POST /api/tasks/<tid>         {text?, done?, assignee?, due?, note?}                -> {board}   (a patch)
  POST /api/tasks/<tid>/move    {project, index}           -> {board}    (same or another project; index clamped)
  POST /api/tasks/<tid>/delete                             -> {board, trash_id}
  POST /api/trash/<xid>/restore                            -> {board}    (409 when a task's project is gone)
  POST /api/settings            {me?, people?}             -> {board}
  GET  /api/export?format=md|ics|json     an attachment: projects-YYYY-MM-DD.md|ics|json (harness/projects/exports.py)

Every `board` in an answer also carries read-only `deadline` / `stages` on each project (the first "deadline" event, the other
events as {id, label, date}): a tab opened before the server was upgraded keeps showing its dates instead of looking wiped.
The current front end ignores them; nothing stores or exports them.
A body naming the version-1 fields `deadline` / `stages` is a 400 ("This page is older than the server: reload it.").
Status codes: 400 bad input, 403 a foreign Host / Origin, 404 unknown id or path, 409 a restore that cannot happen, 413 a body
over 256 KB, 415 a POST that is not application/json. JSON only. The board lives in data/projects/board.json (store.py).

The same guards as Learner General: every /api/ request must name this server in `Host` (127.0.0.1 / localhost / [::1] / the
bound host, with the port), which shuts out DNS rebinding; a POST must be `application/json` and, when it carries an
`Origin`, come from this same server — so a page the learner merely visits cannot rewrite the board.
"""
from __future__ import annotations

import ipaddress
import json
import mimetypes
import sys
import threading
import traceback
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from . import exports
from .store import Conflict, NotFound, Store
from ..general.server import MAX_BODY, Server, TooLarge, _inside

HERE = Path(__file__).parent
STATIC = HERE / "static"
ASSETS = HERE.parent / "assets"
APP = "learner-projects"
REQUEST_TIMEOUT = 30          # seconds a connection may sit silent (or send a body shorter than its Content-Length) before it is dropped


def is_loopback(host: str) -> bool:
    """127.0.0.0/8, ::1 and "localhost": the only addresses a board with no sign-in may listen on without --allow-remote."""
    if (host or "").lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address((host or "").strip("[]")).is_loopback
    except ValueError:
        return False


def legacy_view(board: dict) -> dict:
    """The board as an API answer: the stored board plus, on every project, the version-1 fields `deadline` (the first event of
    kind "deadline", or null) and `stages` (the other events as {id, label, date}), read-only. A tab that loaded the old front
    end before the server was upgraded keeps showing its dates and can still open its dialogs; saving from it reaches the 400
    "reload it" refusal. Never stored, never in an export, never read by the current front end."""
    out = dict(board)
    out["projects"] = []
    for p in board.get("projects") or []:
        events = p.get("events") or []
        first = next((e for e in events if e.get("kind", "deadline") == "deadline"), None)
        out["projects"].append({**p, "deadline": ({k: first.get(k) or "" for k in ("label", "date", "time", "tz")} if first else None),
                                "stages": [{"id": e["id"], "label": e["label"], "date": e["date"]} for e in events if e is not first]})
    return out


def make_handler(store: Store, data: Path, cfg=None):
    from .. import config as cfgmod

    class Handler(BaseHTTPRequestHandler):
        timeout = REQUEST_TIMEOUT          # StreamRequestHandler applies it to the socket: an idle connection frees its thread and fd

        def log_message(self, fmt, *args):            # static hits and polls are noise
            pass

        def do_GET(self):
            path = urlsplit(self.path).path
            if path.startswith("/api/"):
                return self._api("GET", path)
            if path in ("/", "/index.html"):
                return self._file(STATIC / "index.html")
            for prefix, root in (("/static/", STATIC), ("/assets/", ASSETS)):
                if path.startswith(prefix):
                    return self._file(_inside(root, unquote(path[len(prefix):])))
            return self._json({"error": "not found"}, 404)

        def do_POST(self):
            path = urlsplit(self.path).path
            if path.startswith("/api/"):
                return self._api("POST", path)
            return self._json({"error": "not found"}, 404)

        # ---- the guards
        def _origins(self) -> set[str]:
            host, port = self.server.server_address[:2]
            names = {"127.0.0.1", "localhost", "[::1]", host if ":" not in str(host) else f"[{host}]"}
            return {f"{n}:{port}" for n in names}

        def _foreign(self, method: str) -> tuple[int, str] | None:
            """(status, why) when this /api/ request did not come from this app's own page; None when it did."""
            ok = self._origins()
            if (self.headers.get("Host") or "").strip().lower() not in ok:
                return 403, "this server only answers requests addressed to it on localhost"
            if method == "POST":
                origin = (self.headers.get("Origin") or "").strip().lower()
                if origin and origin not in {"http://" + o for o in ok}:
                    return 403, "cross-origin requests are not allowed"
                if (self.headers.get("Content-Type") or "").split(";")[0].strip().lower() != "application/json":
                    return 415, "send JSON (Content-Type: application/json)"
            return None

        def _own_url(self) -> str:
            host, port = self.server.server_address[:2]
            host = "127.0.0.1" if host in ("0.0.0.0", "") else (f"[{host}]" if ":" in str(host) else host)
            return f"http://{host}:{port}/"

        # ---- the API
        def _api(self, method: str, path: str):
            parts = [unquote(p) for p in path.split("/") if p][1:]          # after "api"
            bad = self._foreign(method)
            if bad:
                if method == "POST":
                    self._drain()
                return self._json({"error": bad[1]}, bad[0])
            try:
                if method == "GET":
                    return self._get(parts)
                return self._post(parts)
            except NotFound as e:
                return self._json({"error": str(e) or "not found"}, 404)
            except TooLarge as e:
                return self._json({"error": str(e)}, 413)
            except ValueError as e:
                return self._json({"error": str(e)}, 400)
            except Conflict as e:
                return self._json({"error": str(e)}, 409)
            except Exception as e:  # noqa: BLE001 — the app shows the message; the traceback goes to the terminal
                traceback.print_exc()
                return self._json({"error": f"{type(e).__name__}: {e}"}, 500)

        def _get(self, parts: list[str]):
            if parts == ["health"]:
                return self._json({"ok": True, "app": APP, "urls": cfgmod.app_urls(cfg, projects=self._own_url()), "data": str(data)})
            if parts == ["board"]:
                return self._json({"board": store.board()})
            if parts == ["export"]:
                fmt = (parse_qs(urlsplit(self.path).query).get("format") or [""])[0]
                today = datetime.fromtimestamp(store.now()).date().isoformat()
                return self._download(*exports.export(store.snapshot(), fmt, today=today, now=store.now()))
            return self._json({"error": "not found"}, 404)

        def _post(self, parts: list[str]):
            n = len(parts)
            if parts == ["projects"]:
                board, pid = store.create_project(self._body())
                return self._json({"board": board, "id": pid}, 201)
            if parts == ["projects", "order"]:
                return self._json({"board": store.order_projects(self._body().get("ids"))})
            if n == 2 and parts[0] == "projects":
                return self._json({"board": store.patch_project(parts[1], self._body())})
            if n == 3 and parts[0] == "projects" and parts[2] == "delete":
                self._body()
                board, xid = store.delete_project(parts[1])
                return self._json({"board": board, "trash_id": xid})
            if n == 3 and parts[0] == "projects" and parts[2] == "tasks":
                board, tid = store.create_task(parts[1], self._body())
                return self._json({"board": board, "id": tid}, 201)
            if n == 2 and parts[0] == "tasks":
                return self._json({"board": store.patch_task(parts[1], self._body())})
            if n == 3 and parts[0] == "tasks" and parts[2] == "move":
                return self._json({"board": store.move_task(parts[1], self._body())})
            if n == 3 and parts[0] == "tasks" and parts[2] == "delete":
                self._body()
                board, xid = store.delete_task(parts[1])
                return self._json({"board": board, "trash_id": xid})
            if n == 3 and parts[0] == "trash" and parts[2] == "restore":
                self._body()
                return self._json({"board": store.restore(parts[1])})
            if parts == ["settings"]:
                return self._json({"board": store.settings(self._body())})
            return self._json({"error": "not found"}, 404)

        def _drain(self) -> None:
            """Refusing a body: the unread rest would poison a kept-alive socket, and closing on unread data resets the
            client's send before it can read the answer, so swallow a sane amount and close."""
            self.close_connection = True
            try:
                left = min(int(self.headers.get("Content-Length") or 0), 8 * 1024 * 1024)
            except ValueError:
                return
            while left > 0:
                left -= len(self.rfile.read(min(left, 65536)) or b"x" * left)

        def _body(self) -> dict:
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                raise ValueError("bad Content-Length") from None
            if length > MAX_BODY:
                self._drain()
                raise TooLarge(f"the request is larger than {MAX_BODY // 1024} KB")
            try:
                raw = self.rfile.read(length) if length > 0 else b""
            except OSError:                                 # the socket timed out or broke before the whole body arrived
                self.close_connection = True
                raise ValueError("the request body did not arrive in full") from None
            if len(raw) < length:
                self.close_connection = True
                raise ValueError("the request body did not arrive in full")
            try:
                data = json.loads(raw or b"{}")
            except RecursionError:
                raise ValueError("bad JSON: nested too deeply") from None
            except ValueError as e:
                raise ValueError(f"bad JSON: {e}") from e
            if not isinstance(data, dict):
                raise ValueError("expected a JSON object")
            return data

        # ---- responses
        def _file(self, p: Path | None):
            if not p or not p.is_file():
                return self._json({"error": "not found"}, 404)
            body = p.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", (mimetypes.guess_type(p.name)[0] or "application/octet-stream")
                             + ("; charset=utf-8" if p.suffix in (".html", ".css", ".js", ".json", ".svg") else ""))
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(body)

        def _download(self, body: bytes, ctype: str, filename: str):
            """An attachment; the sandbox CSP keeps the file inert even if a browser rendered it on this origin."""
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Content-Security-Policy", "sandbox")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, status: int = 200):
            if isinstance(obj, dict) and isinstance(obj.get("board"), dict):
                obj = {**obj, "board": legacy_view(obj["board"])}
            payload = json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(payload)

    return Handler


def build(host: str = "127.0.0.1", port: int = 8768, data: Path = Path("data"), cfg=None, log: bool = True, *, clock=None):
    """The server, unstarted, and its Store (the board under `data`/projects). The tests bind port 0 with a temporary `data`
    (and may inject `clock`, a function returning unix seconds)."""
    data = Path(data)
    store = Store(data / "projects", clock=clock, log=log)
    return Server((host, port), make_handler(store, data, cfg)), store


def serve(host: str = "127.0.0.1", port: int = 8768, data: Path = Path("data"), open_browser: bool = True, allow_remote: bool = False) -> int:
    if not is_loopback(host):
        if not allow_remote:
            print(f"[projects] refusing to listen on {host or '(all interfaces)'}: the board has no sign-in, so anyone who can reach this port "
                  f"could read and rewrite it. Use the default 127.0.0.1, or pass --allow-remote if you really mean it.", file=sys.stderr)
            return 1
        print(f"[projects] WARNING: listening on {host} with no authentication — anyone on that network can read and change the board. "
              f"The Host / Origin checks stop other websites (DNS rebinding), not other machines.", file=sys.stderr, flush=True)
    try:
        httpd, store = build(host, port, data)
    except OSError as e:
        print(f"[projects] cannot listen on {host}:{port}: {e}   (try --port)", file=sys.stderr)
        return 1
    url = f"http://{host}:{httpd.server_address[1]}/"
    print(f"[projects] Learner Projects at {url} — board in {Path(data) / 'projects' / 'board.json'}; Ctrl-C stops", flush=True)
    if open_browser:
        threading.Timer(0.6, webbrowser.open, [url]).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n[projects] stopping", flush=True)
    finally:
        httpd.server_close()
    return 0
