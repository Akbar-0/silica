"""Local browser/chat bridge. Only the chat-side CLI can claim or answer requests."""
import argparse
import json
import math
import os
import re
import sqlite3
import subprocess
import sys
import time
import uuid
from functools import lru_cache, partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent

LEASE = 600
MAX_BYTES = 2_000_000


def require(ok, message):
    if not ok:
        raise ValueError(message)


def finite(v):
    return type(v) in (int, float) and math.isfinite(v) and abs(v) < 1e10


@lru_cache(maxsize=1)
def active_design():
    script = (HERE / "dist/design.js").read_text(encoding="utf-8").strip()
    model = json.loads(script.removeprefix("globalThis.FLOORPLAN_DATA = ").removesuffix(";"))
    return model["top"].split("/")[-1], model["revision"]


def validate(snapshot):
    require(isinstance(snapshot, dict), "invalid snapshot")
    root, revision = active_design()
    parent = snapshot.get("layer")
    require(isinstance(parent, str) and parent.split("/")[0] == root, "invalid layer")
    require(snapshot.get("design") == revision, "obsolete design revision")
    blocks = snapshot.get("blocks")
    require(isinstance(blocks, list) and 0 < len(blocks) <= 4096, "invalid blocks")
    paths = set()
    for b in blocks:
        require(isinstance(b, dict), "invalid block")
        path = b.get("path")
        require(isinstance(path, str) and path.rpartition("/")[0] == parent and path not in paths, "invalid block path")
        require(all(finite(b.get(k)) for k in ("x", "y", "w", "h")), "invalid geometry")
        require(min(b["w"], b["h"]) > 0 and type(b.get("orientation")) is int and 0 <= b["orientation"] < 8, "invalid pose")
        paths.add(path)


class Store:
    def __init__(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, timeout=5)
        self.db.row_factory = sqlite3.Row
        self.db.execute("""CREATE TABLE IF NOT EXISTS requests
            (id TEXT PRIMARY KEY, snapshot TEXT NOT NULL, status TEXT NOT NULL,
             created REAL NOT NULL, lease REAL, claim TEXT, answer TEXT)""")
        self.db.execute("CREATE TABLE IF NOT EXISTS workspace (id INTEGER PRIMARY KEY, chat TEXT NOT NULL)")

    def bind_worker(self):
        chat = os.environ.get("CODEX_THREAD_ID")
        require(bool(chat), "Run the worker from the active project chat")
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO workspace(id,chat) VALUES(1,?)", (chat,))
            owner = self.db.execute("SELECT chat FROM workspace WHERE id=1").fetchone()[0]
            require(owner == chat, "This project is bound to another chat")

    def close(self):
        self.db.close()

    def require_owner(self):
        owner = self.db.execute("SELECT chat FROM workspace WHERE id=1").fetchone()
        require(owner and owner[0] == os.environ.get("CODEX_THREAD_ID"), "Bind this workspace in the active chat first")

    def release(self):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            self.require_owner()
            self.db.execute("UPDATE requests SET status='queued', claim=NULL, lease=NULL WHERE status='thinking'")
            self.db.execute("DELETE FROM workspace WHERE id=1")

    def get(self, ident):
        row = self.db.execute("SELECT * FROM requests WHERE id=?", (ident,)).fetchone()
        if row is None:
            raise KeyError("unknown request")
        return row

    def submit(self, ident, snapshot):
        require(str(uuid.UUID(ident)) == ident, "invalid request id")
        validate(snapshot)
        data = json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO requests(id,snapshot,status,created) VALUES(?,?,'queued',?)",
                            (ident, data, time.time()))
            require(self.get(ident)["snapshot"] == data, "request ID already has a different snapshot")
        return self.public(ident)

    def public(self, ident):
        row = self.get(ident)
        status = row["status"]
        if status == "thinking" and row["lease"] < time.time():
            status = "queued"
        return dict(id=ident, status=status, answer=json.loads(row["answer"]) if row["answer"] else None)

    def claim_next(self):
        now = time.time()
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            self.require_owner()
            row = self.db.execute("""SELECT * FROM requests WHERE
                (status='queued' OR (status='thinking' AND lease<=?))
                AND json_extract(snapshot,'$.design')=? ORDER BY created LIMIT 1""",
                (now, active_design()[1])).fetchone()
            if not row:
                return None
            token = uuid.uuid4().hex
            self.db.execute("UPDATE requests SET status='thinking',lease=?,claim=? WHERE id=?",
                            (now+LEASE, token, row["id"]))
            return dict(id=row["id"], claim=token, snapshot=json.loads(row["snapshot"]))

    def reply(self, ident, claim, answer):
        require(isinstance(answer, dict) and isinstance(answer.get("reason"), str) and
                0 < len(answer["reason"].strip()) <= 3000, "supply a short reason")
        require(isinstance(answer.get("moves"), list), "supply a moves list")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            row = self.get(ident)
            require(row["status"] == "thinking" and row["claim"] == claim and row["lease"] > time.time(), "request cancelled, expired or already answered")
            blocks = {b["path"]: b for b in json.loads(row["snapshot"])["blocks"]}
            seen = set()
            for move in answer["moves"]:
                require(isinstance(move,dict) and set(move) == {"path","x","y"}, "move must contain path, x, y")
                path = move["path"]
                require(path in blocks and path not in seen and finite(move["x"]) and finite(move["y"]), "invalid move")
                seen.add(path)
            orientations = answer.get("orientations", {})
            require(isinstance(orientations, dict) and all(path in seen and type(o) is int and 0 <= o < 8
                    for path, o in orientations.items()), "invalid move orientation")
            self.db.execute("UPDATE requests SET status='ready',answer=? WHERE id=?",
                            (json.dumps(answer, ensure_ascii=False), ident))
        return self.public(ident)

    def cancel(self, ident):
        with self.db:
            self.get(ident)
            self.db.execute("UPDATE requests SET status='cancelled' WHERE id=?", (ident,))
        return self.public(ident)


