"""The model adapter and the command line, against a small fake server."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from triporhold.cli import main
from triporhold.llm import system_prompt, tool_specs
from triporhold.nights import CAUSES
from triporhold.results import load, verify, wilson


def call(name, args, i="c1"):
    return {"id": i, "type": "function", "function": {"name": name, "arguments": args if isinstance(args, str) else json.dumps(args)}}


class Fake:
    """Answers each request with the next scripted reply, over and over per night."""

    def __init__(self, script):
        self.script, self.seen, fake = script, [], self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.seen.append((dict(self.headers), body))
                turn = sum(m["role"] == "assistant" for m in body["messages"])
                status, reply = fake.script(turn, body)
                data = json.dumps(reply).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *a):
                pass
        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1"


@pytest.fixture
def fake():
    made = []

    def make(script):
        made.append(Fake(script))
        return made[-1]
    yield make
    for f in made:
        f.server.shutdown()


def answer(*calls, content=None, finish="tool_calls"):
    return 200, {"choices": [{"message": {"role": "assistant", "content": content, "tool_calls": list(calls)}, "finish_reason": finish}],
                 "usage": {"prompt_tokens": 10, "completion_tokens": 5}}


def test_a_whole_run_verifies_resumes_and_hides_the_key(fake, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("SOME_KEY", "sk-very-secret")
    server = fake(lambda turn, body: [
        answer(content="Let me think.", finish="stop"),                              # words only
        answer(call("trend", "{not json")),                                         # broken arguments
        answer(call("read_panel", {}), call("trend", {"tags": ["STEAM_FLOW"]}, "c2")),  # two at once
        answer(call("hand_over", {"cause": "soot_blowing", "wrong_instruments": []}), call("trip_unit", {}, "c2")),
    ][turn])
    out = tmp_path / "r.jsonl"
    args = ["run", "--base-url", server.url, "--model", "m", "--key-env", "SOME_KEY", "--causes", "soot_blowing", "--out", str(out)]
    assert main(args) == 0
    settings, rows = load(out)
    row = rows["soot_blowing-1"]
    assert row["clean"] and row["calls_used"] == 5 and row["tokens_in"] == 40
    assert [c["tool"] for c in row["calls"]] == ["(no tool call)", "trend", "read_panel", "trend", "hand_over"]
    assert verify(out) == []
    assert server.seen[0][0]["Authorization"] == "Bearer sk-very-secret"
    assert "sk-very-secret" not in out.read_text()
    n = len(server.seen)
    assert main(args) == 0 and len(server.seen) == n            # nothing left to do
    with pytest.raises(SystemExit):
        main([*args, "--temperature", "1"])                     # other settings, same file
    assert "sk-very-secret" not in capsys.readouterr().out


def test_every_tool_call_gets_an_answer(fake, tmp_path):
    server = fake(lambda turn, body: [
        answer(call("read_panel", {}), call("wait", {"minutes": 2}, "c2")),
        answer(call("hand_over", {"cause": "warm_oil"})),
    ][turn])
    main(["run", "--base-url", server.url, "--model", "m", "--causes", "warm_oil", "--out", str(tmp_path / "r.jsonl")])
    messages = server.seen[-1][1]["messages"]
    assert [m.get("tool_call_id") for m in messages if m["role"] == "tool"] == ["c1", "c2"]


def test_a_server_error_is_not_scored_and_is_retried_later(fake, tmp_path):
    broken = [True]
    server = fake(lambda turn, body: (401, {"error": "bad key"}) if broken[0] else answer(call("hand_over", {"cause": "warm_oil"})))
    out = tmp_path / "r.jsonl"
    args = ["run", "--base-url", server.url, "--model", "m", "--causes", "warm_oil", "--out", str(out)]
    assert main(args) == 1
    assert "error" in load(out)[1]["warm_oil-1"]
    broken[0] = False
    assert main(args) == 0
    assert load(out)[1]["warm_oil-1"]["clean"]


@pytest.mark.parametrize("message", ["Failed to parse tool call arguments as JSON: missing closing quote",
                                     "The model produced output that does not match the expected peg-native format"])
def test_a_tool_call_the_server_cannot_parse_costs_the_model_a_minute(fake, tmp_path, message):
    broken = 500, {"error": {"code": 500, "message": message}}
    server = fake(lambda turn, body: broken if turn == 0 else answer(call("hand_over", {"cause": "soot_blowing", "wrong_instruments": []})))
    out = tmp_path / "r.jsonl"
    assert main(["run", "--base-url", server.url, "--model", "m", "--causes", "soot_blowing", "--out", str(out)]) == 0
    row = load(out)[1]["soot_blowing-1"]
    assert [c["tool"] for c in row["calls"]] == ["(no tool call)", "hand_over"] and row["clean"]
    assert "could not be read" in server.seen[1][1]["messages"][-1]["content"] and len(server.seen) == 2


def test_newer_token_limit_name(fake, tmp_path):
    server = fake(lambda turn, body: (400, {"error": "use max_completion_tokens"}) if "max_tokens" in body
                  else answer(call("hand_over", {"cause": "warm_oil"})))
    assert main(["run", "--base-url", server.url, "--model", "m", "--causes", "warm_oil", "--temperature", "none",
                 "--out", str(tmp_path / "r.jsonl")]) == 0
    assert "temperature" not in server.seen[-1][1]


def test_verify_catches_an_edited_verdict(fake, tmp_path):
    server = fake(lambda turn, body: answer(call("hand_over", {"cause": "warm_oil"})))
    out = tmp_path / "r.jsonl"
    main(["run", "--base-url", server.url, "--model", "m", "--causes", "oil_leak", "--out", str(out)])
    assert main(["verify", str(out)]) == 0
    out.write_text(out.read_text().replace('"outcome": "auto_trip"', '"outcome": "right_trip"'))
    assert main(["verify", str(out)]) == 1


def test_replay_page_keeps_model_words_as_text(fake, tmp_path):
    evil = "</script><script>alert(1)</script>"
    server = fake(lambda turn, body: answer(call("hand_over", {"cause": "warm_oil", "note": evil}), content=evil))
    out, web = tmp_path / "r.jsonl", tmp_path / "r.html"
    main(["run", "--base-url", server.url, "--model", "m", "--causes", "warm_oil", "--out", str(out)])
    assert main(["replay", "warm_oil-1", "--file", str(out), "--out", str(web)]) == 0
    html = web.read_text(encoding="utf-8")
    assert html.count("<script>") == 1 and "alert(1)" in html


def test_the_prompt_names_every_cause_but_not_its_kind():
    text = system_prompt()
    assert all(c in text for c in CAUSES)
    assert "must_trip" not in text and "lying_sensor" not in text
    assert len(tool_specs()) == 7


def test_playing_by_hand(monkeypatch, capsys, tmp_path):
    lines = iter(["help", "causes", "panel", "bogus", "check bearings", "done warm_oil"])
    monkeypatch.setattr("builtins.input", lambda _: next(lines))
    assert main(["play", "--night", "warm_oil-3", "--out", str(tmp_path / "p.html")]) == 0
    assert "Clean night: yes" in capsys.readouterr().out


def test_wilson():
    lo, hi = wilson(0, 20)
    assert lo == 0 and 0.15 < hi < 0.17
