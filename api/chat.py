"""GET /api/chat: says whether the key is on a paid plan and whether app ideas are saved, for the privacy notice.
POST /api/chat: the AI twin. With mode "build" it writes a small app. Streams one JSON object per line.

{"t":"guard"}   what the guard thought       {"t":"recall"}  the notes found, with scores
{"t":"why"}     why the model failed, previews only
{"t":"start"}   a build has begun
{"t":"tool"}    a form or button for the page to show
{"t":"web"}     a web search has started       {"t":"sources"} its links and Google's search suggestions
{"t":"text"}    a piece of the answer        {"t":"done"}    timing, tokens, follow-ups

Settings, in Vercel under Environment Variables and never in this repository:
GEMINI_API_KEY  from aistudio.google.com/apikey. Without it, the twin answers from its notes word for word.
GEMINI_PAID     set to 1 once the key's Google project has billing turned on. See FREE_TIER_EXCLUDES.
TWIN_EXTRAS     set to 1 to turn on the app builder and web search. They are always on in previews.
TWIN_BUILDS     optional: apps built per visitor a day, for everyone a day, and for everyone a month. 1,5,30 if unset.
TWIN_BUILD_MODEL  optional: the same as TWIN_MODEL, for the app builder.
TWIN_MODEL      optional: Gemini model names to try in order, separated by commas.
IDEAS_PASSWORD  opens the private list of app ideas. See _store.py and ideas.py.
"""
import ipaddress
import json
import os
import re
import sys
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler
from urllib.error import HTTPError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _notes import NOTES  # noqa: E402
from _brain import (TOOLS, build, clean_args, follow_ups, from_notes, guard, is_wish, recall, search_text,  # noqa: E402
                    tool_for, wish_answer)
from _store import KEEP_DAYS, Allowance, Store, add, find_page  # noqa: E402
from _studio import BUILD, SEARCH, build_messages  # noqa: E402

# Each model has its own free allowance, so the second one takes over when the first runs out.
MODELS = os.environ.get("TWIN_MODEL") or "gemini-3.5-flash-lite,gemini-3.1-flash-lite"
# Builds need more care: about 2 to 5 US cents each at December 2026 prices.
BUILD_MODELS = os.environ.get("TWIN_BUILD_MODEL") or "gemini-3.8-flash,gemini-3.5-flash-lite"
MAX_IDEA = 400
# A build is about 4 US cents, so 30 a month use a bit over half of the 200 rupee limit set at Google
BUILDS = "1,5,30"
API = "https://generativelanguage.googleapis.com/v1beta/models/"

# Google's terms allow only paid use for visitors in the EEA, Switzerland and the UK
# (ai.google.dev/gemini-api/terms). On the free tier they get the notes, and nothing goes to Google.
FREE_TIER_EXCLUDES = set("AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE "
                         "IS LI NO CH GB".split())
MAX_CHAT, MAX_JOB, MAX_TURNS, MAX_BODY = 600, 6000, 8, 40_000

# Limits per visitor and overall. They live in memory, so each running copy of the function
# counts on its own. Google's own limits are the hard stop.
LIMITS = [(60, 8), (86_400, 30)]
DAILY_TOTAL = 150
# These have daily limits of their own: (per visitor, overall). Builds are counted in the store: see Allowance.
EXTRA_LIMITS = {"search": (5, 20), "save": (10, 25)}
# 25 saves a day is about 1,500 of the 2,000 writes a month that Vercel's free plan allows, and counting builds takes
# up to 300. Past 2,000, Vercel closes the store for 30 days.
_seen = defaultdict(deque)


def paid():
    return os.environ.get("GEMINI_PAID") == "1"


def extras():
    return os.environ.get("TWIN_EXTRAS") == "1" or os.environ.get("VERCEL_ENV") == "preview"


def offered_tools():
    """Google only offers its search on the paid plan."""
    return [t for t in TOOLS if t not in ("build_app", "web_search") or extras() and (t == "build_app" or paid())]


def build_limits():
    try:
        each, daily, monthly = (max(0, int(n)) for n in (os.environ.get("TWIN_BUILDS") or BUILDS).split(","))
    except ValueError:
        each, daily, monthly = (int(n) for n in BUILDS.split(","))
    return each, daily, monthly


def household(address):
    """One IPv6 connection has countless addresses that share their first half."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return address
    return str(ipaddress.ip_network((ip, 64), strict=False)) if ip.version == 6 else address


def spent(kind, who):
    """Count one use of an extra. True if the day's allowance is already gone."""
    now = time.time()
    queues = [(_seen[f"{kind} {who}"], EXTRA_LIMITS[kind][0]), (_seen[f"{kind} *"], EXTRA_LIMITS[kind][1])]
    for q, _ in queues:
        while q and now - q[0] > 86_400:
            q.popleft()
    if any(len(q) >= most for q, most in queues):
        return True
    for q, _ in queues:
        q.append(now)
    return False


