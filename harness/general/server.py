"""`uv run harness general` — Learner General, the chat tutor, at http://127.0.0.1:8766/ (localhost only, no auth).

  /                 static/index.html (the app; /?demo=1 plays static/demo.json with no model calls)
  /static/...       harness/general/static/   the app's own front end
  /assets/...       harness/assets/           style.css, app.js and the vendored libraries, shared with Learner Research
  /mock/...         work/general-ui/          design mockups, while they exist (development only)

  GET  /api/health                      {ok, app, adapter, model, tier, effort, demo_only, reason?, catalog, groups, research_url, projects_url}
  GET  /api/sessions                    {sessions: [{id, title, stage, done, total, updated}]}   newest first
  POST /api/sessions          {topic}   -> 201 {session}   the interview turn starts at once (session.pending)
  GET  /api/sessions/<id>               -> {session}       view.render_session + done / total + pending {started, phase}
                                        + next {kind, chunk, n, of, title, ready, writing} (what moving on shows)
  POST /api/sessions/<id>/messages  {text} | {answers, text} [+ advance]  -> {session}   (409 while a turn is pending);
                                        `advance: true` = move on (also after a wrong answer); a chunk written ahead
                                        comes back in this very answer, already merged (pending null)
  POST /api/sessions/<id>/stop          -> {session}       abandon the pending turn (its late result is discarded; a turn
                                        waiting on the chunk written ahead stops waiting, that call goes on)
  POST /api/sessions/<id>/delete        -> {ok}            the folder moves to data/general/trash/
  POST /api/sessions/<id>/restore       -> {ok, sessions}  the latest trashed copy comes back (409 if the id is live again)
  POST /api/sessions/<id>/pin  {pinned} -> {ok, sessions}  pinned sessions head the list (session.json `pinned`)
  POST /api/sessions/<id>/rename {title} -> {ok, sessions} one line, 1-80 characters
  GET  /api/sessions/<id>/export?format=html|md   an attachment: the lesson as one offline HTML file, or study notes in
                                        Markdown (harness/general/exports.py), named <title slug>-<yyyy-mm-dd>.html|md
  POST /api/sessions/<id>/library       -> {ok, library, url}   the knowledge map + cheat sheet as a page in the Research
                                        library (`--out`, default output/): topic/<id>/index.html, listed on its home under
                                        Topics (harness/general/library.py); again = rewrite. 400 while there is neither yet

Status codes: 400 bad input, 403 a foreign Host / Origin, 404 unknown session or path, 409 a turn is already pending (or a
restore over a live id), 413
a body over 256 KB, 415 a POST that is not application/json, 503 the configured adapter cannot run here (create / send
only — reading old sessions still works). JSON only. One Tutor per server (harness/general/tutor.py); state lives in
data/general/ (store.py) — kept data, not the work/ cache; `serve` first carries sessions over from work/general/.

Every /api/ request must name this server in `Host` (127.0.0.1 / localhost / [::1] / the bound host, with the port), which
shuts out DNS rebinding; a POST must be `application/json` (a cross-site page can only send a "simple" text/plain POST
without a preflight) and, when it carries an `Origin`, come from this same server. Turns cost model calls, so a page the
learner happens to visit must not be able to start one.
"""
from __future__ import annotations

import json
import mimetypes
import sys
import threading
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from . import catalog

HERE = Path(__file__).parent
STATIC = HERE / "static"
ASSETS = HERE.parent / "assets"
MAX_BODY = 256 * 1024
APP = "learner-general"


class TooLarge(ValueError):
    pass


class Server(ThreadingHTTPServer):
    # The default listen backlog is 5. A page load opens a burst of connections (HTTP/1.0: one per script) and on macOS
    # the overflow is answered with a connection reset, so the page randomly loaded without its scripts.
    request_queue_size = 128
    daemon_threads = True


def _projects_url(cfg) -> str:
    """Where Learner Projects runs, for the app switcher (config.app_urls never raises)."""
    from .. import config
    return config.app_urls(cfg)["projects"]


