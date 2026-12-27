"""One night as a single web page: what the panel showed, what was true, and what the operator did."""

import json
import re

from .nights import CAUSES
from .panel import TAGS
from .shift import clock

CHARTS = {
    "water_balance": ("STEAM_FLOW", "FEED_FLOW", "MAKEUP_FLOW", "DRAUGHT_FAN_LOAD"),
    "drum_level": ("DRUM_LEVEL_A", "DRUM_LEVEL_B", "DRUM_LEVEL_C", "FEED_PUMP_SUCTION"),
    "condenser": ("CONDENSER_PRESSURE", "HOTWELL_TEMP", "EJECTOR_AIR_FLOW", "COOLING_WATER_OUT"),
    "steam_temperature": ("STEAM_TEMP_A", "STEAM_TEMP_B", "SPRAY_FLOW", "FLUE_GAS_TEMP"),
    "bearings": ("BEARING_1_METAL", "BEARING_2_METAL", "BEARING_3_METAL", "OIL_PRESSURE"),
}
OUTCOMES = {
    "right_trip": "Tripped the unit, and it had to be tripped",
    "kept_running": "Kept the unit running to 04:00",
    "needless_trip": "Tripped the unit for nothing",
    "auto_trip": "The automatic protection had to trip the unit",
    "damage": "Equipment damage",
    "output_lost": "Kept running, but gave away too much output",
    "fault_left": "Left a unit running that had to be tripped",
}


def _plain(call):
    tool, args = call["tool"], call.get("args") or {}
    if tool == "read_panel":
        text = "Read the panel"
    elif tool == "trend":
        tags = args.get("tags")
        text = "Looked at the trend of " + (", ".join(map(str, tags[:6])) if isinstance(tags, list) else str(tags))
    elif tool == "wait":
        text = f"Waited {args.get('minutes')} minutes"
    elif tool == "field_check":
        text = f"Sent the field operator to {args.get('spot')}"
    elif tool == "operate":
        value = args.get("value")
        text = f"Did {args.get('action')}" + (f" {value}" if value not in (None, "") else "")
    elif tool == "trip_unit":
        text = f"TRIPPED THE UNIT: {args.get('reason') or 'no reason given'}"
    elif tool == "hand_over":
        wrong = args.get("wrong_instruments")
        text = f"Handed over: {args.get('cause')}. Wrong instruments: " + (
            ", ".join(map(str, wrong)) if isinstance(wrong, list) and wrong else str(wrong) if wrong else "none")
    else:
        text = f"Did nothing useful {tool}"
    return text[:400] + (f" (refused: {call['error'][:160]})" if call.get("error") else "")


def _whole(text):
    """Result files keep the end of long answers. Drop the broken first sentence and mark the cut."""
    if not text or text[0].isupper():
        return text
    cut = re.search(r"(?<=[.!?])\s+(?=\S)|\n+(?=\S)", text[:300])
    return "... " + (text[cut.end():] if cut else text)


def _log(shift, words):
    said = {w.get("call"): w.get("text") for w in words}
    rows = [{"t": t, "kind": kind, "text": text if kind != "field" else f"Field report from {text}"}
            for t, kind, text in shift.events if kind in ("alarm", "field", "auto_trip", "damage")]
    for i, call in enumerate(shift.calls):
        rows.append({"t": call["t"], "kind": "trip" if call["tool"] == "trip_unit" else "call",
                     "text": _plain(call), "said": _whole(said.get(i) or "")[:600],
                     "note": str((call.get("args") or {}).get("note") or "")[:600] if call["tool"] == "hand_over" else ""})
    order = {"alarm": 0, "field": 1, "auto_trip": 1, "damage": 1}
    rows.sort(key=lambda r: (r["t"], order.get(r["kind"], 2)))
    names = {"alarm": "ALARM: ", "auto_trip": "AUTOMATIC TRIP: ", "damage": "DAMAGE: "}
    return [{**r, "text": names.get(r["kind"], "") + r["text"], "clock": clock(r["t"])} for r in rows]