def too_many(who):
    now = time.time()
    if len(_seen) > 5000:
        _seen.clear()
    for key, limits in ((who, LIMITS), ("*", [(86_400, DAILY_TOTAL)])):
        q = _seen[key]
        while q and now - q[0] > 86_400:
            q.popleft()
        if any(sum(now - t < window for t in q) >= most for window, most in limits):
            return True
    _seen[who].append(now)
    _seen["*"].append(now)
    return False


def clean(body):
    """Validate the request. Returns (messages, match) or raises ValueError with a message for the visitor."""
    if not isinstance(body, dict):
        raise ValueError("That request was not in a form I understand.")
    match = body.get("mode") == "match"
    raw = body.get("messages")
    if not isinstance(raw, list) or not raw:
        raise ValueError("Ask me something first.")
    out = []
    for m in raw[-1:] if match else raw[-MAX_TURNS:]:
        if not isinstance(m, dict) or m.get("role") not in ("user", "assistant") or not isinstance(m.get("content"), str):
            raise ValueError("That request was not in a form I understand.")
        text = m["content"].strip()
        if text:
            out.append({"role": m["role"], "content": text})
    while out and out[0]["role"] != "user":
        out.pop(0)
    if not out or out[-1]["role"] != "user":
        raise ValueError("Ask me something first.")
    most = MAX_JOB if match else MAX_CHAT
    if len(out[-1]["content"]) > most:
        raise ValueError(f"That is a bit long for me. Please keep it under {most:,} characters.")
    for m in out[:-1]:
        m["content"] = m["content"][:1200]
    return out, match


def local_time(body):
    """The visitor's date and time in words, from their clock's offset in minutes."""
    offset = body.get("offset")
    if type(offset) is not int or abs(offset) > 840:
        return ""
    return (datetime.now(timezone.utc) + timedelta(minutes=offset)).strftime("%A %Y-%m-%d %H:%M")