def health(tutor, cfg, reason: str | None = None) -> dict:
    """What the start screen needs: who answers, and whether anything can answer here at all (else: the demo)."""
    g = dict(cfg.general) if cfg else {}
    out = {"ok": True, "app": APP, "catalog": catalog.for_form(), "groups": [{"key": k, "label": v} for k, v in catalog.GROUPS],
           "research_url": g.get("research_url") or "", "projects_url": _projects_url(cfg)}
    if tutor is None:
        return {**out, "adapter": None, "model": None, "tier": None, "effort": None, "demo_only": True, "reason": reason or "no tutor configured"}
    ok, detail = tutor.available()
    out.update(tutor.describe())
    out["demo_only"] = not ok
    if not ok:
        out["reason"] = f"adapter '{tutor.adapter.name}' is not usable here: {detail}"
    return out


def make_handler(mounts: dict[str, Path], tutor=None, cfg=None, reason: str | None = None):
    from .tutor import AdapterUnavailable, Busy, Conflict, NotFound

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):            # static hits and polls are noise; turns print their own line
            pass

        def do_GET(self):
            path = urlsplit(self.path).path
            if path.startswith("/api/"):
                return self._api("GET", path)
            if path in ("/", "/index.html"):
                return self._file(STATIC / "index.html")
            for prefix, root in mounts.items():
                if path.startswith(prefix):
                    return self._file(_inside(root, unquote(path[len(prefix):])))
            return self._json({"error": "not found"}, 404)

        def do_POST(self):
            path = urlsplit(self.path).path
            if path.startswith("/api/"):
                return self._api("POST", path)
            return self._json({"error": "not found"}, 404)

        # ---- the API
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

        def _api(self, method: str, path: str):
            parts = [unquote(p) for p in path.split("/") if p][1:]          # after "api"
            bad = self._foreign(method)
            if bad:
                if method == "POST":
                    self._drain()
                return self._json({"error": bad[1]}, bad[0])
            try:
                if parts == ["health"] and method == "GET":
                    return self._json(health(tutor, cfg, reason))
                if not parts or parts[0] != "sessions":
                    return self._json({"error": "not found"}, 404)
                if tutor is None:
                    if method == "GET" and parts == ["sessions"]:
                        return self._json({"sessions": []})
                    return self._json({"error": reason or "no tutor configured on this server"}, 503)
                if parts == ["sessions"]:
                    if method == "GET":
                        return self._json({"sessions": tutor.list()})
                    return self._json({"session": tutor.create(self._body().get("topic"))}, 201)
                sid = parts[1]
                if len(parts) == 2 and method == "GET":
                    return self._json({"session": tutor.get(sid)})
                if len(parts) == 3 and method == "GET" and parts[2] == "export":
                    fmt = (parse_qs(urlsplit(self.path).query).get("format") or [""])[0]
                    return self._download(*tutor.export(sid, fmt))
                if len(parts) == 3 and method == "POST":
                    if parts[2] == "messages":
                        return self._json({"session": tutor.send(sid, self._body())})
                    if parts[2] == "stop":
                        self._body()
                        return self._json({"session": tutor.stop(sid)})
                    if parts[2] == "delete":
                        self._body()
                        tutor.delete(sid)
                        return self._json({"ok": True})
                    if parts[2] == "restore":
                        self._body()
                        return self._json({"ok": True, "sessions": tutor.restore(sid)})
                    if parts[2] == "pin":
                        return self._json({"ok": True, "sessions": tutor.pin(sid, self._body())})
                    if parts[2] == "rename":
                        return self._json({"ok": True, "sessions": tutor.rename(sid, self._body())})
                    if parts[2] == "library":
                        self._body()
                        return self._json({"ok": True, **tutor.to_library(sid)})
                return self._json({"error": "not found"}, 404)
            except NotFound as e:
                return self._json({"error": str(e) or "no such session"}, 404)
            except TooLarge as e:
                return self._json({"error": str(e)}, 413)
            except ValueError as e:
                return self._json({"error": str(e)}, 400)
            except (Busy, Conflict) as e:
                return self._json({"error": str(e)}, 409)
            except AdapterUnavailable as e:
                return self._json({"error": str(e)}, 503)
            except Exception as e:  # noqa: BLE001 — the app shows the message; the traceback goes to the terminal
                traceback.print_exc()
                return self._json({"error": f"{type(e).__name__}: {e}"}, 500)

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
            raw = self.rfile.read(length) if length > 0 else b""
            try:
                data = json.loads(raw or b"{}")
            except ValueError as e:
                raise ValueError(f"bad JSON: {e}") from e
            if not isinstance(data, dict):
                raise ValueError("expected a JSON object")
            return data

        # ---- responses
        def _file(self, p: Path | None):
            if not p or not p.is_file():
                return self._json({"error": "not found"}, 404)
            data = p.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", (mimetypes.guess_type(p.name)[0] or "application/octet-stream")
                             + ("; charset=utf-8" if p.suffix in (".html", ".css", ".js", ".json", ".svg") else ""))
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(data)

        def _download(self, data: bytes, ctype: str, filename: str):
            """An attachment. `filename` is already a safe ASCII slug (exports.filename); the sandbox CSP keeps the file inert
            even if a browser ignored the disposition and rendered it on this origin."""
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Content-Security-Policy", "sandbox")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _json(self, obj, status: int = 200):
            payload = json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(payload)

    return Handler


