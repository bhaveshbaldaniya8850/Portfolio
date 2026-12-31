"""The private list of app ideas: saving, signing in, reading and deleting."""
import io
import json
import os
import sys
import threading
import time
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "api"), os.path.join(ROOT, "tests")]
import _store  # noqa: E402
import chat  # noqa: E402
import ideas  # noqa: E402
from fake_blob import FakeBlob  # noqa: E402

WORD = "correct horse battery"
PAGE = "<!doctype html><html><title>Tip Pal</title><body>hi</body></html>"
ON = {"IDEAS_PASSWORD": WORD, "BLOB_READ_WRITE_TOKEN": "vercel_blob_rw_StOre1_secret", "GEMINI_API_KEY": "k",
      "TWIN_EXTRAS": "1", "VERCEL_ENV": "production"}


class Ideas(unittest.TestCase):
    def setUp(self):
        chat._seen.clear()
        _store._memory.clear()
        ideas._wrong.clear()
        self.blob = FakeBlob()
        for p in (mock.patch.dict(os.environ, {**ON, "TWIN_BUILDS": "20,20,20"}), mock.patch.object(_store, "urlopen", self.blob.urlopen)):
            p.start()
            self.addCleanup(p.stop)
        os.environ.pop("BLOB_STORE_ID", None)
        self.ports = {}
        for name, module in (("chat", chat), ("ideas", ideas)):
            server = ThreadingHTTPServer(("127.0.0.1", 0), module.handler)
            threading.Thread(target=server.serve_forever, args=(.02,), daemon=True).start()
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
            self.ports[name] = server.server_port

    def call(self, name, method, query="", body=None, **headers):
        c = HTTPConnection("127.0.0.1", self.ports[name])
        c.request(method, f"/api/{name}{query}", None if body is None else json.dumps(body), headers)
        r = c.getresponse()
        text = r.read().decode()
        c.close()
        self.cookie = r.getheader("set-cookie")
        return r.status, text

    def make(self, idea="a tip splitter", reply=PAGE, reason="STOP", told=True, **extra):
        def gemini(request, timeout):
            return io.BytesIO(b"data: " + json.dumps({"candidates": [
                {"content": {"parts": [{"text": reply}]}, "finishReason": reason}]}).encode() + b"\n")
        with mock.patch.object(chat, "urlopen", gemini):
            status, text = self.call("chat", "POST", body={"mode": "build", "idea": idea, "told": told, **extra})
        return json.loads(text.splitlines()[-1])

    def wish(self, text, reply, title="Tip Pal", **extra):
        self.sent = []

        def gemini(request, timeout):
            self.sent.append(request.data.decode())
            return io.BytesIO(b"data: " + json.dumps({"candidates": [
                {"content": {"parts": [{"text": reply}]}, "finishReason": "STOP"}]}).encode() + b"\n")
        with mock.patch.object(chat, "urlopen", gemini):
            text = self.call("chat", "POST", body={"messages": [{"role": "user", "content": text}], "told": True,
                                                   "app": {"idea": "a tip splitter", "title": title}, **extra})[1]
        return [json.loads(line) for line in text.splitlines()]

    def kept(self):
        return {n: json.loads(f) for n, f in self.blob.files.items() if n.startswith("live/")}

    def count(self):
        [found] = [json.loads(f) for n, f in self.blob.files.items() if n.startswith("live-counts/")]
        return found

    def sign_in(self):
        self.assertEqual(self.call("ideas", "POST", body={"password": WORD})[0], 200)
        return {"cookie": self.cookie.split(";")[0]}

    def listed(self, **headers):
        return json.loads(self.call("ideas", "GET", **headers)[1])["ideas"]

    def test_an_idea_and_its_wishes_become_one_entry(self):
        done = self.make("a tip splitter, mail jo@acme.com or +91 98765 43210")
        self.assertTrue(done["live"])
        events = self.wish("make it blue", "Blue like dusk? [[wish]]", key=done["key"])
        self.assertTrue(events[-1]["wish"])
        self.assertNotIn("tool", [e["t"] for e in events])
        self.assertEqual(len(self.sent), 1)  # one short answer, and no build
        self.assertNotIn("build_app", self.sent[0])
        # The real model often leaves the marker out
        self.assertTrue(self.wish("make the lyrics show line by line while a song plays", "Karaoke!", title="")[-1]["wish"])
        for other in ("Where did you study?", "What did you build with MCP?", "thanks!"):
            self.assertFalse(self.wish(other, "Sure.")[-1]["wish"], other)
        self.assertFalse(self.wish("where did you study?", "At TEC. [[education]]", key=done["key"])[-1]["wish"])
        me = self.sign_in()
        [idea] = self.listed(**me)
        self.assertEqual((idea["idea"], idea["title"], idea["outcome"], idea["app"]),
                         ("a tip splitter, mail [email] or [phone]", "Tip Pal", "built", True))
        self.assertEqual(idea["changes"], [{"text": "make it blue", "outcome": "asked"}])
        self.assertNotIn("html", idea)
        self.assertEqual(json.loads(self.call("ideas", "GET", f"?key={idea['key']}", **me)[1])["html"], PAGE)
        put = next(r for r in self.blob.requests if r.get_method() == "PUT" and "live%2F" in r.full_url)
        self.assertEqual((put.get_header("X-vercel-blob-access"), put.get_header("X-ttl-days")), ("private", "60"))

    def test_a_finished_app_is_never_built_again(self):
        for extra in ({"html": PAGE, "change": "blue"}, {"change": "blue"}, {"html": PAGE}):
            self.assertIn("error", self.make(**extra))
        self.assertEqual(self.blob.files, {})

    def test_wishes_are_answered_without_a_model(self):
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": ""}):
            events = self.wish("make the buttons bigger", "")
            self.assertIn("Tip Pal stays as it is", "".join(e.get("text", "") for e in events))
            self.assertTrue(events[-1]["wish"])
            self.assertFalse(self.wish("What did you build with MCP?", "")[-1]["wish"])
            self.assertTrue(self.wish("a tip splitter", "", title="")[-1]["wish"])

    def test_one_app_each_however_often_they_come_back(self):
        with mock.patch.dict(os.environ, {"TWIN_BUILDS": "1,3,4"}):
            build = self.call_build
            self.assertEqual(build("2001:db8:1:2::1"), "")
            chat._seen.clear()  # as if another copy of the function answered
            _store._memory.clear()
            self.assertEqual(build("2001:db8:1:2::1"), "visitor")
            self.assertEqual(build("2001:db8:1:2:9::7"), "visitor")  # the same connection, another address
            self.assertEqual([build(f"10.0.0.{n}") for n in range(3)], ["", "", "day"])
            self.assertNotIn("2001:db8", json.dumps(self.count()))
            with mock.patch.object(_store, "datetime") as clock:
                clock.now.return_value.strftime.return_value = self.count()["day"][:8] + "00"  # another day, the same month
                self.assertEqual([build(f"10.0.0.{n}") for n in range(3)], ["", "month", "month"])

    def call_build(self, ip, reply=PAGE, reason="STOP"):
        call = self.call
        with mock.patch.object(self, "call", lambda *a, **k: call(*a, **k, **{"x-real-ip": ip})):
            return self.make(reply=reply, reason=reason).get("full", "")

    def test_a_build_that_came_to_nothing_can_be_tried_again(self):
        with mock.patch.dict(os.environ, {"TWIN_BUILDS": "1,9,9"}):
            self.assertEqual(self.call_build("1.1.1.1", "I'd rather not."), "")
            self.assertEqual((self.count()["month"], self.count()["starts"]), (0, 1))
            self.assertEqual(self.call_build("1.1.1.1", "<html>", "MAX_TOKENS"), "")  # this one cost money
            self.assertEqual(self.count()["month"], 1)
            self.assertEqual([self.call_build("1.1.1.1") for _ in range(2)], ["", "visitor"])
            self.assertEqual([self.call_build("2.2.2.2", "No.") for _ in range(4)], ["", "", "", "visitor"])

    def test_two_at_once_cannot_take_the_last_build(self):
        from concurrent.futures import ThreadPoolExecutor
        store = _store.Store({})
        with ThreadPoolExecutor(4) as pool:
            got = list(pool.map(lambda n: _store.Allowance(store, str(n), (1, 2, 9)).claim(), range(4)))
        self.assertEqual(sorted(got), ["", "", "day", "day"])

    def test_clearing_the_list_does_not_reset_the_count(self):
        self.make()
        self.call("ideas", "DELETE", "?all=1", **self.sign_in())
        self.assertEqual((self.kept(), self.count()["month"]), ({}, 1))

    def test_what_is_kept_when_no_app_is_made(self):
        for idea, reply, reason, want in (("bank login", "I can't build that.", "STOP", "declined"),
                                          ("huge", "<html>", "MAX_TOKENS", "failed"), ("bad", "", "SAFETY", "failed")):
            self.make(idea, reply, reason)
            newest = self.listed(**self.sign_in())
            self.assertIn((idea, want, False), [(i["idea"], i["outcome"], i["app"]) for i in newest])
        with mock.patch.dict(os.environ, {"TWIN_BUILDS": "0,0,0"}):
            self.make("one too many")
        self.assertIn(("one too many", "limit"), [(i["idea"], i["outcome"]) for i in self.listed(**self.sign_in())])

    def test_nothing_is_kept_unless_the_visitor_was_told_and_the_list_works(self):
        self.make(told=False)
        self.make(told="yes")
        for off in ({"IDEAS_PASSWORD": ""}, {"IDEAS_PASSWORD": "short"}, {"BLOB_READ_WRITE_TOKEN": ""}):
            with mock.patch.dict(os.environ, off):
                self.make()
                self.assertEqual(json.loads(self.call("chat", "GET")[1])["saves"], 0)
                self.assertEqual(self.call("ideas", "POST", body={"password": off.get("IDEAS_PASSWORD", WORD)})[0], 503)
                status, text = self.call("ideas", "GET")
                self.assertEqual((status, "IDEAS_PASSWORD" in text, "Blob store" in text),
                                 (503, "IDEAS_PASSWORD" in off, "BLOB_READ_WRITE_TOKEN" in off))
        self.assertEqual(self.kept(), {})
        self.assertEqual(json.loads(self.call("chat", "GET")[1])["saves"], 60)

    def test_a_broken_store_builds_nothing_but_the_twin_still_talks(self):
        self.blob.down = True
        self.assertEqual(self.make()["full"], "count")  # no count, no limit
        self.assertTrue(self.wish("make it blue", "Lovely. [[wish]]")[-1]["wish"])
        self.assertEqual(self.call("ideas", "GET", **self.sign_in())[0], 502)

    def test_saving_stops_before_the_free_plan_runs_out(self):
        with mock.patch.dict(chat.EXTRA_LIMITS, save=(2, 25)):
            for _ in range(4):
                self.make()
        self.assertEqual(len(self.kept()), 2)

    def test_a_visitor_cannot_choose_where_to_write(self):
        key = self.make()["key"]
        for bad in ("../../x", key + "/../y", 5, "0" * 13 + "-" + "f" * 32):
            chat._seen.clear()  # this is about keys, not about the daily limits
            self.wish("make it blue", "Sure. [[wish]]", key=bad)
        self.assertEqual(len(self.kept()), 5)
        self.assertTrue(all(_store.KEY.fullmatch(n[5:-5]) for n in self.kept()))

    def test_only_bhavesh_gets_in(self):
        key = self.make()["key"]
        later = str(int(time.time()) + 999)
        for cookie in ("", "ideas=", "ideas=x", f"ideas={later}", f"ideas={later}.", f"ideas={later}.{'0' * 64}",
                       f"ideas=1.{ideas.sign('1')}"):
            for method, query in (("GET", ""), ("GET", f"?key={key}"), ("DELETE", f"?key={key}"), ("DELETE", "?all=1")):
                self.assertEqual(self.call("ideas", method, query, cookie=cookie)[0], 401, (cookie, method))
        me = self.sign_in()
        for part in ("HttpOnly", "Secure", "SameSite=Strict"):
            self.assertIn(part, self.cookie)
        self.assertEqual(self.call("ideas", "GET", origin="https://evil.example", **me)[0], 401)
        self.assertEqual(self.call("ideas", "GET", "?key=../x", **me)[0], 400)
        with mock.patch.dict(os.environ, IDEAS_PASSWORD="another long password"):
            self.assertEqual(self.call("ideas", "GET", **me)[0], 401)
        self.assertEqual(len(self.kept()), 1)

    def test_guessing_is_slowed_down(self):
        codes = [self.call("ideas", "POST", body={"password": "guess"})[0] for _ in range(9)]
        self.assertEqual(codes, [401] * 8 + [429])

    def test_delete_and_pages(self):
        for i in range(23):
            _store.add(_store.Store({}), None, f"idea {i}", "", "built", PAGE)
            time.sleep(.002)
        me = self.sign_in()
        page = json.loads(self.call("ideas", "GET", **me)[1])
        self.assertEqual([i["idea"] for i in page["ideas"]][:2] + [len(page["ideas"])], ["idea 22", "idea 21", 20])
        rest = json.loads(self.call("ideas", "GET", f"?cursor={page['cursor']}", **me)[1])
        self.assertEqual((len(rest["ideas"]), rest["cursor"]), (3, None))
        self.assertEqual(self.call("ideas", "DELETE", f"?key={page['ideas'][0]['key']}", **me)[0], 200)
        self.assertEqual(self.listed(**me)[0]["idea"], "idea 21")
        self.assertEqual(self.call("ideas", "DELETE", "?all=1", **me)[0], 200)
        self.assertEqual(self.blob.files, {})

    def test_works_with_the_short_lived_token_too(self):
        with mock.patch.dict(os.environ, BLOB_READ_WRITE_TOKEN="", BLOB_STORE_ID="store_AbC"):
            self.assertFalse(_store.Store({}).ready())
            store = _store.Store({"x-vercel-oidc-token": "t"})
            self.assertTrue(store.ready())
            store.keys()
        sent = self.blob.requests[-1]
        self.assertEqual((sent.get_header("Authorization"), sent.get_header("X-vercel-blob-store-id")), ("Bearer t", "AbC"))


if __name__ == "__main__":
    unittest.main()