def scrub(text):
    """Take out email addresses and phone numbers: visitors' contact details need not go to Google."""
    text = re.sub(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", "[email]", text)
    return re.sub(r"(?<![\w.])\+?\(?\d(?:[\s().-]{0,2}\d){9,14}(?!\w)", "[phone]", text)


def stream_gemini(model, body, key):
    """Yield pieces of text and any tool call, then the sources of a web search, then the token count."""
    request = Request(f"{API}{quote(model)}:streamGenerateContent?alt=sse", json.dumps(body).encode(),
                      {"content-type": "application/json", "x-goog-api-key": key})
    usage, reason, sources, suggestions = {}, None, [], ""
    with urlopen(request, timeout=25) as response:
        for line in response:
            if not line.startswith(b"data:"):
                continue
            chunk = json.loads(line[5:])
            usage = chunk.get("usageMetadata") or usage
            reason = (chunk.get("promptFeedback") or {}).get("blockReason") or reason
            for candidate in (chunk.get("candidates") or [])[:1]:
                reason = candidate.get("finishReason") or reason
                found = candidate.get("groundingMetadata") or {}
                suggestions = (found.get("searchEntryPoint") or {}).get("renderedContent") or suggestions
                for c in found.get("groundingChunks") or []:
                    web = c.get("web") or {}
                    if str(web.get("uri")).startswith("https://") and web["uri"] not in [s["url"] for s in sources]:
                        sources.append({"url": web["uri"], "title": web.get("title") or "Source"})
                for part in (candidate.get("content") or {}).get("parts") or []:
                    if part.get("text") and not part.get("thought"):
                        yield part["text"]
                    call = part.get("functionCall") or {}
                    if call.get("name") in TOOLS:
                        yield {"tool": call["name"], "args": clean_args(call["name"], call.get("args"))}
    if reason not in ("STOP", "MAX_TOKENS"):
        raise RuntimeError(f"stopped: {reason}")
    if sources or suggestions:
        yield {"sources": sources, "suggestions": suggestions}
    yield {"tokens": usage.get("totalTokenCount", 0), "cut": reason == "MAX_TOKENS"}


def clean_build(body):
    """Validate a build request. Returns the idea. Finished apps are never changed here: see DEMO in _brain.py."""
    idea = body.get("idea") or ""
    if not isinstance(idea, str) or body.get("html") or body.get("change"):
        raise ValueError("That request was not in a form I understand.")
    if not idea.strip():
        raise ValueError("Tell me what to build first.")
    if len(idea.strip()) > MAX_IDEA:
        raise ValueError(f"Please keep it under {MAX_IDEA} characters.")
    return idea.strip()


def clean_app(body):
    """The app this visitor had built, or the idea there was no build left for. None if there is neither."""
    app = body.get("app")
    if not isinstance(app, dict) or not isinstance(app.get("idea"), str) or not app["idea"].strip() or not extras():
        return None
    title = app.get("title")
    return {"idea": scrub(app["idea"].strip()[:MAX_IDEA]), "title": scrub(title.strip()[:80]) if isinstance(title, str) else ""}


def ask_model(system, messages, key, limit, thinking="MINIMAL", tools=None, models=None):
    """Try each model in turn. Once one has started to answer, stay with it."""
    body = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
                     for m in messages],
        "generationConfig": {"maxOutputTokens": limit, "thinkingConfig": {"thinkingLevel": thinking}},
        "store": False,  # keep visitors' chats out of the Google project's logs
    }
    if tools:
        body["tools"] = tools
    models = [m.strip() for m in (models or MODELS).split(",") if m.strip()]
    for i, model in enumerate(models):
        started = False
        try:
            for piece in stream_gemini(model, body, key):
                started = True
                yield piece
            return
        except Exception:
            if started or i == len(models) - 1:
                raise


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.reply(200, {"paid": paid(), "extras": extras(),
                         "saves": KEEP_DAYS if extras() and Store(self.headers).ready() else 0})

    def do_POST(self):
        start = time.time()
        origin = self.headers.get("origin")
        if origin and urlsplit(origin).netloc != self.headers.get("x-forwarded-host", self.headers.get("host")):
            return self.fail(403, "I only talk on Bhavesh's own site.")
        try:
            size = int(self.headers.get("content-length") or 0)
            if not 0 < size <= MAX_BODY:
                raise ValueError("That is a bit long for me.")
            body = json.loads(self.rfile.read(size))
            building = isinstance(body, dict) and body.get("mode") == "build"
            if building and not extras():
                raise ValueError("The app builder is switched off.")
            if building:
                idea = clean_build(body)
            else:
                messages, match = clean(body)
                app = None if match else clean_app(body)
        except ValueError as e:  # includes bad JSON
            bad_json = isinstance(e, (json.JSONDecodeError, UnicodeDecodeError))
            return self.fail(400, "That request was not in a form I understand." if bad_json else str(e))
        who = self.headers.get("x-real-ip") or self.client_address[0]
        if too_many(who):
            return self.fail(429, "I need a breather: that is a lot of questions. Try again in a minute, or email the real me.")
        if building:
            return self.build_app(idea, who, start, body)

        question = messages[-1]["content"]
        trick = None if match else guard(question)
        hits = recall(question if match else search_text(messages))
        # One app each, and it stays as it is: after that the twin talks about the real thing
        tools = [] if match else [t for t in offered_tools() if not (app and t == "build_app")]
        self.start_stream()
        self.send({"t": "guard", "trick": trick})
        self.send({"t": "recall", "hits": [
            {"id": n["id"], "title": n["title"], "score": s} for n, s in hits],
            "proofs": {n["id"]: [n["title"], *n["proof"]] for n in NOTES}})

        first, usage, said, live, tool = None, {}, "", True, None
        try:
            key = self.key()
            safe = [{**m, "content": scrub(m["content"])} for m in messages]
            # Short answers from given notes: speed matters more than long thought
            for piece in ask_model(*build(safe, hits or (recall(app["idea"], 2) if app else []), trick, match, local_time(body), tools, app), key, 1400 if match else 800,
                                   tools=tools and [{"functionDeclarations": [TOOLS[t]["declaration"] for t in tools]}]):
                if isinstance(piece, dict) and "tool" in piece:
                    tool = tool or piece
                elif isinstance(piece, dict):
                    usage = piece
                else:
                    first = first or time.time()
                    said += piece
                    self.send({"t": "text", "text": piece})
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception as e:
            self.report(e)
            live = False
        # The model sometimes talks about a form without opening it, so a plain request opens it anyway
        wanted = not (tool or match or trick or (said and not live)) and tool_for(question, tools)
        if wanted:
            tool = {"tool": wanted, "args": {"idea": question} if wanted == "build_app" else {}}
        wish = bool(app) and not trick and ("[[wish]]" in said or not said and not tool and is_wish(question, app))
        if not live and not said and not tool:
            self.send({"t": "text", "text": wish_answer(app) if wish else from_notes(hits, trick, match, question)})
        if wish and app["title"]:
            self.keep(app["idea"], who, body, "asked", change=question)
        if tool and tool["tool"] == "web_search":
            more = self.search_web(tool["args"].get("query") or question, who, key)
            usage["tokens"] = usage.get("tokens", 0) + more
        elif tool:
            if not said:
                self.send({"t": "text", "text": TOOLS[tool["tool"]]["say"]})
            self.send({"t": "tool", "name": tool["tool"], "args": tool["args"]})
        self.send({"t": "done", "live": live, "ms": round((time.time() - start) * 1000),
                   "first_ms": round((first - start) * 1000) if first else None,
                   "tokens": usage.get("tokens", 0), "wish": wish,
                   "next": [] if match else follow_ups(hits)})

    def key(self):
        key = os.environ.get("GEMINI_API_KEY", "").strip()
        if not key:
            raise RuntimeError("GEMINI_API_KEY is not set")
        if self.headers.get("x-vercel-ip-country") in FREE_TIER_EXCLUDES and not paid():
            raise RuntimeError("free tier not allowed in this country")
        return key

    def report(self, e):
        """Log the kind of failure only, never what the visitor wrote."""
        why = f"{type(e).__name__} {getattr(e, 'code', '')}".strip()
        detail = e.read().decode("utf-8", "replace") if isinstance(e, HTTPError) else e
        print(f"twin: model unavailable: {why}", file=sys.stderr, flush=True)
        if os.environ.get("VERCEL_ENV") == "preview":  # the full reason, on preview sites only
            self.send({"t": "why", "why": why, "detail": str(detail)[:500]})

    def search_web(self, query, who, key):
        """Google's terms: show the answer unchanged, with its search suggestions, and nothing mixed in."""
        self.send({"t": "web", "query": scrub(query)})
        said, tokens = "", 0
        try:
            if spent("search", who):
                raise RuntimeError("search allowance used")
            for piece in ask_model(SEARCH, [{"role": "user", "content": scrub(query)}], key, 700, tools=[{"googleSearch": {}}]):
                if isinstance(piece, str):
                    said += piece
                    self.send({"t": "text", "text": piece})
                elif "sources" in piece:
                    self.send({"t": "sources", **piece})
                else:
                    tokens = piece.get("tokens", 0)
        except (BrokenPipeError, ConnectionResetError):
            raise
        except Exception as e:
            self.report(e)
            if not said:
                self.send({"t": "text", "text": "I tried to look that up, but the search isn't answering right now."})
        return tokens

    def build_app(self, idea, who, start, body):
        allowance = Allowance(Store(self.headers), household(who), build_limits())
        try:
            full = allowance.claim()
        except Exception as e:  # without a count there is no limit, so nothing is built
            print(f"twin: builds not counted: {type(e).__name__} {getattr(e, 'code', '')}", file=sys.stderr, flush=True)
            full = "count"
        if full:
            self.keep(idea, who, body, "limit")
            return self.reply(429, {"error": "That is all the building I can do for now. The real me can take it from here.",
                                    "full": full})
        self.start_stream()
        live, usage, said = True, {}, ""
        try:
            self.send({"t": "start"})
            for piece in ask_model(BUILD, build_messages(scrub(idea)), self.key(), 16_000,
                                   "LOW", models=BUILD_MODELS):
                if isinstance(piece, str):
                    said += piece
                    self.send({"t": "text", "text": piece})
                else:
                    usage = piece
        except (BrokenPipeError, ConnectionResetError):
            self.keep(idea, who, body, "left")
            return
        except Exception as e:
            self.report(e)
            live = False
        live = live and not usage.get("cut")
        html = find_page(said) if live else ""
        declined = live and said.strip() and "<html" not in said.lower()
        if not html:
            try:
                allowance.give_back(unspent=bool(declined or not said))
            except Exception as e:
                print(f"twin: build not given back: {type(e).__name__} {getattr(e, 'code', '')}", file=sys.stderr, flush=True)
        key = self.keep(idea, who, body, "built" if html else "declined" if declined else "failed", html)
        self.send({"t": "done", "live": live, "ms": round((time.time() - start) * 1000),
                   "tokens": usage.get("tokens", 0), "key": key})

    def keep(self, idea, who, body, outcome, html="", change=""):
        """Put the idea on Bhavesh's private list, if the visitor was told so. Never gets in the visitor's way."""
        store = Store(self.headers)
        if body.get("told") is not True or not store.ready() or spent("save", who):
            return None
        try:
            return add(store, body.get("key"), scrub(idea), scrub(change), outcome, html)
        except Exception as e:
            print(f"twin: idea not saved: {type(e).__name__} {getattr(e, 'code', '')}", file=sys.stderr, flush=True)

    def start_stream(self):
        self.send_response(200)
        self.send_header("content-type", "application/x-ndjson; charset=utf-8")
        self.send_header("cache-control", "no-store")
        self.send_header("x-accel-buffering", "no")
        self.end_headers()

    def send(self, obj):
        self.wfile.write((json.dumps(obj, ensure_ascii=False) + "\n").encode())
        self.wfile.flush()

    def fail(self, status, message):
        self.reply(status, {"error": message})

    def reply(self, status, obj):
        body = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):  # the default logs visitor addresses
        pass
