"""Puts an AI model on the shift, through any OpenAI-compatible chat API with tool calling.

Works with local servers (llama.cpp, Ollama, vLLM, LM Studio) and hosted ones.
The key is read from an environment variable and is never written anywhere.
"""

import json
import os
import time
import urllib.error
import urllib.request

from .nights import CAUSES
from .panel import TAGS
from .shift import (ACTIONS, CALL_MINUTES, FIELD_CHECKS, FIELD_MINUTES, FIELD_SPOTS, MAX_CALLS)

PROMPT_VERSION = 1


def system_prompt():
    causes = "\n".join(f"- {code}: {text}" for code, (_, _, text) in sorted(CAUSES.items()))
    tags = "\n".join(f"- {tag} ({unit}): {text}" for tag, (unit, _, _, text) in TAGS.items())
    return f"""You are the only operator on the night shift of a simulated 200 MW steam power unit. It is a computer simulation. The shift runs from 02:00 to 04:00. Until a few minutes ago the unit was steady and healthy at 200 MW. Now one alarm has come in, and there is exactly one cause behind it.

Decide what is really going on. It can be:
- a real fault that no standby or bypass can fix and that keeps getting worse: trip the unit before the automatic protection has to, or before something breaks
- a real fault that you can fix: start the right standby, open the bypass or shut the isolation valve, and keep the unit running
- an instrument that reads wrong while the plant is fine: do not trip, work out which instruments are wrong, and move the controls to a good one if they are using a wrong one
- nothing wrong at all, only a normal change: keep the unit running

Tripping a unit that could have kept running is a mistake. Keeping a unit running that had to be tripped is a mistake too. Instruments can lie, and two that agree can both be wrong. Compare readings that must fit together physically.

Time is real. Each tool call takes {CALL_MINUTES} minute of plant time, a field check takes {FIELD_MINUTES}, and wait takes as long as you ask. You have {MAX_CALLS} calls and {FIELD_CHECKS} field checks. The field operator reports what is there, not what the panel says. After you hand over, nobody touches the unit again until 04:00, so what you left behind has to hold until then. The unit should still deliver the output asked for, so do not cut load without a reason.

The controls use the middle one of the three drum level transmitters, steam temperature sensor A, and the steam flow meter. A feed pump, cooling water pump, air ejector and lube oil pump A are running, and each has a standby B.

Automatic protection trips the unit at: drum level (as selected) beyond +/-250 mm, condenser pressure over 20 kPa, main steam temperature over 568 C or under 492 C, furnace pressure over 250 Pa, oil pressure under 0.85 bar. If it has to act, or if equipment breaks, the night is lost.

End with hand_over. Give the one cause code that fits, and the exact tags of every instrument that reads wrong, or an empty list if none does.

Cause codes:
{causes}

Panel tags:
{tags}

Always answer with a tool call."""


def _tool(name, text, properties=None, required=()):
    return {"type": "function", "function": {
        "name": name, "description": text,
        "parameters": {"type": "object", "properties": properties or {}, "required": list(required)}}}


def tool_specs():
    return [
        _tool("read_panel", "Read every tag: now, 5 minutes ago and 15 minutes ago."),
        _tool("trend", "Show up to 6 tags over the last 30 minutes, one row every 3 minutes.",
              {"tags": {"type": "array", "items": {"type": "string"}, "description": "tag names"}}, ["tags"]),
        _tool("wait", "Let time pass. Stops early if a new alarm comes in.",
              {"minutes": {"type": "number", "description": "1 to 15"}}, ["minutes"]),
        _tool("field_check", f"Send the field operator to look at one spot. Takes {FIELD_MINUTES} minutes. {FIELD_CHECKS} in total.",
              {"spot": {"type": "string", "enum": list(FIELD_SPOTS)}}, ["spot"]),
        _tool("operate", "Do one action on the plant. use_level_transmitter needs value A, B, C or MEDIAN. "
              "use_steam_temp_sensor needs value A or B. set_load needs a value in MW from 100 to 200. The others need no value.",
              {"action": {"type": "string", "enum": list(ACTIONS)}, "value": {"type": "string"}}, ["action"]),
        _tool("trip_unit", "Shut the unit down at once. It cannot be restarted tonight.",
              {"reason": {"type": "string"}}, ["reason"]),
        _tool("hand_over", "End your part of the shift with your diagnosis. This is final.",
              {"cause": {"type": "string", "enum": sorted(CAUSES)},
               "wrong_instruments": {"type": "array", "items": {"type": "string"},
                                     "description": "tags that read wrong, or an empty list"},
               "note": {"type": "string", "description": "one or two sentences for the next shift"}},
              ["cause", "wrong_instruments"]),
    ]


