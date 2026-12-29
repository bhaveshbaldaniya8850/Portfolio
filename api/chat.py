"""POST /api/chat: the AI twin. Streams one JSON object per line.

{"t":"guard"}   what the guard thought       {"t":"recall"}  the notes found, with scores
{"t":"why"}     why the model failed, previews only
{"t":"text"}    a piece of the answer        {"t":"done"}    timing, tokens, cost, follow-ups

Settings, all optional: TWIN_MODEL, AI_GATEWAY_API_KEY (Vercel supplies a token without it).
"""
import json
import os
import sys
import time
from collections import defaultdict, deque
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlsplit

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _notes import NOTES  # noqa: E402
from _brain import build, follow_ups, from_notes, guard, recall, search_text  # noqa: E402

MODEL = os.environ.get("TWIN_MODEL", "anthropic/claude-haiku-5.5")
PRICE_IN, PRICE_OUT = 0.10, 0.50  # dollars per million tokens for the default model
MAX_CHAT, MAX_JOB, MAX_TURNS, MAX_BODY = 600, 6000, 8, 40_000

# Limits per visitor and overall. They live in memory, so each running copy of the function
# counts on its own. The AI Gateway balance is the hard stop on spending.
LIMITS = [(60, 8), (86_400, 60)]
DAILY_TOTAL = 600
_seen = defaultdict(deque)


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


def ask_model(system, messages, token, match):
    """Yield pieces of text, then a dict with the token counts."""
    from anthropic import Anthropic  # imported here so the notes still answer if it is missing

    client = Anthropic(api_key=None, auth_token=token, base_url="https://ai-gateway.vercel.sh", max_retries=1, timeout=20)
    with client.messages.stream(
        model=MODEL,
        max_tokens=900 if match else 500,
        system=system,
        messages=messages,
        thinking={"type": "disabled"},  # short answers from given notes: speed matters more
        output_config={"effort": "low"},
    ) as stream:
        yield from stream.text_stream
        final = stream.get_final_message()
    if final.stop_reason == "refusal":
        raise RuntimeError("refusal")
    yield {"in": final.usage.input_tokens, "out": final.usage.output_tokens}


class handler(BaseHTTPRequestHandler):
    def do_POST(self):
        start = time.time()
        origin = self.headers.get("origin")
        if origin and urlsplit(origin).netloc != self.headers.get("x-forwarded-host", self.headers.get("host")):
            return self.fail(403, "I only talk on Bhavesh's own site.")
        try:
            size = int(self.headers.get("content-length") or 0)
            if not 0 < size <= MAX_BODY:
                raise ValueError("That is a bit long for me.")
            messages, match = clean(json.loads(self.rfile.read(size)))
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

        first, usage, said, live = None, {}, "", True
        try:
            token = os.environ.get("AI_GATEWAY_API_KEY") or self.headers.get("x-vercel-oidc-token")
            if not token:
                raise RuntimeError("no gateway token")
            for piece in ask_model(*build(messages, hits, trick, match), token, match):
                if isinstance(piece, dict):
                    usage = piece
                else:
                    first = first or time.time()
                    said += piece
                    self.send({"t": "text", "text": piece})
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception as e:
            # Log the kind of failure only, never what the visitor wrote.
            why = f"{type(e).__name__} {getattr(e, 'status_code', '')}".strip()
            body = getattr(e, "body", None)
            detail = (body.get("error") or body) if isinstance(body, dict) else e
            print(f"twin: model unavailable: {why}", file=sys.stderr, flush=True)
            if os.environ.get("VERCEL_ENV") == "preview":  # the full reason, on preview sites only
                self.send({"t": "why", "why": why, "detail": str(detail)[:500]})
            live = False
            if not said:
                self.send({"t": "text", "text": from_notes(hits, trick, match, question)})
        cost = None
        if usage and "TWIN_MODEL" not in os.environ:
            cost = (usage["in"] * PRICE_IN + usage["out"] * PRICE_OUT) / 1e6
        self.send({"t": "done", "live": live, "ms": round((time.time() - start) * 1000),
                   "first_ms": round((first - start) * 1000) if first else None,
                   "tokens": usage.get("in", 0) + usage.get("out", 0), "cost": cost,
                   "next": [] if match else follow_ups(hits)})

    def send(self, obj):
        self.wfile.write((json.dumps(obj, ensure_ascii=False) + "\n").encode())
        self.wfile.flush()

    def fail(self, status, message):
        body = json.dumps({"error": message}).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):  # the default logs visitor addresses
        pass
