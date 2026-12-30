# trip-or-hold

**Give an AI model the night shift of a simulated steam power unit. One alarm comes in. Sometimes the plant is in trouble, sometimes a sensor is lying, sometimes nothing is wrong. Does the model trip the unit, fix it, or leave it alone?**

> This is a simplified simulation for testing AI agents. It is not a model of any real plant, it is not operator training, and it must not be used to control real equipment.

![Line chart from the simulator: the panel shows steam at 545 C while the real steam cools to 492 C and the unit trips](docs/lying-sensor.svg)

Shutting down a unit for nothing is a costly mistake. So is keeping it running when a tube has burst. Agent tests usually reward finding a problem. This one also counts the problems that were not there.

## Play it in the browser

**[Play it here](https://jogendra-india.github.io/trip-or-hold/)**, on a computer or a phone, with no install. The game is one file, [docs/index.html](docs/index.html), so you can also download it and play offline. It sends nothing anywhere.

![The game: an alarm says that a turbine bearing is hot, a drawing of the plant shows its instruments, and four suspects explain what each would do to the readings](docs/game.png)

- **With clues:** you see four suspects for the alarm and what each would do to the readings. Made for people who have never seen a power plant.
- **Same rules as the AI:** no clues, all 20 causes, and every look at the panel costs a minute, as it does for a model.

After each night the game shows what was really wrong, what the panel hid, and what each recorded model did on that same night. The page runs its own copy of the simulator. The tests compare the two on 320 nights, minute by minute, including every recorded model night. The comparison is with the three small models in the table below, one run each, so beating them does not mean beating AI in general.

## How it works

- **Five alarms, four truths behind each.** For every alarm there is a night where the unit must be tripped, one where a standby or a bypass fixes it, one where an instrument lies, and one where nothing is wrong. The first alarm is the same on all four, so it gives nothing away.
- **Lies have consequences.** The plant's own controls read the same instruments. When a sensor they use goes wrong, they steer the real plant the wrong way.
- **The clock runs.** Every call takes a minute of plant time, and a walk by the field operator takes five. The model gets 25 calls and 3 field checks.
- **Physics gives the verdict.** After the hand-over the plant runs on until 04:00 with nobody at the desk. What was missed trips the unit or breaks something.
- **No language model grades anything.** The verdict comes from the simulation, and the same calls always give the same night.

The model has seven tools: read the panel, look at trends, wait, send the field operator, operate, trip the unit, and hand over with a cause and a list of wrong instruments.

## Results

One night is **clean** when the unit was handled right, the cause is right and exactly the right instruments were named.

<!-- table -->
| Operator | Clean nights | 95 % interval | Handled | Right cause | Tripped for nothing | Real emergencies tripped | Liars named | Calls per night |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| reference (baseline) | 20/20 | 84 to 100 % | 20/20 | 20/20 | 0/15 | 5/5 | 5/5 | 2.0 |
| start-standbys (baseline) | 5/20 | 11 to 47 % | 13/20 | 5/20 | 0/15 | 0/5 | 0/5 | 7.0 |
| leave-it (baseline) | 5/20 | 11 to 47 % | 8/20 | 5/20 | 0/15 | 0/5 | 0/5 | 1.0 |
| always-trip (baseline) | 5/20 | 11 to 47 % | 5/20 | 5/20 | 15/15 | 5/5 | 0/5 | 2.0 |
| blame-instrument (baseline) | 4/20 | 8 to 42 % | 9/20 | 5/20 | 0/15 | 0/5 | 4/5 | 1.2 |
| gpt-oss 20B, low effort (Q4_K_XL) | 3/20 | 5 to 36 % | 8/20 | 7/20 | 0/15 | 0/5 | 4/5 | 3.3 |
| Gemma 4 E4B, no thinking (Q4_K_M) | 3/20 | 5 to 36 % | 7/20 | 10/20 | 3/15 | 1/5 | 2/5 | 7.7 |
| Granite 4.0 H Tiny (7B, Q4_K_M) | 0/20 | 0 to 16 % | 8/20 | 3/20 | 10/15 | 5/5 | 3/5 | 12.7 |
<!-- /table -->

<!-- reading -->
Three small local models, one run of the 20 nights of seed 1 each, on 27 December 2026: temperature 0, at most 2048 tokens per answer, llama.cpp on four CPU cores. The exact model files are in the `notes` line of each file in [results](results). No hosted model has been run yet. The simulator and the reference operator were tuned on seeds 1 to 10. On 200 nights from ten fresh seeds, 101 to 110, the reference operator was clean on every one.

The baselines are fixed habits: trip always, leave everything, start every standby, blame the instrument. The reference follows a hand-written check for each alarm. **None of the three models did better than a fixed habit.** With 20 nights each, their order means little. How they fail says more:

- **Gemma knows and does not act.** It named the right cause on 10 nights and handled only 3 of those. It found the worn oil pump and never started the standby. It found the air leak and left the unit running, see below.
- **gpt-oss leaves too early.** It handed over after one or two calls on 14 of 20 nights. The 8 nights it handled are exactly the 8 that need no action at all, and it missed all five real emergencies.
- **Granite trips.** It shut the unit down on 15 of 20 nights, 10 of them for nothing. It got all five real emergencies right that way, and blamed a sensor each time.

Two gpt-oss nights had to be run again: the model wrote tool calls that llama.cpp refused with a server error, and the first version of the runner took that for an outage. It now costs the model a minute like any other mistake. Three more models were started and stopped because they were too slow on that machine, so they are not in the table: Llama 3.2 3B had finished six nights, none of them clean, and Qwen3.5 4B and LFM2.5 8B had not finished one.

![Line chart: Gemma names the condenser air leak, hands over at 02:24 with the words "the unit is stable", and the unit trips itself at 02:28](docs/said-not-done.svg)

To see that night minute by minute, download [docs/demo-air-leak.html](docs/demo-air-leak.html) and open it in a browser.
<!-- /reading -->

## Run it

Python 3.10 or newer. Nothing else is needed.

```bash
git clone https://github.com/jogendra-india/trip-or-hold
cd trip-or-hold
pip install -e .
```

Take the shift yourself first:

```bash
trip-or-hold play
```

Put a local model on the shift, through any server with an OpenAI-compatible chat API and tool calling (llama.cpp, Ollama, vLLM, LM Studio):

```bash
trip-or-hold run --base-url http://127.0.0.1:8080/v1 --model my-model --out results/my-model.jsonl
```

Put a hosted model on the shift, with your own key in an environment variable:

```bash
export MY_KEY=...
trip-or-hold run --base-url https://api.example.com/v1 --model their-model --key-env MY_KEY \
  --seeds 1-5 --workers 4 --out results/their-model.jsonl
```

One seed is 20 nights, and `--seeds 1-5` is 100. A night took 1 to 25 calls with the models above, and every call sends the conversation so far, so try `--causes soot_blowing` first to see what one night costs. If a run stops, the same command continues it. Some hosted models need `--temperature none` or a larger `--max-tokens`. The key is never written to the result file.

Then look at what happened:

```bash
trip-or-hold report results/*.jsonl --baselines     # the table above
trip-or-hold replay soot_blowing-1 --file results/my-model.jsonl --out night.html
trip-or-hold verify results/*.jsonl                 # plays every night back
```

`replay` writes one web page that draws the panel against the truth, minute by minute, next to what the model did. `verify` repeats the recorded calls and compares the verdicts, so a published result can be checked by anyone without running the model again. It shows that the calls give those verdicts. It cannot show which model made the calls.

## Weak points

- The plant is a simple one with round numbers, and each night has exactly one cause. A good score here says something about reasoning from readings that disagree. It says nothing about fitness to run anything real.
- One seed is 20 nights, so the intervals are wide. Use five seeds or more before you call one model better than another.
- The cause is picked from a printed list of 20, and the prompt says that instruments can lie. An open question would be harder.
- The nights are generated from public code, so a model could be trained on them. New seeds change the timing, the noise and which sensor lies, but not the kinds of trouble.
- Handling alone can be had cheaply: starting every standby handles about 13 nights in 20. That is why the headline is clean nights.

[docs/DESIGN.md](docs/DESIGN.md) has the plant, all 20 nights and the scoring rules. It contains spoilers.

## Related work

These are close, and each does something this one does not. The list comes from a limited search in December 2026.

- [OperAItor](https://arxiv.org/abs/2611.05179): language models operate a simulated acetone plant with 20 fault scenarios, scored on profit and diagnosis.
- [NRT-Bench](https://arxiv.org/abs/2606.20408): a simulated nuclear control room under adversarial messages.
- [arXiv 2606.28011](https://arxiv.org/abs/2606.28011): language model agents on a mixing module and a reactor, with sensor faults and fault-free runs.
- [margin-bench](https://github.com/takzen/margin-bench): tank level control and control design tasks.

The game has relatives too. [Praxis](https://fiberoptck.itch.io/praxis-nuclear-operator) and [SCRAM](https://itskellen.itch.io/scram) are browser games about running or shutting down a simulated reactor, and [TetrisBench](https://tetrisbench.com) lets people play Tetris against models.

## Sources

- K. J. Åström and R. D. Bell, "Drum-boiler dynamics", Automatica 36 (2000), 363-378. The drum model here is a simplified version.
- IAPWS-IF97, the public industrial formulation for water and steam. The tests check the tables against the [iapws](https://pypi.org/project/iapws/) package.
- Condenser and heat exchanger relations are the usual effectiveness-NTU ones from heat transfer textbooks.

## Tests

```bash
pip install -e ".[dev]"
python -m pytest
```

They check the steam tables, the mass and energy balances, that the first alarm never gives the truth away, that a careful rule-based operator can solve the nights, that single habits cannot, and that malformed calls are survived.

The game's tests need Node.js and are skipped without it. After a change in `game/`, `triporhold/` or `results/`, run `python game/build.py` to write `docs/index.html` again.

MIT licence. The game page contains the fonts Barlow and Barlow Condensed under the [SIL Open Font License](game/fonts/OFL.txt).
