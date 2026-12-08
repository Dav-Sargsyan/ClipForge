"""The language model layer against a fake local HTTP server (no real keys, no real APIs)."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from conftest import make_words

from core import llm, scoring

KEY = "sk-test-SECRETSECRETSECRET1234"


class Fake:
    """A server whose next answers are set by the test; it records every request."""

    def __init__(self):
        self.requests = []
        self.reply = None          # callable(path, body, headers) -> (status, dict or str)
        self.delay = 0.0
        fake = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                n = int(self.headers.get("content-length") or 0)
                body = json.loads(self.rfile.read(n) or b"{}")
                fake.requests.append({"path": self.path, "body": body, "headers": dict(self.headers)})
                if fake.delay:
                    time.sleep(fake.delay)
                status, data = fake.reply(self.path, body, self.headers)
                raw = data.encode() if isinstance(data, str) else json.dumps(data).encode()
                try:
                    self.send_response(status)
                    self.send_header("content-type", "application/json")
                    self.send_header("content-length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                except OSError:
                    pass

            def log_message(self, *a):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def fake():
    f = Fake()
    yield f
    f.close()


@pytest.fixture
def logs(monkeypatch):
    out = []
    monkeypatch.setattr(llm, "log", lambda t: out.append(t))
    return out


def anthropic_answer(text, stop="end_turn"):
    return {"type": "message", "role": "assistant", "stop_reason": stop,
            "content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": text}]}


def openai_answer(text):
    return {"choices": [{"message": {"role": "assistant", "content": text}}]}


def cand(t0, text, peak_off=12.0, title="старый"):
    ws = make_words(text, t0=t0)
    return {"peak": t0 + peak_off, "start": t0 + 1.0, "end": t0 + 21.0, "words": ws,
            "words_range": [t0, t0 + 40.0], "score": 2.0, "title": title,
            "signals": {"laugh": 2.0, "loud": 1.0, "music": 0.0}}


TEXT = ("Смотри, сейчас будет. Я захожу в комнату, а там кот сидит на шкафу. Я ему говорю слезай, "
        "а он прыгает прямо мне на голову! Ахаха, я чуть не упал. Короче, кот победил. ") * 2


def settings_for(provider, fake, settings, **kw):
    s = dict(settings, llm_provider=provider, llm_keys={provider: KEY}, llm_base_url=fake.url, llm_timeout=5)
    s.update(kw)
    return s


def verdict_json(ids, start=2.0, end=24.0):
    return json.dumps({"clips": [{"id": i, "complete": 9, "interest": 8, "funny": 10, "start": start, "end": end,
                                  "hook": "Кот против стримера", "title": "Кот прыгнул на голову",
                                  "description": "Кот решил, кто тут главный.",
                                  "hashtags": {"tiktok": ["кот", "#стрим", "#кот"], "youtube": "#shorts #кот",
                                               "instagram": ["#reels"], "vk": []},
                                  "reason": "законченная история с развязкой"} for i in ids]})


def test_config_and_defaults(settings):
    assert llm.config(settings) is None
    assert llm.config(dict(settings, llm_provider="off")) is None
    c = llm.config(dict(settings, llm_provider="anthropic", llm_keys={"anthropic": KEY}))
    assert c["model"] == "claude-sonnet-5-5" and c["base"] == "https://api.anthropic.com" and c["key"] == KEY
    o = llm.config(dict(settings, llm_provider="openai"))
    assert o["base"] == "http://localhost:11434/v1" and o["key"] == ""


def test_mask_hides_keys():
    msg = f"bad key {KEY} in https://x/y?key=AIzaSyABCDEFGHIJKLMNOP and Bearer {KEY}"
    m = llm.mask(msg, KEY)
    assert KEY not in m and "SECRETSECRET" not in m and "AIzaSyABCDEFGHIJKLMNOP" not in m
    assert llm.mask("sk-proj-abcdefghijklmnopqrstuvwxyz") .startswith("sk-proj…")


def test_anthropic_request_shape_and_check(fake, settings, logs):
    fake.reply = lambda p, b, h: (200, anthropic_answer('{"ok": true}'))
    r = llm.check(settings_for("anthropic", fake, settings))
    assert r["ok"] and r["model"] == "claude-sonnet-5-5"
    req = fake.requests[0]
    assert req["path"] == "/v1/messages"
    h = {k.lower(): v for k, v in req["headers"].items()}
    assert h["x-api-key"] == KEY
    assert h["anthropic-version"] == "2026-10-21"
    assert h["anthropic-beta"] == "server-side-fallback-2026-07-01"
    body = req["body"]
    assert body["model"] == "claude-sonnet-5-5" and body["fallbacks"] == "default"
    assert "temperature" not in body and "top_p" not in body and "thinking" not in body
    assert body["messages"][0]["role"] == "user" and body["system"]
    assert not any(KEY in line for line in logs)


def test_check_error_is_masked(fake, settings, logs):
    fake.reply = lambda p, b, h: (401, {"type": "error", "error": {"type": "authentication_error",
                                                                   "message": f"invalid x-api-key {KEY}"}})
    r = llm.check(settings_for("anthropic", fake, settings))
    assert not r["ok"]
    assert "401" in r["message"] and KEY not in r["message"]
    assert not any(KEY in line for line in logs)


def test_check_without_key(settings):
    r = llm.check(dict(settings, llm_provider="gemini"))
    assert not r["ok"] and "ключ" in r["message"]


def test_check_off(settings):
    assert llm.check(settings)["ok"] is False


def test_rank_openai_compatible_valid_json(fake, settings, logs):
    fake.reply = lambda p, b, h: (200, openai_answer("```json\n" + verdict_json([0, 1]) + "\n```"))
    s = settings_for("openai", fake, settings, llm_model="qwen2.5:7b")
    cands = [cand(100, TEXT), cand(500, TEXT)]
    out = llm.rank(cands, s)
    req = fake.requests[0]
    assert req["path"] == "/chat/completions"
    assert {k.lower(): v for k, v in req["headers"].items()}["authorization"] == f"Bearer {KEY}"
    assert "moment id 0" in req["body"]["messages"][1]["content"]
    for c, v in zip(cands, out):
        assert v["source"] == "llm"
        assert v["complete"] == 0.9 and v["funny"] == 1.0
        assert v["bounds"] == "llm"
        assert c["words_range"][0] + 1.5 <= v["start"] <= c["words_range"][0] + 2.0
        assert v["end"] >= c["words_range"][0] + 24.0
        assert v["title"] == "Кот прыгнул на голову"
        assert v["hashtags"]["tiktok"] == ["#кот", "#стрим"]
        assert v["hashtags"]["youtube"] == ["#shorts", "#кот"]
        assert v["hashtags"]["vk"]               # empty → local tags
        assert 0.0 <= v["score"] <= 1.0
    assert not any(KEY in line for line in logs)


def test_rank_bounds_outside_limits_are_ignored(fake, settings):
    fake.reply = lambda p, b, h: (200, openai_answer(verdict_json([0], start=1.0, end=100.0)))
    c = cand(100, TEXT)
    v = llm.rank([c], settings_for("openai", fake, settings))[0]
    assert v["source"] == "llm" and v["bounds"] == "local"
    assert (v["start"], v["end"]) == (c["start"], c["end"])


@pytest.mark.parametrize("reply", [
    lambda p, b, h: (200, openai_answer("извини, не могу")),                 # no JSON
    lambda p, b, h: (200, openai_answer('{"clips": "nope"}')),               # wrong shape
    lambda p, b, h: (500, {"error": {"message": "boom"}}),                     # server error
    lambda p, b, h: (200, "not json at all"),                                  # broken body
])
def test_rank_falls_back_to_local(fake, settings, reply):
    fake.reply = reply
    cands = [cand(100, TEXT), cand(500, TEXT)]
    out = llm.rank(cands, settings_for("openai", fake, settings))
    assert [v["source"] for v in out] == ["local", "local"]
    assert all(v["error"] for v in out)
    assert all(v["title"] and v["hashtags"]["youtube"] for v in out)


def test_rank_timeout_falls_back(fake, settings):
    fake.delay = 1.5
    fake.reply = lambda p, b, h: (200, openai_answer(verdict_json([0])))
    t0 = time.time()
    out = llm.rank([cand(100, TEXT)], settings_for("openai", fake, settings, llm_timeout=0.5))
    assert out[0]["source"] == "local" and "нет ответа" in out[0]["error"]
    assert time.time() - t0 < 5


def test_rank_refusal_falls_back(fake, settings):
    fake.reply = lambda p, b, h: (200, anthropic_answer("", stop="refusal"))
    out = llm.rank([cand(100, TEXT)], settings_for("anthropic", fake, settings))
    assert out[0]["source"] == "local" and "отказ" in out[0]["error"]


def test_rank_partial_answer(fake, settings):
    fake.reply = lambda p, b, h: (200, anthropic_answer(verdict_json([1])))
    out = llm.rank([cand(100, TEXT), cand(500, TEXT)], settings_for("anthropic", fake, settings))
    assert out[0]["source"] == "local" and out[1]["source"] == "llm"


def test_rank_batches(fake, settings):
    def reply(p, b, h):
        text = b["messages"][0]["content"]
        ids = [int(x.split()[0]) for x in text.split("### moment id ")[1:]]
        return 200, anthropic_answer(verdict_json(ids))
    fake.reply = reply
    out = llm.rank([cand(100 * i, TEXT) for i in range(1, 6)], settings_for("anthropic", fake, settings), batch=2)
    assert len(fake.requests) == 3
    assert all(v["source"] == "llm" for v in out)


def test_gemini_via_monkeypatched_requests(monkeypatch, settings):
    seen = {}

    class R:
        status_code = 200

        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": verdict_json([0])}]}}]}

    def post(url, headers=None, json=None, timeout=None):
        seen.update(url=url, headers=headers, body=json)
        return R()

    monkeypatch.setattr(llm.requests, "post", post)
    s = dict(settings, llm_provider="gemini", llm_keys={"gemini": "AIzaFAKEFAKEFAKEFAKE"})
    out = llm.rank([cand(100, TEXT)], s)
    assert out[0]["source"] == "llm"
    assert seen["url"].endswith("/models/gemini-2.5-flash:generateContent")
    assert "key=" not in seen["url"] and seen["headers"]["x-goog-api-key"] == "AIzaFAKEFAKEFAKEFAKE"
    assert seen["body"]["generationConfig"]["responseMimeType"] == "application/json"


def test_network_error_message_is_masked(monkeypatch, settings, logs):
    def post(url, headers=None, json=None, timeout=None):
        raise llm.requests.ConnectionError(f"failed for {headers.get('x-api-key')}")
    monkeypatch.setattr(llm.requests, "post", post)
    out = llm.rank([cand(100, TEXT)], dict(settings, llm_provider="anthropic", llm_keys={"anthropic": KEY}))
    assert out[0]["source"] == "local" and KEY not in out[0]["error"]
    assert not any(KEY in line for line in logs)


def test_smart_rank_uses_the_model(fake, settings, logs):
    fake.reply = lambda p, b, h: (200, anthropic_answer(verdict_json([0, 1])))
    s = settings_for("anthropic", fake, settings)
    cands = [cand(100, TEXT), cand(500, TEXT)]
    cands[1]["score"] = 1.0
    ranked = scoring.smart_rank(cands, s)
    top = ranked[0]
    assert top["llm"]["source"] == "llm"
    assert top["title"] == "Кот прыгнул на голову"
    assert top["publish"]["hashtags"]["tiktok"][0] == "#кот"
    assert "llm" in top["why"] and top["why"]["llm"]["points"] > 0
    assert any(r.startswith("ИИ:") for r in top["reasons"])
    assert top["start"] == pytest.approx(top["words_range"][0] + 2.0, abs=0.6)
