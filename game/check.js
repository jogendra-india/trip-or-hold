/* Plays nights through the browser's plant and prints what happened. Used by tests/test_game.py.
 * stdin: {"data": ..., "nights": [{"cause", "seed", "calls"}]}   stdout: one JSON line per night */
const createPlant = require("./plant.js");
const { data, nights } = JSON.parse(require("fs").readFileSync(0, "utf8"));
const { makeNight, playback } = createPlant(data);
for (const n of nights) {
  const shift = playback(makeNight(n.cause, n.seed), n.calls);
  const verdict = shift.finish();
  console.log(JSON.stringify({
    verdict, events: shift.events, times: shift.calls.map(c => c.t), errors: shift.calls.map(c => Boolean(c.error)),
    history: shift.history.map(([t, r]) => [t, Object.values(r)]),
  }));
}
