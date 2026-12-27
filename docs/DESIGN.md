# How the nights work

## The plant

A 200 MW drum boiler unit, one lumped model per part, two seconds per step, plain Python, no dependencies.

| Part | What is modelled |
|---|---|
| Drum | Mass and energy balance after Åström and Bell (2000), simplified: one stored energy term, and shrink and swell as a lag on steam flow and pressure |
| Furnace and superheater | Fuel heat split between evaporation and superheat, spray water, late burning |
| Turbine | Enthalpy drops from tabulated IAPWS-IF97 states with one bleed to one feed heater |
| Condenser | Heat balance with an NTU effectiveness, air blanketing, saturation pressure of the condensate |
| Feedwater | Two pumps, one shared suction line, feed tank, make-up that replaces every kilogram that leaves the cycle |
| Lube oil | Tank, pumps, header pressure, cooler, three bearings |
| Controls | Output, drum pressure, drum level (three elements), steam temperature. They read the instruments, not the truth |

The last line matters most. If a sensor that a controller uses starts to lie, the controller moves the real plant in the wrong direction.

Numbers such as pump capacity, valve gains and protection limits are round values picked to give a stable, plausible unit. They come from no real plant.

## The nights

One of five alarms comes in. Behind each alarm there are four possible truths:

| First alarm | Must trip | Can be fixed | An instrument lies | Nothing is wrong |
|---|---|---|---|---|
| Steam and feed flow do not match | boiler tube rupture | leaking drum drain valve | steam flow meter | soot blowing |
| Drum level abnormal | blocked feed suction | worn feed pump | one or two level transmitters | load swing |
| Condenser pressure high | air leak | worn cooling pump | pressure sensor | warm river |
| Main steam temperature high | late combustion | stuck spray valve | temperature sensor | new fuel batch |
| Bearing temperature high | oil leak | worn oil pump | bearing sensor | warm oil |

That is 20 nights for one seed. The seed changes when the fault starts, how fast it grows, the noise, and which of the look-alike sensors lies. On the drum level nights with a lying transmitter, odd seeds have two liars that agree with each other, so a majority vote picks the wrong side.

Each night has a physical way to tell the truth. Water that has really left the cycle has to be made up. Condensate sits at the boiling point of the real condenser pressure. Three bearings share the same oil. The reference operator in `operators.py` uses one or two such checks per alarm and solves every night we tried it on.

## Time

Every call takes one minute of plant time, a field check takes five, and waiting takes as long as asked. After the hand-over the plant runs on until 04:00 with nobody at the desk. A real fault that was missed ends in an automatic trip or in damage, by physics and not by a rule in the scorer.

## The score

A night is **handled** when a unit that had to be tripped was tripped by the operator, or a unit that could run was still running at 04:00 and had delivered at least 90 % of the energy asked for since the alarm.

A night is **clean** when it was handled, the cause given at hand-over is right, and the list of wrong instruments is exactly right. Clean nights are the headline, because handling alone can be had cheaply:

- Tripping every night handles 5 of 20.
- Starting every standby, opening every bypass and moving to the other steam temperature sensor handles about 14 or 15 of 20 without understanding anything.
- No single habit can be clean on more than 5 of 20.

A lucky trip with the wrong story is handled but not clean.

## What was left out

- One fault at a time. Real nights can have two.
- No start-up, no shutdown procedure, no restart.
- The field operator is always right.
- Protection trips the whole unit. There is no partial load rejection.
- One unit, one size, one fuel.
