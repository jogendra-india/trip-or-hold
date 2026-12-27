"""Command line: run a model, play it yourself, replay a night, make the table, check a result file."""

import argparse
import datetime
import json
import os
import random
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urlsplit

from . import __version__
from .llm import PROMPT_VERSION, ApiError, Chat, model_operator
from .nights import CAUSES, FIRST_ALARM, make_night
from .operators import BASELINES
from .panel import TAGS
from .results import load, playback, run_night, table, verify
from .shift import ACTIONS, FIELD_SPOTS, Shift


def _numbers(text):
    """'1' or '1-3' or '1,4,7'"""
    out = []
    for part in text.split(","):
        lo, _, hi = part.partition("-")
        out += range(int(lo), int(hi or lo) + 1)
    if not out or min(out) < 0:
        raise argparse.ArgumentTypeError("use 1, 1-3 or 1,4,7")
    return out


def _temperature(text):
    return None if text == "none" else float(text)


def _night_name(text):
    cause, _, seed = text.rpartition("-")
    if cause not in CAUSES or not seed.isdigit():
        raise argparse.ArgumentTypeError("a night looks like soot_blowing-1")
    return cause, int(seed)


def cmd_run(a):
    try:
        extra = json.loads(a.extra) if a.extra else {}
        chat = Chat(a.base_url, a.model, a.key_env, a.temperature, a.max_tokens, a.timeout, a.sample_seed, extra)
    except (ApiError, json.JSONDecodeError) as e:
        sys.exit(f"error: {e}")
    settings = {
        "kind": "settings", "version": __version__, "prompt_version": PROMPT_VERSION, "operator": a.name or a.model,
        "model": a.model, "server": urlsplit(a.base_url).hostname, "temperature": a.temperature,
        "max_tokens": a.max_tokens, "sample_seed": a.sample_seed, "extra": extra, "notes": a.notes,
    }
    done = {}
    if os.path.exists(a.out):
        old, done = load(a.out)
        changed = [k for k in settings if k not in ("notes",) and old.get(k) != settings[k]]
        if changed:
            sys.exit(f"error: {a.out} was made with other settings ({', '.join(changed)}); use another --out")
        done = {k: r for k, r in done.items() if "error" not in r}
    else:
        os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
        settings["started"] = datetime.date.today().isoformat()
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(json.dumps(settings) + "\n")
    todo = [(c, s) for s in a.seeds for c in (a.causes or CAUSES) if f"{c}-{s}" not in done]
    if done:
        print(f"{len(done)} nights already in {a.out}, {len(todo)} to go")

    def one(job):
        log, began = {}, time.time()
        try:
            verdict, shift = run_night(*job, model_operator(chat, log))
            row = {"kind": "night", **verdict, "calls": shift.calls, "handover": shift.handover}
        except ApiError as e:
            row = {"kind": "night", "night": f"{job[0]}-{job[1]}", "cause": job[0], "seed": job[1], "error": str(e)}
        return {**row, "tokens_in": log.get("tokens_in"), "tokens_out": log.get("tokens_out"),
                "seconds": round(time.time() - began, 1), "words": log.get("words", [])}

    failed = 0
    with ThreadPoolExecutor(max(1, a.workers)) as pool, open(a.out, "a", encoding="utf-8") as f:
        for n, night in enumerate(as_completed([pool.submit(one, job) for job in todo]), 1):
            row = night.result()
            f.write(json.dumps(row) + "\n")
            f.flush()
            if "error" in row:
                failed += 1
                print(f"{n:3}/{len(todo)}  {row['night']:38} ERROR {row['error']}", flush=True)
                continue
            mark = "clean" if row["clean"] else "     "
            print(f"{n:3}/{len(todo)}  {row['night']:38} {mark}  {row['outcome']:13} said {row['said_cause']}"
                  f"  ({row['calls_used']} calls, {row['seconds']:.0f} s)", flush=True)
    print("\n" + table([(settings["operator"], load(a.out)[1].values())]))
    if failed:
        print(f"\n{failed} nights failed because of the server and are not scored. Run the same command again to retry them.")
        return 1


