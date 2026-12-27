# AEGIS-01: the spacecraft, its launch, and the proof

A design study by team MWFTK. Nothing here has been built or reviewed by a space agency. ISRO is not involved.

## The spacecraft

`backend/app/aegis/spacecraft.py` defines every part once. The Blender model (`scripts/blender/build_aegis.py`), the laboratory and the tests read the same file. All geometry and textures are made by that script; no third-party models are used.

| | |
|---|---|
| Mass | 250 kg, of which 5 kg propellant and 14 % margin |
| Size | 1.0 × 1.0 × 0.95 m box, 10.7 m across the wings |
| Power | 2.2 kW from 8.4 m² of solar cells after ageing; 1.2 kWh battery |
| Plasma engine | 0.1 N, 1500 s, 1.47 kW: 237 m/s from 4 kg of xenon |
| Chemical engine | 10 N, 220 s: 8.6 m/s from 1 kg of hydrazine, for emergencies |
| Safety | Whipple shield, laser reflectors, drag sail, docking fixture, debris sentinel (the last two are our proposals) |

The engine follows the equations of Goebel & Katz (JPL). With the published settings of the SPT-100 they give 80.3 mN; 80 mN were measured. Our engine corresponds to 229 V and 6.4 A.

## The launch

`backend/app/aegis/launch.py` flies a rocket with the published figures of ISRO's SSLV: propellant masses, burn times, peak thrust, size and event times. **Estimated, because not published:** empty masses, motor efficiency, nozzle size, drag and steering.

| Real SSLV-D2 flight | ISRO | Model | |
|---|---|---|---|
| Second-stage ignition, 123.7 s | 94 km | 93.1 km | used to find the steering |
| Nose-cone separation, 158.4 s | 149 km | 145.0 km | independent |
| Second-stage separation, 384.2 s | 423 km | 423.6 km | used to find the steering |
| Third-stage ignition, 394.0 s | 429 km | 428.2 km | independent |
| Third-stage separation, 674.9 s | 450 km | 450.0 km | used to find the steering |

The rocket reaches 450 km. The plasma engine then climbs to 550 km in 2.6 days with 0.95 kg of xenon.

## Can a ground sling do it?

No. A kinetic launcher of the published size (100 m chamber, 8,000 km/h) loads its cargo with about 10,000 g.

| Part | Load in the sling / what it can take | On the rocket |
|---|---|---|
| Telescope mirror | 77 × | 8 % |
| Reaction-wheel bearings | 32 × | 3 % |
| Folded solar wing | 24 × | 2 % |
| Box walls | 12 × | 1 % |
| Hydrazine tank | 6 × | 1 % |

The arm would have to be 3.8 km long for the satellite to survive. Stronger walls alone would take 74 % of its mass. **What fits instead:** the rocket for the satellite, and the sling, at most, for rugged supplies such as a 24 cm titanium ball with 10 kg of xenon, brought to the docking fixture by a servicing craft. That is an idea, not an existing service.

The strength limits are typical values. The mirror, bearing, bolt and tank figures need a real structural analysis before anyone builds this.

## The slingshot launch, live

The page **The launch → The slingshot launch** shows a 100 m kinetic launcher from the first turn of the arm to orbit. Calculation: `backend/app/aegis/sling.py`. Scene: `SlingScene.tsx`. Model: `sling.glb`, built by `scripts/blender/build_aegis.py -- --only sling`.

**Published:** the 100 m chamber, 8,000 km/h and about 200 kg of cargo. **Estimated by us:** everything else, above all the 10-tonne projectile and engines that survive 10,000 g.

| | |
|---|---|
| Speed of the arm | 424 turns a minute |
| Pull of the projectile | about 100,000 tonnes |
| Carbon fibre in the arm | 100 t |
| Electricity | 30 MWh, before losses |
| Air pressure on the nose at the exit | 3.0 MPa |
| Orbit | 450 km, 200 kg of cargo, 186 kg of propellant left |
| Propellant | 6.9 t |

**It stands by itself.** The chamber is an upright wheel on level ground, like the test machine in New Mexico, on four legs whose feet are 68 m apart. The outside air presses on each lid with 91,000 tonnes, so it needs roughly 12,600 tonnes of steel. A 216 km/h storm would have to push 2.7 times harder to tip it. This is a rough estimate (`sling.stand`), not a structural design.

**The sky is real.** Sun, stars and Milky Way are at their true places for 26 January 2027, 12:45 in India, and turn as the craft flies. The wheel of the mouse zooms like a camera lens: the whole picture grows, not only the spacecraft.

A release at 45° needs the least propellant. The throw alone cannot reach orbit: two small engine stages do most of the work.

**Load AEGIS-01** puts our satellite into the sling. Its telescope mirror fails 47 seconds after the start, at 131 g.

Hard problems we did not solve: the clamp must open within 39 millionths of a second; the projectile still turns seven times a second when it is let go; a 42-tonne counterweight must be dropped at the same instant. Safety along the flight path was not studied.

## The Xenon Veil: our proposal

Page **The Xenon Veil**. Calculation: `backend/app/aegis/veil.py`. Scene: `VeilScene.tsx`.

Two dead objects are about to collide. Neither can steer. AEGIS-01 flies past one of them at 200 m and blows 1.5 kg of xenon across its path. The object hits about 2 g of it at 10.7 km/s and slows by 18 mm/s. A day later it arrives kilometres away.

| Case, veil 24 h before | Without | With (middle) | 19 of 20 do better than |
|---|---|---|---|
| Two rocket stages, made up | direct hit | 2.2 km | 1.2 km |
| IRAS and GGSE-4, January 2020 | 47 m | 254 m | 147 m |
| Cosmos 2004 and a rocket stage, October 2020 | 11 m | 287 m | 160 m |

**Why the real cases gain less.** They were almost head-on. Being late on the same line hardly helps, so only 12 % of the shift counts. The model includes this.

**Where the idea stands.** Known: braking a dead object with a cloud brought up by a suborbital rocket ([Dupont et al. 2019](https://www.eucass.eu/doi/EUCASS2019-0724.pdf)); pushing with an engine plume after a rendezvous. Our proposal: a satellite already in orbit, a fast flyby, and the propellant of its own plasma engine, brought up by the sling. A short search did not find this combination, which does not prove it is new.

**Not solved.** Passing at 200 m needs a sensor that is still a concept. Forecasts must be good enough a day ahead. The two real cases lie at 900 and 991 km; reaching them from 550 km takes most of the xenon tank. We did not calculate how the push turns the object, or whether its new path is free. The areas of the objects, the shape of the jet and the valve are assumed.

## The proof

`scripts/physics-audit.py` checks 43 numbers against flight data, trusted models, exact formulas, random trials and the 3D model itself. 41 agree. Two do not, and stay in the list: the break-up model loses fragments too early (71 % left after 3.9 years, NASA counted 84 % and 80 %).

The audit found a real mistake: the calculations used 1.14 m² for the satellite's front, but the 3D model showed 1.65 m². The telescope, the shield's overhang and the boxes on top had been left out. The design now says 1.63 m², and the AEGIS-01 mission uses it.

Known gaps are listed on the page and in the script.