def _inside(root: Path, rel: str) -> Path | None:
    """root/rel, or None when rel climbs out of root."""
    if "\x00" in rel:                                  # an embedded NUL makes Path.resolve() raise instead of answering
        return None
    root = root.resolve()
    try:
        p = (root / rel.lstrip("/")).resolve()
    except (ValueError, OSError):
        return None
    return p if p == root or root in p.parents else None


def build(host: str = "127.0.0.1", port: int = 8766, data: Path = Path("data"), *, work: Path | None = None,
          adapter_name: str | None = None, adapter=None, cfg=None, log: bool = True, out: Path = Path("output")):
    """The server, unstarted, and its Tutor (None when learner.toml names a profile that does not exist — the app then
    serves the demo only); sessions under `data`/general, the mockups (if any) from `work`/general-ui, saved topics into
    the Research library at `out`. The tests bind port 0, hand in a temporary `data` / `out` and a mock adapter."""
    from .. import config as cfgmod
    from .tutor import Tutor
    cfg = cfg or cfgmod.load()
    mounts = {"/static/": STATIC, "/assets/": ASSETS}
    if work is not None and (Path(work) / "general-ui").is_dir():
        mounts["/mock/"] = Path(work) / "general-ui"
    tutor, reason = None, None
    try:
        tutor = Tutor(cfg, Path(data), adapter_name=adapter_name, adapter=adapter, log=log, library=Path(out))
    except KeyError as e:
        reason = str(e).strip("'\"")
        print(f"[general] no tutor: {reason}", file=sys.stderr)
    httpd = Server((host, port), make_handler(mounts, tutor, cfg, reason))
    return httpd, tutor


def serve(host: str = "127.0.0.1", port: int = 8766, data: Path = Path("data"), work: Path = Path("work"), open_browser: bool = True,
          adapter_name: str | None = None, out: Path = Path("output")) -> int:
    from .store import migrate
    moved = migrate(Path(work) / "general", Path(data) / "general")
    if moved:
        print(f"[general] moved {len(moved)} saved session folder(s) from {Path(work) / 'general'}/ to {Path(data) / 'general'}/", flush=True)
    try:
        httpd, tutor = build(host, port, data, work=work, adapter_name=adapter_name, out=out)
    except OSError as e:
        print(f"[general] cannot listen on {host}:{port}: {e}   (try --port)", file=sys.stderr)
        return 1
    url = f"http://{host}:{httpd.server_address[1]}/"
    print(f"[general] Learner General at {url} — {url}?demo=1 plays the scripted demo; sessions in {Path(data) / 'general'}/; Ctrl-C stops", flush=True)
    if tutor:
        d = tutor.describe()
        ok, detail = tutor.available()
        print(f"[general] tutor: {d['adapter']} · {d['model']} ({d['tier'] or 'default'}/{d['effort'] or 'default'}; interview "
              f"{d['interview_model']} {d['interview_tier'] or 'default'}/{d['interview_effort'] or 'default'})"
              + ("" if ok else f" — NOT usable here: {detail}; the app offers the demo only")
              + (f"; {tutor.recovered} interrupted turn(s) marked for re-sending" if tutor.recovered else ""), flush=True)
    if open_browser:
        threading.Timer(0.6, webbrowser.open, [url]).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n[general] stopping", flush=True)
    finally:
        httpd.server_close()
    return 0