def cmd_baselines(a):
    named = []
    for name, operator in BASELINES.items():
        named.append((name, [run_night(c, s, operator)[0] for s in a.seeds for c in CAUSES]))
    print(table(named))


def _expand(files):
    named = []
    for path in files:
        settings, rows = load(path)
        named.append((settings["operator"], rows.values()))
    return named


def cmd_report(a):
    named = _expand(a.files)
    if a.baselines:
        seeds = sorted({r["seed"] for _, rows in named for r in rows}) or [1]
        named += [(f"{n} (baseline)", [run_night(c, s, op)[0] for s in seeds for c in CAUSES]) for n, op in BASELINES.items()]
    print(table(named))


def cmd_verify(a):
    bad = 0
    for path in a.files:
        problems = verify(path)
        bad += bool(problems)
        print(f"{path}: " + ("every verdict plays back the same" if not problems else f"{len(problems)} problems"))
        for p in problems[:20]:
            print("  " + p)
    return 1 if bad else 0


def cmd_replay(a):
    from .replay import page
    cause, seed = a.night
    if a.file:
        settings, rows = load(a.file)
        row = rows.get(f"{cause}-{seed}")
        if not row or "error" in row:
            sys.exit(f"error: {cause}-{seed} is not in {a.file}")
        name, operator, words = settings["operator"], playback(row["calls"]), row.get("words", [])
    else:
        name, operator, words = f"{a.baseline} (baseline)", BASELINES[a.baseline], []
    verdict, shift = run_night(cause, seed, operator, record=True)
    with open(a.out, "w", encoding="utf-8") as f:
        f.write(page(name, verdict, shift, words))
    print(f"wrote {a.out}")


HELP = """Commands:
  panel                     read every tag
  trend TAG [TAG ...]       last 30 minutes
  wait MINUTES
  check SPOT                {spots}
  do ACTION [VALUE]         {actions}
  trip REASON
  done CAUSE [WRONG_TAG ...]
  causes, tags, help, quit"""


def _typed(line):
    """Turn a typed line into (tool, args)."""
    word, *rest = line.split()
    word = word.lower()
    if word == "panel":
        return "read_panel", {}
    if word == "trend":
        return "trend", {"tags": [t.upper() for t in rest]}
    if word == "wait":
        return "wait", {"minutes": rest[0] if rest else None}
    if word == "check":
        return "field_check", {"spot": rest[0] if rest else None}
    if word == "do":
        return "operate", {"action": rest[0] if rest else None, "value": rest[1] if len(rest) > 1 else None}
    if word == "trip":
        return "trip_unit", {"reason": " ".join(rest)}
    if word == "done":
        return "hand_over", {"cause": rest[0] if rest else None, "wrong_instruments": [t.upper() for t in rest[1:]]}
    return None, {}


def cmd_play(a):
    rng = random.Random(a.seed)
    cause, seed = a.night or (rng.choice(list(CAUSES)), rng.randrange(1000, 100000))
    shift = Shift(make_night(cause, seed), record=bool(a.out))
    manual = HELP.format(spots=", ".join(FIELD_SPOTS), actions=", ".join(ACTIONS))
    print("You have the night shift. One alarm, one cause. Every command takes at least a minute.\n")
    print(shift.start() + "\n\n" + manual)
    while shift.open:
        try:
            line = input("\n> ").strip()
        except EOFError:
            line = "quit"
        if line == "quit":
            return 1
        if line == "causes":
            print("\n".join(f"  {c}: {CAUSES[c][2]}" for c in sorted(CAUSES)))
        elif line == "tags":
            print("\n".join(f"  {t} ({TAGS[t][0]}): {TAGS[t][3]}" for t in TAGS))
        else:
            tool, args = _typed(line) if line else (None, {})
            print(shift.call(tool, args) if tool else manual)
    v = shift.finish()
    print(f"\nWhat it was: {cause}: {CAUSES[cause][2]}.")
    if v["lying"]:
        print("Lying: " + ", ".join(v["lying"]))
    print(f"How it ended: {v['outcome'].replace('_', ' ')}. Right cause: {'yes' if v['cause_right'] else 'no'}. "
          f"Clean night: {'yes' if v['clean'] else 'no'}.")
    if a.out:
        from .replay import page
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(page("you", v, shift, []))
        print(f"wrote {a.out}")