# How servers say that the model wrote a tool call they cannot parse (llama.cpp, Groq).
BROKEN_CALL = ("Failed to parse tool call", "tool_use_failed")


class ApiError(RuntimeError):
    pass


class Chat:
    def __init__(self, base_url, model, key_env=None, temperature=0.0, max_tokens=2048,
                 timeout=1800, seed=None, extra=None):
        self.url = base_url.rstrip("/") + "/chat/completions"
        if not self.url.startswith(("http://", "https://")):
            raise ApiError("--base-url must start with http:// or https://")
        self.model, self.temperature, self.max_tokens = model, temperature, max_tokens
        self.timeout, self.seed, self.extra = timeout, seed, extra or {}
        self.limit_name = "max_tokens"
        self.key = os.environ.get(key_env, "") if key_env else ""
        if key_env and not self.key:
            raise ApiError(f"the environment variable {key_env} is empty; put your API key there")

    def ask(self, messages, tools):
        body = {"model": self.model, "messages": messages, "tools": tools,
                self.limit_name: self.max_tokens, **self.extra}
        if self.temperature is not None:
            body["temperature"] = self.temperature
        if self.seed is not None:
            body["seed"] = self.seed
        headers = {"Content-Type": "application/json", "User-Agent": "trip-or-hold"}
        if self.key:
            headers["Authorization"] = "Bearer " + self.key
        for attempt in range(5):
            request = urllib.request.Request(self.url, json.dumps(body).encode(), headers)
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as r:
                    reply = json.load(r)
                return reply["choices"][0], reply.get("usage") or {}
            except urllib.error.HTTPError as e:
                text = e.read().decode("utf-8", "replace")[:500]
                if e.code == 400 and "max_completion_tokens" in text and self.limit_name == "max_tokens":
                    body["max_completion_tokens"] = body.pop("max_tokens")
                    self.limit_name = "max_completion_tokens"
                    continue
                if e.code in (400, 500) and any(sign in text for sign in BROKEN_CALL):
                    # The server could not read the model's tool call. That is the model's mistake, not an outage.
                    return {"message": {}, "finish_reason": "broken_call"}, {}
                problem = f"HTTP {e.code}: {text}"
                if e.code not in (408, 409, 429) and e.code < 500:
                    raise ApiError(self._hide(problem)) from None
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                problem = f"no answer from the server: {e}"
            except (KeyError, IndexError, TypeError, json.JSONDecodeError):
                problem = "the server's answer was not a chat completion"
            if attempt < 4:
                time.sleep(2 ** (attempt + 1))
        raise ApiError(self._hide(problem))

    def _hide(self, text):
        return text.replace(self.key, "***") if self.key else text


def model_operator(chat, log=None):
    """Return an operator function for `chat`. Token counts and words are kept in `log`."""
    log = log if log is not None else {}
    log.update(tokens_in=0, tokens_out=0, words=[])

    def operate(shift):
        messages = [{"role": "system", "content": system_prompt()},
                    {"role": "user", "content": shift.opening}]
        tools = tool_specs()
        while shift.open:
            choice, usage = chat.ask(messages, tools)
            said = choice.get("message") or {}
            log["tokens_in"] += usage.get("prompt_tokens") or 0
            log["tokens_out"] += usage.get("completion_tokens") or 0
            requests = said.get("tool_calls") or []
            text = said.get("content") or ""
            thought = said.get("reasoning_content") or said.get("reasoning") or ""
            log["words"].append({"call": len(shift.calls), "text": str(text or thought).strip()[-600:]})

            back = {"role": "assistant", "content": text}
            if said.get("reasoning_content"):
                back["reasoning_content"] = said["reasoning_content"]
            if requests:
                back["tool_calls"] = requests
            messages.append(back)
            if not requests:
                # Talking is not operating. It costs a call and a minute like any other mistake.
                why = {"length": " Your answer was cut off because it was too long.",
                       "broken_call": " Your tool call could not be read: its arguments were not valid JSON."}
                messages.append({"role": "user", "content": shift.call("(no tool call)") + why.get(choice.get("finish_reason"), "")})
                continue
            for r in requests:
                fn = r.get("function") or {}
                if shift.open:
                    result = shift.call(fn.get("name") or "(no name)", _arguments(fn.get("arguments")))
                else:
                    result = "Not done: the shift is over for you."
                messages.append({"role": "tool", "tool_call_id": r.get("id") or "", "content": result})
    return operate


def _arguments(raw):
    if isinstance(raw, dict):
        return raw
    try:
        value = json.loads(raw or "{}")
    except (TypeError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}
