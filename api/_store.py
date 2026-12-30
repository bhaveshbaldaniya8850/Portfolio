"""The private list of app ideas, kept in a private Vercel Blob store. Uses only the standard library.

Saving is on only when a store is connected to the project and IDEAS_PASSWORD is set, so that nothing is
kept that Bhavesh could not read and delete. Vercel sets the store's own variables when it is connected.
Each idea is one JSON file. Vercel deletes it KEEP_DAYS after its last change.
"""
import json
import os
import re
import secrets
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

KEEP_DAYS = 60  # each 60 days started costs one more of the 2,000 free writes a month
MIN_PASSWORD = 16
API = "https://vercel.com/api/blob"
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
        try:
            # cache=0 skips Vercel's cache, which can be a minute behind
            return json.loads(self._send(
                "GET", f"https://{self.store.lower()}.private.blob.vercel-storage.com/{self.folder}{key}.json?cache=0"))
        except HTTPError as e:
            if e.code == 404:
                return None
            raise

    def keys(self, limit=20, cursor=""):
        """A page of keys, newest first, and where the next page starts."""
        query = {"prefix": self.folder, "limit": limit, **({"cursor": cursor} if cursor else {})}
        page = json.loads(self._send("GET", f"{API}/?{urlencode(query)}"))
        names = [b["pathname"].removeprefix(self.folder).removesuffix(".json") for b in page["blobs"]]
        return [n for n in names if KEY.fullmatch(n)], page.get("cursor") if page.get("hasMore") else None

    def delete(self, keys):
        self._send("POST", f"{API}/delete", json.dumps({"urls": [f"{self.folder}{k}.json" for k in keys]}).encode(),
                   {"content-type": "application/json"})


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