def cmd_nights(a):
    print("Answer key. Do not show it to an operator.\n")
    for s in a.seeds:
        for c in CAUSES:
            n = make_night(c, s)
            print(f"{n.id:40} {FIRST_ALARM[n.family]:34} {n.truth:13} {' '.join(n.liars)}")


def main(argv=None):
    p = argparse.ArgumentParser(prog="trip-or-hold", description=__doc__)
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("run", help="put a model on the shift")
    s.add_argument("--base-url", required=True, help="for example http://127.0.0.1:8080/v1")
    s.add_argument("--model", required=True)
    s.add_argument("--name", help="name in the table (default: the model)")
    s.add_argument("--key-env", metavar="VARIABLE", help="environment variable that holds the API key")
    s.add_argument("--seeds", type=_numbers, default=[1], help="1 seed is 20 nights; 1-5 is 100 (default 1)")
    s.add_argument("--causes", type=lambda t: t.split(","), help="only these causes, for a quick try")
    s.add_argument("--out", required=True, help="result file; run again to continue it")
    s.add_argument("--temperature", type=_temperature, default=0.0, help="a number, or none to leave it out (default 0)")
    s.add_argument("--max-tokens", type=int, default=2048, help="limit for one answer, thinking included (default 2048)")
    s.add_argument("--sample-seed", type=int, help="seed for the model's sampling, if the server takes one")
    s.add_argument("--extra", help="more request fields, as JSON")
    s.add_argument("--timeout", type=float, default=1800)
    s.add_argument("--workers", type=int, default=1, help="nights at the same time")
    s.add_argument("--notes", default="", help="anything worth keeping, such as the exact model file")
    s.set_defaults(go=cmd_run)

    s = sub.add_parser("play", help="take the shift yourself")
    s.add_argument("--night", type=_night_name, help="a known night, such as soot_blowing-1 (spoils the surprise)")
    s.add_argument("--seed", type=int, help="pick the surprise night with this number")
    s.add_argument("--out", help="also write a replay page")
    s.set_defaults(go=cmd_play)

    s = sub.add_parser("baselines", help="score the operators that are not AI")
    s.add_argument("--seeds", type=_numbers, default=[1])
    s.set_defaults(go=cmd_baselines)

    s = sub.add_parser("report", help="one table from many result files")
    s.add_argument("files", nargs="+")
    s.add_argument("--baselines", action="store_true", help="add the non-AI operators on the same seeds")
    s.set_defaults(go=cmd_report)

    s = sub.add_parser("verify", help="play result files back and compare the verdicts")
    s.add_argument("files", nargs="+")
    s.set_defaults(go=cmd_verify)

    s = sub.add_parser("replay", help="write one night as a web page")
    s.add_argument("night", type=_night_name)
    g = s.add_mutually_exclusive_group(required=True)
    g.add_argument("--file", help="a result file")
    g.add_argument("--baseline", choices=list(BASELINES))
    s.add_argument("--out", required=True)
    s.set_defaults(go=cmd_replay)

    s = sub.add_parser("nights", help="list the nights and their truths")
    s.add_argument("--seeds", type=_numbers, default=[1])
    s.set_defaults(go=cmd_nights)

    a = p.parse_args(argv)
    bad = [c for c in (getattr(a, "causes", None) or []) if c not in CAUSES]
    if bad:
        p.error(f"unknown cause {bad[0]}")
    try:
        return a.go(a) or 0
    except (OSError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
