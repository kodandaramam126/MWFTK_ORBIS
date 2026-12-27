# AEGIS-02 "Manta": a satellite built to dodge

A design study by team MWFTK. Nothing has been built or flown. Page: **Laboratory → The spacecraft → AEGIS-02**.

## The question

Must a satellite know about a collision 24 hours ahead? No. That habit comes from people on the ground, few radio contacts, weak engines, and from dodging along the path, where the position error is largest. The engines of AEGIS-02 need 20 minutes and 25 g of fuel for a 100 m dodge, and it is back in its old place after one orbit. Whether the warnings are good enough for that is the first of three hard questions below.

## What real warnings say

`scripts/real-dodges.py` reads ESA's public set of 13,154 real close approaches (162,634 warnings). Only totals are stored in this repository.

| Finding | Number | What it means for the design |
|---|---|---|
| Objects arrive horizontally | half within 0.2°, 96 % within 5° | thin from the side, armour and cameras only around the rim |
| Height is known best | half a day before: 35 m in height, 339 m along the path | dodge up or down |
| Early alarms are mostly false | 24 h before: 12 of 15 | decide late |
| Some real threats come late | 24 h before: 2 of 5 had raised no alarm | be able to act late |
| Short jumps are enough | the 33 most serious cases: at most 145 m | small engines suffice |

The alarm counts are small, because serious cases are rare.

## The satellite

2.2 m long, 7.8 m across, 32 cm thick, 250 kg. 23 parts, all in the 3D model. Seen from the side it shows about 0.7 m²; the box-shaped AEGIS-01 with its wings towards the Sun shows 1.2 to 6.9 m².

Six layers of protection, one for every warning time:

1. **Plan** (days): the plasma engine shifts the orbit.
2. **Glide** (hours): the wings turn into the thin air. No fuel.
3. **Boomerang jump** (minutes to hours): a small push straight up or down.
4. **Sprint** (seconds): both engines at full power, 79 m in 30 s.
5. **Thin line** (2 to 20 seconds): the wings snap flat and a wing tip turns towards the debris. Starlink satellites [already duck](https://space-safety.starlink.com/docs/space-safety-articles/starlink_cola_conops/) in a similar way.
6. **Armoured rim** (no warning): stops pieces of about 2.8 mm. The wings have no armour.

**Why a boomerang.** A vertical push does not change the length of the orbit. After one round the satellite passes its old place again, and an equal push the other way stops the motion. Checked with an integrated orbit: 1.5 cm off after one round.

**14,000,605 futures.** The position of the debris is uncertain. The dodge brain follows it through 14 million possible futures, counts the hits, and takes the smallest jump that leaves fewer than one in a million. The count agrees with the exact integral.

**Wind test.** `scripts/blender/wind_test.py` shoots 1.6 million test particles at the finished 3D model. A plate across the flow gets a drag coefficient of 2.31; theory says 2.33. Flying as a knife, AEGIS-02 meets half the air resistance of AEGIS-01.

## Three hard questions

**1. Are the warnings fresh enough?** Mostly. New warnings come about every 8 hours; the last one is typically 6 hours old. In a blind test on 4,877 real events, the jump was chosen with an old warning and judged with the last one, which the satellite never saw.

| Decides | Jumps | Not needed | Real threats solved |
|---|---|---|---|
| 72 h before | 67 | 62 | 3 of 6 |
| 24 h before | 27 | 21 | 4 of 6 |
| 8 h before | 11 | 5 | 5 of 6 |

Six threats is a small number. In 25 events the position was too unclear to plan a jump. Manta does not provide fresher tracking.

**2. Is it better than an ordinary satellite?** Against a box that also ducks, by only 14 % for tracked objects, and only because Manta turns a wing tip towards the debris. The jump does the work, and the box could have it too. The flat shape helps against small pieces that come without warning, as long as the wings are flat.

**3. Does it know its own position?** Its height to about 3 m, against 35 m for the debris. Both errors, and jumps that come out 5 % too short or too long (assumed), are now in every result.

## What is new, and what is not

Known: flat satellites ([DiskSat](https://aerospace.org/disksat), flying edge-on since December 2025), satellites that steer themselves (Starlink, [355,000 manoeuvres in a year](https://en.cite-espace.com/space-news/starlink-more-than-355000-collision-avoidance-maneuvers-in-one-year/)), [radial dodges for late warnings](https://re.public.polimi.it/bitstream/11311/1251893/1/COLOC01-23.pdf), [dodging with air drag](https://arxiv.org/abs/2302.06893). Our proposal is to shape one whole satellite around the statistics of real encounters: thin, armoured, watchful and strong exactly where they demand it. A short search did not find this combination. That does not prove that it is new.

## Limits

- For tracked objects the flat shape hardly beats a box that ducks. The jump does the main work.
- An early dodge along the path needs less fuel, if the false alarms are accepted.
- The position errors are those stated in the warnings. Real ones are often larger.
- Only one or two objects are checked, not all traffic. Warnings must arrive within minutes. Rules for decisions on board do not exist yet; here an operator approves the limits beforehand.
- The mass margin is 9 %; 20 % would be usual. No structural, thermal or vibration analysis was made. Turning in the wind is not simulated.