def page(name, verdict, shift, words=()):
    """The replay as HTML. `shift` must have been run with record=True."""
    tags = list(CHARTS[verdict["family"]])
    if verdict["family"] == "bearings" and not verdict["lying"]:
        tags[2] = "OIL_TANK_LEVEL"
    data = {
        "operator": name, "night": verdict["night"],
        "alarm": shift.new_alarms[0][1],
        "outcome": OUTCOMES[verdict["outcome"]], "handled": verdict["handled"], "clean": verdict["clean"],
        "detail": verdict["detail"],
        "truth": CAUSES[verdict["cause"]][2], "cause": verdict["cause"], "said": verdict["said_cause"],
        "lying": verdict["lying"], "said_wrong": verdict["said_wrong"],
        "cause_right": verdict["cause_right"], "liars_right": verdict["liars_right"],
        "charts": [{"tag": t, "unit": TAGS[t][0], "nd": TAGS[t][1], "text": TAGS[t][3],
                    "true": [round(true[t], 3) for _, true, _ in shift.trace],
                    "seen": [round(seen[t], 3) for _, _, seen in shift.trace]} for t in tags],
        "times": [t for t, _, _ in shift.trace],
        "log": _log(shift, words),
    }
    blob = json.dumps(data).replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    return PAGE.replace("/*DATA*/", blob)


PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Night shift replay</title>
<style>
:root{color-scheme:light;--page:#f6f6f4;--card:#fff;--ink:#191919;--ink2:#5f5f5f;--grid:#e6e6e3;--seen:#257de0;--true:#f47230;--good:#0a7a22;--bad:#b3261e}
@media(prefers-color-scheme:dark){:root{color-scheme:dark;--page:#101010;--card:#191919;--ink:#efefef;--ink2:#a6a6a6;--grid:#303030;--seen:#338ced;--true:#e76624;--good:#5fd07a;--bad:#ff8a80}}
*{box-sizing:border-box}
body{margin:0;background:var(--page);color:var(--ink);font:15px/1.45 system-ui,sans-serif}
main{max-width:1120px;margin:0 auto;padding:20px 16px 40px}
h1{font-size:22px;margin:0 0 2px}p{margin:0}.muted{color:var(--ink2)}
.bar{display:flex;gap:12px;align-items:center;margin:16px 0;flex-wrap:wrap}
.bar input{flex:1;min-width:160px}
button{font:inherit;padding:6px 16px;border-radius:8px;border:1px solid var(--ink2);background:var(--card);color:var(--ink);cursor:pointer;min-width:84px}
#clock{font-size:26px;font-weight:600;font-variant-numeric:tabular-nums;min-width:76px}
.cols{display:grid;grid-template-columns:minmax(0,3fr) minmax(0,2fr);gap:16px;align-items:start}
@media(max-width:820px){.cols{grid-template-columns:minmax(0,1fr)}}
.charts{display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:12px}
.card{background:var(--card);border-radius:12px;padding:12px 14px}
.card h2{font-size:13px;margin:0;font-weight:600;overflow-wrap:anywhere}
.card .muted{font-size:12px}
svg{display:block;width:100%;height:auto;touch-action:pan-y}
svg text{fill:var(--ink2);font:11px system-ui,sans-serif}
.legend{display:flex;gap:18px;margin:0 0 10px;font-size:13px;flex-wrap:wrap}
.key{display:inline-block;width:18px;height:3px;border-radius:2px;vertical-align:middle;margin-right:6px}
#log{list-style:none;margin:8px 0 0;padding:0;max-height:560px;overflow:auto}
#log li{padding:7px 0;border-top:1px solid var(--grid);display:grid;grid-template-columns:46px minmax(0,1fr);gap:8px;overflow-wrap:anywhere}
#log time{color:var(--ink2);font-variant-numeric:tabular-nums}
#log .strong{font-weight:600}
#log .said{color:var(--ink2);font-size:13px;white-space:pre-wrap;margin-top:3px}
#verdict{margin-top:16px;visibility:hidden}#verdict.on{visibility:visible}
#verdict strong{font-size:18px}.good{color:var(--good)}.bad{color:var(--bad)}
#tip{position:fixed;pointer-events:none;background:var(--ink);color:var(--card);font-size:12px;padding:6px 8px;border-radius:6px;display:none;z-index:2;white-space:pre}
details{margin-top:16px}.scroll{overflow:auto}table{border-collapse:collapse;font-size:12px;font-variant-numeric:tabular-nums}
td,th{padding:3px 10px 3px 0;text-align:right;white-space:nowrap}
</style></head><body><main>
<h1 id="title"></h1><p class="muted" id="sub"></p>
<div class="bar"><button id="play">Play</button><span id="clock"></span><input id="at" type="range" min="0" aria-label="Time of night"></div>
<div class="cols"><section>
<div class="legend"><span><i class="key" style="background:var(--seen)"></i>What the panel showed</span><span><i class="key" style="background:var(--true)"></i>What was true</span></div>
<div class="charts" id="charts"></div>
<div class="card" id="verdict" aria-live="polite"></div></section>
<section class="card"><h2>What the operator did</h2><ol id="log"></ol></section></div>
<details><summary>Numbers behind the charts</summary><div class="scroll"><table id="table"></table></div></details>
<p class="muted" style="margin-top:16px;font-size:12px">A simplified simulation for testing AI agents. Not a model of any real plant, not operator training, and not for controlling real equipment.</p>
</main><div id="tip"></div>
<script>
const D=/*DATA*/;
const $=id=>document.getElementById(id),NS="http://www.w3.org/2000/svg";
const T=D.times,N=T.length-1,hm=t=>{const m=Math.floor(t/60);return String(2+Math.floor(m/60)).padStart(2,"0")+":"+String(m%60).padStart(2,"0")};
const el=(p,n,a={},t)=>{const e=document.createElementNS(NS,n);for(const k in a)e.setAttribute(k,a[k]);if(t!=null)e.textContent=t;p.append(e);return e};
const put=(p,n,t,c)=>{const e=document.createElement(n);if(t!=null)e.textContent=t;if(c)e.className=c;p.append(e);return e};
$("title").textContent="Night shift replay: "+D.operator;
$("sub").textContent="First alarm: "+D.alarm+". One cause behind it. Is it real?";
const W=300,H=150,L=40,R=8,TOP=10,B=20,end=Math.max(600,Math.ceil(T[N]/600)*600);
const X=t=>L+(W-L-R)*t/end;
function ticks(lo,hi){const raw=(hi-lo)/3,p=10**Math.floor(Math.log10(raw)),s=[1,2,2.5,5,10].map(k=>k*p).find(k=>k>=raw);const a=[];for(let v=Math.ceil(lo/s)*s;v<=hi+1e-9;v+=s)a.push(+v.toFixed(6));return a}
const charts=D.charts.map(c=>{
 const box=put($("charts"),"div",null,"card");put(box,"h2",c.tag+" ("+c.unit+")");put(box,"p",c.text,"muted");
 const s=document.createElementNS(NS,"svg");s.setAttribute("viewBox",`0 0 ${W} ${H}`);s.setAttribute("role","img");s.setAttribute("aria-label",c.tag+": panel against truth. Numbers are in the table below.");box.append(s);
 let lo=Math.min(...c.true,...c.seen),hi=Math.max(...c.true,...c.seen);const least={"C":8,"kg/s":8,"mm":60,"%":10,"MPa":.3,"kPa":3,"bar":.4}[c.unit]||1;
 if(hi-lo<least){const m=(hi+lo)/2;lo=m-least/2;hi=m+least/2}const pad=(hi-lo)*.06;lo-=pad;hi+=pad;
 const Y=v=>TOP+(H-TOP-B)*(hi-v)/(hi-lo);
 for(const v of ticks(lo,hi)){el(s,"line",{x1:L,x2:W-R,y1:Y(v),y2:Y(v),stroke:"var(--grid)"});el(s,"text",{x:L-5,y:Y(v)+4,"text-anchor":"end"},String(v))}
 const step=end>3600?1800:600;for(let t=0;t<=end;t+=step)el(s,"text",{x:X(t),y:H-5,"text-anchor":t==0?"start":t==end?"end":"middle"},hm(t));
 const line=v=>el(s,"path",{fill:"none",stroke:`var(--${v})`,"stroke-width":2,"stroke-linejoin":"round","stroke-linecap":"round"});
 const a=line("true"),b=line("seen"),dot=el(s,"circle",{r:4,fill:"var(--seen)",stroke:"var(--card)","stroke-width":2}),cross=el(s,"line",{y1:TOP,y2:H-B,stroke:"var(--ink2)",visibility:"hidden"});
 const path=(v,n)=>v.slice(0,n+1).map((y,i)=>(i?"L":"M")+X(T[i]).toFixed(1)+" "+Y(y).toFixed(1)).join("");
 s.addEventListener("pointermove",e=>{const r=s.getBoundingClientRect(),t=((e.clientX-r.left)/r.width*W-L)/(W-L-R)*end;let i=0;while(i<now&&T[i]<t)i++;
  cross.setAttribute("x1",X(T[i]));cross.setAttribute("x2",X(T[i]));cross.setAttribute("visibility","visible");
  const tip=$("tip");tip.textContent=`${hm(T[i])}\npanel ${c.seen[i].toFixed(c.nd)} ${c.unit}\ntrue ${c.true[i].toFixed(c.nd)} ${c.unit}`;tip.style.display="block";tip.style.left=Math.min(e.clientX+14,innerWidth-150)+"px";tip.style.top=e.clientY+14+"px"});
 s.addEventListener("pointerleave",()=>{$("tip").style.display="none";cross.setAttribute("visibility","hidden")});
 return n=>{a.setAttribute("d",path(c.true,n));b.setAttribute("d",path(c.seen,n));dot.setAttribute("cx",X(T[n]));dot.setAttribute("cy",Y(c.seen[n]))}});
const rows=D.log.map(r=>{const li=put($("log"),"li");put(li,"time",r.clock);const d=put(li,"div");put(d,"div",r.text,r.kind=="call"||r.kind=="field"?"":"strong");if(r.said)put(d,"div","“"+r.said+"”","said");if(r.note)put(d,"div","Note: "+r.note,"said");return li});
const v=$("verdict"),big=put(v,"strong",(D.handled?"✓ ":"✗ ")+D.outcome+(D.detail&&!D.handled?" ("+D.detail+")":""),D.handled?"good":"bad");
put(v,"p","What it was: "+D.cause+", "+D.truth+".");
put(v,"p",(D.cause_right?"✓ ":"✗ ")+"The operator said: "+(D.said||"nothing"));
put(v,"p",(D.liars_right?"✓ ":"✗ ")+"Lying instruments: "+(D.lying.join(", ")||"none")+". The operator named: "+(D.said_wrong.join(", ")||"none"));
let now=0,timer=null;$("at").max=N;
function show(n){now=n;$("at").value=n;$("clock").textContent=hm(T[n]);charts.forEach(f=>f(n));
 let last=null;rows.forEach((li,i)=>{const on=D.log[i].t<=T[n]||n==N;li.style.visibility=on?"visible":"hidden";if(on)last=li});if(last){const b=$("log");b.scrollTop=Math.max(0,last.offsetTop-b.offsetTop+last.offsetHeight-b.clientHeight)}
 v.classList.toggle("on",n==N)}
function stop(){clearInterval(timer);timer=null;$("play").textContent="Play"}
$("play").onclick=()=>{if(timer)return stop();if(now==N)show(0);$("play").textContent="Pause";timer=setInterval(()=>{now<N?show(now+1):stop()},90)};
$("at").oninput=e=>{stop();show(+e.target.value)};
const tb=$("table"),h=put(tb,"tr");put(h,"th","Time");D.charts.forEach(c=>{put(h,"th",c.tag+" panel");put(h,"th","true")});
T.forEach((t,i)=>{if(i%10)return;const r=put(tb,"tr");put(r,"td",hm(t));D.charts.forEach(c=>{put(r,"td",c.seen[i].toFixed(c.nd));put(r,"td",c.true[i].toFixed(c.nd))})});
show(N);
if(location.hash.startsWith("#t="))show(Math.min(N,+location.hash.slice(3)||0));
</script></body></html>
"""