class Handler(SimpleHTTPRequestHandler):
    def reply_json(self, status, data):
        payload = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type","application/json; charset=utf-8")
        self.send_header("Content-Length",str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def end_headers(self):
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        super().end_headers()

    def valid_host(self):
        return self.headers.get("Host") in {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}

    def do_GET(self):
        if not self.valid_host():
            return self.reply_json(403, {"error":"local host required"})
        path = urlsplit(self.path).path
        if path == "/api/info":
            root, revision = active_design()
            return self.reply_json(200, {"bridge":"floorplan-chat", "version":1, "top":root, "design":revision})
        if path.startswith("/api/"):
            return self.api(path, False)
        return super().do_GET()

    def do_POST(self):
        origin = self.headers.get("Origin")
        if not self.valid_host() or (origin and origin != "http://"+self.headers["Host"]) or self.headers.get("X-Floorplan") != "1":
            return self.reply_json(403, {"error":"same-origin request required"})
        return self.api(urlsplit(self.path).path, True)

    def api(self, path, post):
        store = Store(self.server.database)
        try:
            match = re.fullmatch(r"/api/requests/([a-f0-9-]{36})(/cancel)?", path)
            if post and path == "/api/requests":
                size = int(self.headers.get("Content-Length","0"))
                require(0 < size <= MAX_BYTES, "invalid request length")
                request = json.loads(self.rfile.read(size))
                data = store.submit(request["id"], request["snapshot"])
            elif match and post and match[2]:
                data = store.cancel(match[1])
            elif match and not post and not match[2]:
                data = store.public(match[1])
            else:
                raise KeyError("unknown route")
            self.reply_json(200, data)
        except KeyError as e:
            self.reply_json(404, {"error":str(e)})
        except (ValueError, TypeError) as e:
            self.reply_json(400, {"error":str(e)})
        finally:
            store.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", required=True, type=Path, help="generated design workspace")
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("bind", help="bind this project queue to the current chat")
    sub.add_parser("release", help="stop this chat from taking more work and release the binding")
    serve = sub.add_parser("serve")
    serve.add_argument("--port", type=int)
    serve.add_argument("--open", action="store_true", help="open the default browser")
    wait = sub.add_parser("wait", help="claim the next request for this active chat")
    wait.add_argument("--seconds", type=float, default=45)
    reply = sub.add_parser("reply")
    reply.add_argument("id")
    reply.add_argument("claim")
    reply.add_argument("--file", type=Path, help="read JSON from a file, otherwise stdin")
    global HERE
    args = parser.parse_args()
    HERE = args.work.resolve()
    active_design()
    args.db = HERE / ".local" / "floorplan.sqlite3"
    if args.action == "serve":
        Store(args.db).close()
        handler = partial(Handler, directory=str(HERE/"dist"))
        port_file = args.db.parent / "port"
        port = args.port if args.port is not None else (int(port_file.read_text()) if port_file.exists() else 0)
        with ThreadingHTTPServer(("127.0.0.1",port), handler) as server:
            server.database = args.db
            print(f"General Floorplan http://127.0.0.1:{server.server_port}/", flush=True)
            port_file.write_text(str(server.server_port))
            if args.open:
                import webbrowser
                webbrowser.open(f"http://127.0.0.1:{server.server_port}/")
            server.serve_forever()
        return
    store = Store(args.db)
    try:
        if args.action == "bind":
            store.bind_worker()
            result = {"bound": True}
        elif args.action == "release":
            store.release()
            result = {"bound": False}
        elif args.action == "wait":
            until = time.monotonic()+min(60,max(0,args.seconds))
            while True:
                result = store.claim_next()
                if result is not None or time.monotonic() >= until:
                    break
                time.sleep(.4)
        else:
            store.require_owner()
            body = args.file.read_text(encoding="utf-8-sig") if args.file else sys.stdin.buffer.read().decode("utf-8-sig")
            result = store.reply(args.id,args.claim,json.loads(body))
        print(json.dumps(result, ensure_ascii=False))
    finally:
        store.close()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
