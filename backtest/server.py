"""Local backtest server for the web app. Standard library only, works on Windows.

Start it from the repo root:

    python -m backtest.server            # http://127.0.0.1:8000

It serves the built app (frontend/dist) and a small JSON API:

    GET  /api/stocks              stocks with data in sample_data/
    POST /api/stocks  {ticker}    download a stock from Yahoo Finance (needs internet + yfinance)
    GET  /api/strategies          saved strategies (re-scans backtest/strategies/ each time)
    GET  /api/sessions            past backtest sessions, newest first
    POST /api/sessions {symbol, strategies[]}  start a backtest; returns the new session
    GET  /api/sessions/<id>       one session's status
    GET  /api/sessions/<id>/results   its results (same format as results.json)

Each run gets a session id like BT-20261219-141005-7f3a (IST date and time plus a
random suffix). Sessions are stored in runs/<session id>/ as meta.json and
results.json, so they survive restarts.
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import queue
import secrets
import threading
import traceback
import webbrowser
from datetime import datetime, timedelta, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from . import strategies as strat_lib
from .data import ROOT, available_symbols
from .run_backtests import run_backtest

IST = timezone(timedelta(hours=5, minutes=30))
RUNS_DIR = ROOT / "runs"
DIST_DIR = ROOT / "frontend" / "dist"

_jobs: "queue.Queue[str]" = queue.Queue()
_meta_lock = threading.Lock()


# ---------- session storage ----------

def _session_dir(sid: str) -> Path:
    if not sid.startswith("BT-") or not all(c.isalnum() or c == "-" for c in sid):
        raise KeyError(sid)
    return RUNS_DIR / sid


def _read_meta(sid: str) -> dict:
    return json.loads((_session_dir(sid) / "meta.json").read_text(encoding="utf-8"))


def _write_meta(meta: dict) -> None:
    d = _session_dir(meta["session_id"])
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / "meta.json.tmp"
    with _meta_lock:
        tmp.write_text(json.dumps(meta, indent=2), encoding="utf-8")
        tmp.replace(d / "meta.json")


def _update_meta(sid: str, **changes) -> dict:
    meta = _read_meta(sid)
    meta.update(changes)
    _write_meta(meta)
    return meta


def list_sessions() -> list[dict]:
    if not RUNS_DIR.exists():
        return []
    out = []
    for d in RUNS_DIR.iterdir():
        f = d / "meta.json"
        if f.exists():
            try:
                out.append(json.loads(f.read_text(encoding="utf-8")))
            except json.JSONDecodeError:
                continue
    return sorted(out, key=lambda m: m["created_at"], reverse=True)


def create_session(symbol: str, keys: list[str]) -> dict:
    symbols = {s["symbol"] for s in available_symbols()}
    if symbol not in symbols:
        raise ValueError(f"No data for {symbol}. Available: {', '.join(sorted(symbols)) or 'none'}")
    strat_lib.reload_strategies()
    if not keys:
        raise ValueError("Pick at least one strategy")
    names = [strat_lib.get(k).name for k in keys]  # raises KeyError for unknown keys
    now = datetime.now(IST)
    sid = f"BT-{now:%Y%m%d-%H%M%S}-{secrets.token_hex(2)}"
    meta = {
        "session_id": sid,
        "created_at": now.isoformat(timespec="seconds"),
        "symbol": symbol,
        "strategies": keys,
        "strategy_names": names,
        "status": "queued",
        "started_at": None,
        "finished_at": None,
        "error": None,
        "summary": None,
    }
    _write_meta(meta)
    _jobs.put(sid)
    return meta


def run_session(sid: str) -> dict:
    """Run one stored session and record the outcome in its meta.json."""
    try:
        meta = _update_meta(sid, status="running", started_at=datetime.now(IST).isoformat(timespec="seconds"))
        strat_lib.reload_strategies()
        selected = [strat_lib.get(k) for k in meta["strategies"]]
        result = run_backtest(meta["symbol"], selected, log=lambda *_: None)
        result["session_id"] = sid
        result["session_created_at"] = meta["created_at"]
        (_session_dir(sid) / "results.json").write_text(json.dumps(result, separators=(",", ":")), encoding="utf-8")
        pm, ptf = result["primary_mode"], result["primary_timeframe"]
        summary = [
            {"key": s["key"], "name": s["name"],
             "net_pnl": s["runs"][ptf][pm]["metrics"]["net_pnl"],
             "trades": s["runs"][ptf][pm]["metrics"]["trades"]}
            for s in result["strategies"]
        ]
        return _update_meta(sid, status="done", finished_at=datetime.now(IST).isoformat(timespec="seconds"),
                            summary=summary, period=result["period"])
    except Exception as e:  # report any failure on the session
        traceback.print_exc()
        return _update_meta(sid, status="failed", finished_at=datetime.now(IST).isoformat(timespec="seconds"),
                            error=f"{type(e).__name__}: {e}")


def _worker() -> None:
    """Run queued sessions one at a time so the PC stays responsive."""
    while True:
        sid = _jobs.get()
        try:
            run_session(sid)
        finally:
            _jobs.task_done()


def _requeue_unfinished() -> None:
    """Sessions left queued/running by a previous server stop are run again."""
    for m in sorted(list_sessions(), key=lambda m: m["created_at"]):
        if m["status"] in ("queued", "running"):
            _update_meta(m["session_id"], status="queued")
            _jobs.put(m["session_id"])


# ---------- HTTP ----------

_fetch_lock = threading.Lock()


class Handler(BaseHTTPRequestHandler):
    server_version = "algoTrade/1.0"

    def log_message(self, fmt, *args):  # quieter console: only errors
        if args and str(args[1]).startswith(("4", "5")):
            super().log_message(fmt, *args)

    def _json(self, data, status=HTTPStatus.OK):
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _error(self, msg, status=HTTPStatus.BAD_REQUEST):
        self._json({"error": msg}, status)

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        if n > 100_000:
            raise ValueError("Request too large")
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        path = unquote(urlparse(self.path).path)
        try:
            if path == "/api/stocks":
                return self._json(available_symbols())
            if path == "/api/strategies":
                errors = strat_lib.reload_strategies()
                return self._json({
                    "strategies": [{"key": s.key, "name": s.name, "summary": s.summary}
                                   for s in strat_lib.all_strategies()],
                    "load_errors": errors,
                })
            if path == "/api/sessions":
                return self._json(list_sessions())
            if path.startswith("/api/sessions/"):
                parts = path.split("/")[3:]
                sid = parts[0]
                if len(parts) == 1:
                    return self._json(_read_meta(sid))
                if parts[1:] == ["results"]:
                    f = _session_dir(sid) / "results.json"
                    if not f.exists():
                        return self._error("Results not ready", HTTPStatus.NOT_FOUND)
                    return self._file(f, "application/json")
            if path.startswith("/api/"):
                return self._error("Not found", HTTPStatus.NOT_FOUND)
            return self._static(path)
        except (KeyError, FileNotFoundError):
            return self._error("Session not found", HTTPStatus.NOT_FOUND)

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            body = self._body()
            if path == "/api/sessions":
                keys = body.get("strategies") or []
                if not isinstance(keys, list) or not all(isinstance(k, str) for k in keys):
                    return self._error("strategies must be a list of names")
                meta = create_session(str(body.get("symbol", "")), keys)
                return self._json(meta, HTTPStatus.CREATED)
            if path == "/api/stocks":
                from .fetch import fetch

                if not _fetch_lock.acquire(blocking=False):
                    return self._error("Another download is running, try again shortly", HTTPStatus.CONFLICT)
                try:
                    log = fetch(str(body.get("ticker", "")))
                finally:
                    _fetch_lock.release()
                return self._json({"ok": True, "log": log, "stocks": available_symbols()}, HTTPStatus.CREATED)
            return self._error("Not found", HTTPStatus.NOT_FOUND)
        except KeyError as e:
            return self._error(str(e.args[0]) if e.args else "Not found")
        except ModuleNotFoundError:
            return self._error("yfinance is not installed: run  pip install -r requirements.txt")
        except (ValueError, RuntimeError, json.JSONDecodeError) as e:
            return self._error(str(e))
        except Exception as e:
            traceback.print_exc()
            return self._error(f"{type(e).__name__}: {e}", HTTPStatus.INTERNAL_SERVER_ERROR)

    def _file(self, f: Path, ctype: str | None = None):
        data = f.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", ctype or mimetypes.guess_type(f.name)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _static(self, path: str):
        if not DIST_DIR.exists():
            msg = "The app isn't built yet. Run start.bat (Windows) or: cd frontend && npm install && npm run build"
            return self._error(msg, HTTPStatus.NOT_FOUND)
        target = (DIST_DIR / path.lstrip("/")).resolve()
        if DIST_DIR.resolve() not in target.parents and target != DIST_DIR.resolve():
            return self._error("Not found", HTTPStatus.NOT_FOUND)
        if target.is_dir() or not target.exists():
            target = DIST_DIR / "index.html"
        return self._file(target)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--open", action="store_true", help="open the app in the browser")
    args = ap.parse_args(argv)

    RUNS_DIR.mkdir(exist_ok=True)
    threading.Thread(target=_worker, daemon=True).start()
    _requeue_unfinished()
    httpd = ThreadingHTTPServer((args.host, args.port), Handler)
    url = f"http://{'localhost' if args.host in ('127.0.0.1', '0.0.0.0') else args.host}:{args.port}"
    print(f"algoTrade backtest server running at {url}  (Ctrl+C to stop)")
    if args.open:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("Stopping.")


if __name__ == "__main__":
    main()
