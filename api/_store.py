"""The private list of app ideas and the count of apps built, kept in a private Vercel Blob store.
Uses only the standard library.

Saving is on only when a store is connected to the project and IDEAS_PASSWORD is set, so that nothing is
kept that Bhavesh could not read and delete. Vercel sets the store's own variables when it is connected.
Each idea is one JSON file. Vercel deletes it KEEP_DAYS after its last change.
"""
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

KEEP_DAYS = 60  # each 60 days started costs one more of the 2,000 free writes a month
MIN_PASSWORD = 16
API = "https://vercel.com/api/blob"
INDIA = timezone(timedelta(hours=5, minutes=30))  # a day and a month start at midnight for Bhavesh
KEY = re.compile(r"\d{13}-[0-9a-f]{32}")


def password():
    word = os.environ.get("IDEAS_PASSWORD", "").strip()
    return word if len(word) >= MIN_PASSWORD else ""


class Store:
    def __init__(self, headers):
        """headers: the visitor's request, where Vercel puts this function's own short-lived token."""
        token = os.environ.get("BLOB_READ_WRITE_TOKEN", "").strip()
        store = os.environ.get("BLOB_STORE_ID", "").strip()
        if token:
            store = (token.split("_") + [""] * 4)[3]
        elif store:
            token = headers.get("x-vercel-oidc-token") or os.environ.get("VERCEL_OIDC_TOKEN", "")
        self.token, self.store = token, store.removeprefix("store_")
        # Ideas typed on preview sites are our own tests, so they get a list of their own
        self.folder = "live/" if os.environ.get("VERCEL_ENV") == "production" else "test/"
        self.counts = self.folder.replace("/", "-counts/")  # outside the list, so clearing it resets no limit

    def missing(self):
        """What still has to be set up in Vercel, in words. Empty when the list works."""
        return ([] if self.token and self.store else ["a connected Blob store"]) + \
            ([] if password() else [f"IDEAS_PASSWORD with at least {MIN_PASSWORD} characters"])

    def ready(self):
        return not self.missing()

    def _send(self, method, url, data=None, headers=None, timeout=6):
        request = Request(url, data, {"authorization": f"Bearer {self.token}", "x-api-version": "13",
                                      "x-vercel-blob-store-id": self.store, **(headers or {})}, method=method)
        with urlopen(request, timeout=timeout) as response:
            return response.read()

    @staticmethod
    def new_key():
        """Counts down, because Vercel lists files by name and the newest idea should come first."""
        return f"{9_999_999_999_999 - int(time.time() * 1000):013d}-{secrets.token_hex(16)}"

    def write(self, key, record):
        self._send("PUT", f"{API}/?{urlencode({'pathname': f'{self.folder}{key}.json'})}",
                   json.dumps(record, ensure_ascii=False).encode(),
                   {"x-vercel-blob-access": "private", "x-add-random-suffix": "0", "x-allow-overwrite": "1",
                    "x-content-type": "application/json", "x-ttl-days": str(KEEP_DAYS)})

    def read(self, key):
        """One idea, or None if it is gone."""
        return self._read(f"{self.folder}{key}.json")

    def _read(self, name):
        try:
            # cache=0 skips Vercel's cache, which can be a minute behind
            return json.loads(self._send("GET", f"https://{self.store.lower()}.private.blob.vercel-storage.com/{name}?cache=0"))
        except HTTPError as e:
            if e.code == 404:
                return None
            raise

    def _version(self, name):
        """A file's etag, which changes with every write. Empty if there is no such file."""
        try:
            return json.loads(self._send("GET", f"{API}/?{urlencode({'url': name})}"))["etag"]
        except HTTPError as e:
            if e.code == 404:
                return ""
            raise

    def count(self, month, change):
        """Change the month's count of apps. Two copies of the function can't both win: the store refuses a write
        based on an old count, and then this reads it again. Returns what change returned."""
        name = f"{self.counts}{month}.json"
        for _ in range(5):
            etag = self._version(name)  # before the content: a write in between then makes ours fail, as it should
            count = self._read(name) or {} if etag else {}
            answer = change(count)
            if answer:  # refused, so there is nothing to write
                return answer
            try:
                self._send("PUT", f"{API}/?{urlencode({'pathname': name})}", json.dumps(count).encode(),
                           {"x-vercel-blob-access": "private", "x-add-random-suffix": "0", "x-content-type": "application/json",
                            **({"x-allow-overwrite": "1", "x-if-match": etag} if etag else {"x-allow-overwrite": "0"})})
                return answer
            except HTTPError as e:
                if e.code not in (400, 409, 412):
                    raise
                time.sleep(secrets.randbelow(200) / 1000)
        raise RuntimeError("the count kept changing")

    def keys(self, limit=20, cursor=""):
        """A page of keys, newest first, and where the next page starts."""
        query = {"prefix": self.folder, "limit": limit, **({"cursor": cursor} if cursor else {})}
        page = json.loads(self._send("GET", f"{API}/?{urlencode(query)}"))
        names = [b["pathname"].removeprefix(self.folder).removesuffix(".json") for b in page["blobs"]]
        return [n for n in names if KEY.fullmatch(n)], page.get("cursor") if page.get("hasMore") else None

    def delete(self, keys):
        self._send("POST", f"{API}/delete", json.dumps({"urls": [f"{self.folder}{k}.json" for k in keys]}).encode(),
                   {"content-type": "application/json"})


