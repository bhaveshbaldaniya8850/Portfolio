"""A stand-in for Vercel Blob: only the calls _store.py makes, kept in memory."""
import hashlib
import io
import json
from urllib.error import HTTPError
from urllib.parse import parse_qs, unquote, urlsplit


def etag(data):
    return '"' + hashlib.md5(data).hexdigest() + '"'


class FakeBlob:
    def __init__(self):
        self.files, self.requests, self.down = {}, [], False

    def urlopen(self, request, timeout):
        self.requests.append(request)
        url, method = urlsplit(request.full_url), request.get_method()
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        if self.down:
            raise HTTPError(request.full_url, 503, "down", {}, io.BytesIO(b"{}"))
        if url.netloc.endswith(".private.blob.vercel-storage.com"):
            name = unquote(url.path)[1:]
            if name not in self.files:
                raise HTTPError(request.full_url, 404, "gone", {}, io.BytesIO(b""))
            return io.BytesIO(self.files[name])
        answer = {}
        if method == "PUT":
            name, old = query["pathname"], request.get_header("X-if-match")
            if old and (name not in self.files or etag(self.files[name]) != old):
                raise HTTPError(request.full_url, 412, "changed", {}, io.BytesIO(b"{}"))
            if name in self.files and request.get_header("X-allow-overwrite") != "1":
                raise HTTPError(request.full_url, 400, "exists", {}, io.BytesIO(b"{}"))
            self.files[query["pathname"]] = request.data
        elif method == "POST" and url.path.endswith("/delete"):
            for name in json.loads(request.data)["urls"]:
                self.files.pop(name, None)
        elif "url" in query:
            if query["url"] not in self.files:
                raise HTTPError(request.full_url, 404, "gone", {}, io.BytesIO(b"{}"))
            answer = {"etag": etag(self.files[query["url"]])}
        else:
            names = sorted(n for n in self.files if n.startswith(query["prefix"]) and n > query.get("cursor", ""))
            page = names[:int(query["limit"])]
            more = len(names) > len(page)
            answer = {"blobs": [{"pathname": n} for n in page], "hasMore": more, "cursor": page[-1] if more else None}
        return io.BytesIO(json.dumps(answer).encode())
