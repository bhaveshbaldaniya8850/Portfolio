"""/api/ideas: the private list of visitors' app ideas, for Bhavesh only. The page is /ideas.

POST {"password"}      sign in             POST {"out": true}   sign out
GET                    a page of ideas     GET ?key=            one idea with its app
DELETE ?key=           delete one          DELETE ?all=1        delete every one

IDEAS_PASSWORD, in Vercel under Environment Variables: at least 16 characters. Changing it signs everyone out.
"""
import hashlib
import hmac
import json
import os
import sys
import time
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _store import KEEP_DAYS, KEY, Store, password  # noqa: E402

SIGNED_IN = 7 * 86_400
TRIES, WINDOW = 8, 900  # wrong passwords per address. The length of the password is the real protection.
_wrong = defaultdict(deque)


def sign(until):
    return hmac.new(password().encode(), f"ideas {until}".encode(), hashlib.sha256).hexdigest()


def pass_is_good(value):
    until, _, mark = value.partition(".")
    return bool(password()) and until.isascii() and until.isdigit() and int(until[:12]) > time.time() \
        and hmac.compare_digest(mark.encode(), sign(until).encode())


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        def run(store, query):
            key = query.get("key")
            if key:
                record = store.read(key)
                return self.reply(200, {**record, "key": key}) if record else self.reply(404, {"error": "That idea is gone."})
            keys, cursor = store.keys(cursor=query.get("cursor", ""))
            with ThreadPoolExecutor(8) as pool:
                records = list(pool.map(store.read, keys))
            ideas = [{**{k: v for k, v in r.items() if k != "html"}, "key": key, "app": bool(r.get("html"))}
                     for key, r in zip(keys, records) if r]
            self.reply(200, {"ideas": ideas, "cursor": cursor, "days": KEEP_DAYS})
        self.for_owner(run)

    def do_DELETE(self):
        def run(store, query):
            if query.get("all") == "1":
                while keys := store.keys(limit=500)[0]:
                    store.delete(keys)
            elif query.get("key"):
                store.delete([query["key"]])
            else:
                return self.reply(400, {"error": "Say which idea to delete."})
            self.reply(200, {"ok": True})
        self.for_owner(run)

    def do_POST(self):
        if not self.same_site():
            return self.reply(403, {"error": "Not from here."})
        try:
            size = int(self.headers.get("content-length") or 0)
            body = json.loads(self.rfile.read(size)) if 0 < size <= 2000 else None
        except ValueError:
            body = None
        if not isinstance(body, dict):
            return self.reply(400, {"error": "That request was not in a form I understand."})
        if body.get("out"):
            return self.reply(200, {"ok": True}, self.cookie("", 0))
        if self.not_set_up():
            return
        who, now = self.headers.get("x-real-ip") or self.client_address[0], time.time()
        if len(_wrong) > 5000:
            _wrong.clear()
        wrong = _wrong[who]
        while wrong and now - wrong[0] > WINDOW:
            wrong.popleft()
        if len(wrong) >= TRIES:
            return self.reply(429, {"error": "Too many tries. Wait 15 minutes."})
        if not hmac.compare_digest(str(body.get("password")).strip().encode("utf-8", "replace"), password().encode()):
            wrong.append(now)
            return self.reply(401, {"error": "That is not the password."})
        _wrong.pop(who, None)
        until = str(int(now) + SIGNED_IN)
        self.reply(200, {"ok": True}, self.cookie(f"{until}.{sign(until)}", SIGNED_IN))

    def not_set_up(self):
        missing = Store(self.headers).missing()
        if missing:
            names = sorted(k for k in os.environ if "BLOB" in k or "IDEAS" in k)  # names only, never values
            print(f"ideas: not set up: needs {missing}, has {names}", file=sys.stderr, flush=True)
            where = "Preview" if os.environ.get("VERCEL_ENV") == "preview" else "Production"
            self.reply(503, {"error": f"The list is not set up yet. In Vercel, {where} still needs {' and '.join(missing)}, "
                                      "and then a new deployment."})
        return bool(missing)

    def for_owner(self, run):
        if self.not_set_up():
            return
        try:
            jar = SimpleCookie(self.headers.get("cookie", ""))
        except CookieError:
            jar = {}
        if not self.same_site() or "ideas" not in jar or not pass_is_good(jar["ideas"].value):
            return self.reply(401, {"error": "Please sign in."})
        query = {k: v[0] for k, v in parse_qs(urlsplit(self.path).query).items()}
        if "key" in query and not KEY.fullmatch(query["key"]):
            return self.reply(400, {"error": "That is not an idea on the list."})
        try:
            run(Store(self.headers), query)
        except Exception as e:
            print(f"ideas: store failed: {type(e).__name__} {getattr(e, 'code', '')}", file=sys.stderr, flush=True)
            self.reply(502, {"error": "The store isn't answering. Try again in a moment."})

    def same_site(self):
        origin = self.headers.get("origin")
        return not origin or urlsplit(origin).netloc == self.headers.get("x-forwarded-host", self.headers.get("host"))

    def cookie(self, value, age):
        return f"ideas={value}; Max-Age={age}; Path=/api/ideas; HttpOnly; Secure; SameSite=Strict"

    def reply(self, status, obj, cookie=None):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json; charset=utf-8")
        self.send_header("content-length", str(len(body)))
        self.send_header("cache-control", "no-store")
        self.send_header("x-content-type-options", "nosniff")
        if cookie:
            self.send_header("set-cookie", cookie)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):  # the default logs addresses
        pass