_memory = {}  # the count when no store is connected: each running copy of the function then has its own


class Allowance:
    """How many apps one visitor and all visitors together may have built. Counted in the store, so that a refresh,
    a private window or another running copy of the function changes nothing."""
    TRIES = 3  # builds one visitor may start a day, counting those that came to nothing

    def __init__(self, store, address, limits):
        """limits: (per visitor a day, overall a day, overall a month)"""
        self.store, self.limits = store, limits
        self.day = datetime.now(INDIA).strftime("%Y-%m-%d")
        # The address itself is not kept: only a code made from it, which changes every day
        self.who = hmac.new(password().encode() or b"-", f"{self.day} {address}".encode(), hashlib.sha256).hexdigest()[:16]

    def _count(self, change):
        def run(count):
            if count.get("day") != self.day:
                count.update(day=self.day, today=0, who={})
            return change(count, count["who"].setdefault(self.who, {"tries": 0, "built": 0}))
        if self.store.ready():
            return self.store.count(self.day[:7], run)
        return run(_memory.setdefault(self.day[:7], {}))

    def claim(self):
        """Take one build before it starts. Returns "" or whose allowance is used up: visitor, day or month."""
        each, daily, monthly = self.limits

        def change(count, mine):
            if mine["built"] >= each or mine["tries"] >= max(each, self.TRIES):
                return "visitor"
            if count["today"] >= daily:
                return "day"
            # The second part keeps ideas that are turned down from using up the store's free writes
            if count.get("month", 0) >= monthly or count.get("starts", 0) >= monthly * 5:
                return "month"
            mine["built"] += 1
            mine["tries"] += 1
            count["today"] += 1
            count["month"] = count.get("month", 0) + 1
            count["starts"] = count.get("starts", 0) + 1
            return ""
        return self._count(change)

    def give_back(self, unspent):
        """Nothing was built, so the visitor may try again. unspent: it cost next to nothing either."""
        def change(count, mine):
            mine["built"] = max(0, mine["built"] - 1)
            if unspent:
                count["today"] = max(0, count["today"] - 1)
                count["month"] = max(0, count.get("month", 0) - 1)
            return ""
        self._count(change)


def find_page(text):
    """The HTML document in the model's answer, or nothing if it is missing or unfinished."""
    found = re.search(r"(?:<!doctype html|<html).*</html>", text, re.I | re.S)
    return found.group(0) if found else ""


def add(store, key, idea, change, outcome, html):
    """Save a new idea, or a change to one that is on the list. Returns its key."""
    record = store.read(key) if change and isinstance(key, str) and KEY.fullmatch(key) else None
    if not record:
        key = store.new_key()
        record = {"at": int(time.time()), "idea": idea, "outcome": "earlier" if change else outcome,
                  "title": "", "html": "", "changes": []}
    if change:
        record["changes"] = (record["changes"] + [{"text": change, "outcome": outcome}])[-10:]
    if html:
        title = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
        record["title"] = title.group(1).strip()[:80] if title else ""
        record["html"] = html
    store.write(key, record)
    return key
