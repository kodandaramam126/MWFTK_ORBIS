# Independent review of the AEGIS laboratory

You are the independent reviewer of a student project (team MWFTK, VYOMA). Please be strict. We want to find mistakes, not to be praised.

The project simulates how a hypothetical 250 kg satellite, AEGIS-01, avoids space debris, how it is launched, and how debris evolves. It is not flight software.

## Rule

Work in two steps. **Do step 1 without opening `2_our_answers.json` or the results in `docs/data`.**

## Step 1: calculate these yourself, with your own code

1. **Hall thruster.** Xenon, 300 V, 4.5 A, current utilisation 0.70, voltage utilisation 0.95, mass utilisation 0.95, thrust correction 0.915, and 6 % of the gas fed to the cathode. Thrust, specific impulse, total efficiency? At which voltage would 1470 W give 0.1 N?
2. **Avoidance.** Circular orbit at 550 km, 250 kg. What along-track speed change, 23.5 hours before the encounter, moves the satellite 1.15 km along its path? How much propellant at 1500 s and at 220 s?
3. **Collision probability.** Two objects meet at 90°, both at 7.585 km/s. Miss distance 20 m radial and 40 m along-track. 1-sigma errors (radial, along, cross): satellite 20, 100, 20 m; debris 50, 400, 50 m, each in its own frame. Combined radius 1.18 m. Probability? Is the 2-D short-encounter method valid here?
4. **Shadow.** Longest time in the Earth's full shadow per orbit at 550 km.
5. **Sling.** Load at 8,000 km/h on a 50 m arm. Compressive stress in the walls of a 1 × 1 × 0.95 m box of 250 kg with 1 mm of aluminium in total. Would any realistic design of this satellite survive?
6. **Climb.** Continuous 0.1 N in sunlight only (62 % of the time) from 450 to 550 km with 250 kg. Days and xenon?
7. **Rocket.** Three solid stages: propellant 87, 7.7 and 4.5 t; burn times 114.6, 124.0 and 103.9 s; ignition at 0, 123.7 and 394.0 s; about 119 t at lift-off; launch azimuth 135° from 13.7° N into a 450 km, 37.2° orbit. Which altitudes do you expect at 158.4 and 394 s? ISRO publishes 149 and 429 km.
8. **Break-up.** NASA Standard Breakup Model, 905 kg destroyed: fragments of 10 cm or more? What share would still orbit 3.9 years after a break-up at 790 km?

9. **Sling to orbit.** A 10 t projectile, 1.1 m wide, drag coefficient 0.12, leaves at 2222 m/s and 45° from 100 m height. Speed at 60 km? It then drops a 1.5 t shell and has two stages: 5.4 t of propellant at 320 s with 1.08 t empty, and 1.516 t at 330 s with 0.304 t empty. Can it bring 200 kg into a 450 km orbit? Which of these numbers is least believable for hardware that must survive 10,000 g?
10. **Xenon veil.** A satellite passes a dead rocket stage (1,400 kg, 14 m²) at 200 m; the two orbits, at 560 km, cross at 90°. It releases 1.5 kg of xenon in 0.3 s through a nozzle at 300 K; the flow falls off as cos²⁰ of the angle from the axis. How much gas per m² lies on the stage's straight path? Speed change with a drag coefficient of 2.2? Shift after 24 hours? Then the same for a pair that meets at 14.6 km/s at 991 km: how much larger does the miss distance get? Has a flyby release of electric-propulsion gas to separate two dead objects been published before?
11. **Late dodging.** 250 kg at 550 km, 44 N straight up, specific impulse 232 s. Smallest speed change that lifts the satellite by 100 m after 20 minutes? Where is it after exactly one orbit, and what does the second push cost? In two-dimensional Gaussian errors of 35 m (height) and 241 m (sideways) with an expected miss of 10 m and 40 m, how likely is a hit on a target of 2.0 × 0.32 m plus a wing line of 5.5 × 0.022 m, for debris of 0.5 m? Read `docs/AEGIS_02_MANTA.md`: which claims are too strong, and has a satellite shaped by encounter statistics been proposed before?

## Step 2: compare and criticise

Open `2_our_answers.json`, then the code in `backend/app/aegis`. `python scripts/physics-audit.py` repeats our own checks. Please answer:

- Where do your numbers differ from ours by more than 5 %, and who is right?
- Which formula is used outside its range of validity?
- Which assumption matters most, and is it stated clearly enough?
- Our adaptive rule for the time of a manoeuvre: is the comparison with the fixed rules fair? We found that it does **not** extend the lifetime. Is that conclusion sound?
- Which claims should be weakened or removed?
- Literature: what has been published on (a) resource-aware timing of avoidance manoeuvres, (b) choosing between several avoidance methods, (c) low-thrust avoidance including the return to the orbit? Is anything here new? Give only papers you have opened, with links.

End with a table: finding, severity (high, medium, low), evidence, proposed fix.

## What we already know is weak

One average atmosphere without the solar cycle; assumed position errors; typical strength limits without structural analysis; estimated empty masses and steering of the rocket; a break-up model that loses fragments too early.
