"""GET /api/chat: says whether the key is on a paid plan, for the privacy notice.
POST /api/chat: the AI twin. Streams one JSON object per line.

{"t":"guard"}   what the guard thought       {"t":"recall"}  the notes found, with scores
{"t":"why"}     why the model failed, previews only
{"t":"tool"}    a form or button for the page to show
{"t":"text"}    a piece of the answer        {"t":"done"}    timing, tokens, follow-ups

Settings, in Vercel under Environment Variables and never in this repository:
GEMINI_API_KEY  from aistudio.google.com/apikey. Without it, the twin answers from its notes word for word.
GEMINI_PAID     set to 1 once the key's Google project has billing turned on. See FREE_TIER_EXCLUDES.
TWIN_MODEL      optional: Gemini model names to try in order, separated by commas.
"""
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
from _brain import (TOOLS, build, clean_args, follow_ups, from_notes, guard, recall, search_text,  # noqa: E402
                    tool_for)

# Each model has its own free allowance, so the second one takes over when the first runs out.
MODELS = os.environ.get("TWIN_MODEL") or "gemini-3.5-flash-lite,gemini-3.1-flash-lite"
API = "https://generativelanguage.googleapis.com/v1beta/models/"

# Google's terms allow only paid use for visitors in the EEA, Switzerland and the UK
# (ai.google.dev/gemini-api/terms). On the free tier they get the notes, and nothing goes to Google.
FREE_TIER_EXCLUDES = set("AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE "
                         "IS LI NO CH GB".split())
MAX_CHAT, MAX_JOB, MAX_TURNS, MAX_BODY = 600, 6000, 8, 40_000

# Limits per visitor and overall. They live in memory, so each running copy of the function
# counts on its own. Google's own limits are the hard stop.
LIMITS = [(60, 8), (86_400, 60)]
DAILY_TOTAL = 600
_seen = defaultdict(deque)


def paid():
    return os.environ.get("GEMINI_PAID") == "1"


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
    """Yield pieces of text and any tool call, then the token count."""
    request = Request(f"{API}{quote(model)}:streamGenerateContent?alt=sse", json.dumps(body).encode(),
                      {"content-type": "application/json", "x-goog-api-key": key})
    usage, reason = {}, None
    with urlopen(request, timeout=12) as response:
        for line in response:
            if not line.startswith(b"data:"):
                continue
            chunk = json.loads(line[5:])
            usage = chunk.get("usageMetadata") or usage
            reason = (chunk.get("promptFeedback") or {}).get("blockReason") or reason
            for candidate in (chunk.get("candidates") or [])[:1]:
                reason = candidate.get("finishReason") or reason
                for part in (candidate.get("content") or {}).get("parts") or []:
                    if part.get("text") and not part.get("thought"):
                        yield part["text"]
                    call = part.get("functionCall") or {}
                    if call.get("name") in TOOLS:
                        yield {"tool": call["name"], "args": clean_args(call["name"], call.get("args"))}
    if reason not in ("STOP", "MAX_TOKENS"):
        raise RuntimeError(f"stopped: {reason}")
    yield {"tokens": usage.get("totalTokenCount", 0)}


def ask_model(system, messages, key, match):
    """Try each model in turn. Once one has started to answer, stay with it."""
    body = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
                     for m in messages],
        # Short answers from given notes: speed matters more than long thought
        "generationConfig": {"maxOutputTokens": 1400 if match else 800, "thinkingConfig": {"thinkingLevel": "MINIMAL"}},
        "store": False,  # keep visitors' chats out of the Google project's logs
    }
    if not match:
        body["tools"] = [{"functionDeclarations": [t["declaration"] for t in TOOLS.values()]}]
    models = [m.strip() for m in MODELS.split(",") if m.strip()]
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
        self.reply(200, {"paid": paid()})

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
            messages, match = clean(body)
        except ValueError as e:  # includes bad JSON
            bad_json = isinstance(e, (json.JSONDecodeError, UnicodeDecodeError))
            return self.fail(400, "That request was not in a form I understand." if bad_json else str(e))
        who = self.headers.get("x-real-ip") or self.client_address[0]
        if too_many(who):
            return self.fail(429, "I need a breather: that is a lot of questions. Try again in a minute, or email the real me.")

        question = messages[-1]["content"]
        trick = None if match else guard(question)
        hits = recall(question if match else search_text(messages))
        self.send_response(200)
        self.send_header("content-type", "application/x-ndjson; charset=utf-8")
        self.send_header("cache-control", "no-store")
        self.send_header("x-accel-buffering", "no")
        self.end_headers()
        self.send({"t": "guard", "trick": trick})
        self.send({"t": "recall", "hits": [
            {"id": n["id"], "title": n["title"], "score": s} for n, s in hits],
            "proofs": {n["id"]: [n["title"], *n["proof"]] for n in NOTES}})

        first, usage, said, live, tool = None, {}, "", True, None
        try:
            key = os.environ.get("GEMINI_API_KEY", "").strip()
            if not key:
                raise RuntimeError("GEMINI_API_KEY is not set")
            if self.headers.get("x-vercel-ip-country") in FREE_TIER_EXCLUDES and not paid():
                raise RuntimeError("free tier not allowed in this country")
            safe = [{**m, "content": scrub(m["content"])} for m in messages]
            for piece in ask_model(*build(safe, hits, trick, match, local_time(body)), key, match):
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
            # Log the kind of failure only, never what the visitor wrote.
            why = f"{type(e).__name__} {getattr(e, 'code', '')}".strip()
            detail = e.read().decode("utf-8", "replace") if isinstance(e, HTTPError) else e
            print(f"twin: model unavailable: {why}", file=sys.stderr, flush=True)
            if os.environ.get("VERCEL_ENV") == "preview":  # the full reason, on preview sites only
                self.send({"t": "why", "why": why, "detail": str(detail)[:500]})
            live = False
            if not said and not tool and not match and not trick and tool_for(question):
                tool = {"tool": tool_for(question), "args": {}}
            if not said and not tool:
                self.send({"t": "text", "text": from_notes(hits, trick, match, question)})
        if tool:
            if not said:
                self.send({"t": "text", "text": TOOLS[tool["tool"]]["say"]})
            self.send({"t": "tool", "name": tool["tool"], "args": tool["args"]})
        self.send({"t": "done", "live": live, "ms": round((time.time() - start) * 1000),
                   "first_ms": round((first - start) * 1000) if first else None,
                   "tokens": usage.get("tokens", 0),
                   "next": [] if match else follow_ups(hits)})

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
