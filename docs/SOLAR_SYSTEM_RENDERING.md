# Solar-system rendering

| | True scale | Educational scale |
|---|---|---|
| Distances | 10 scene units per au | Proportional to the square root of the distance; directions unchanged |
| Radii | Same factor as distances | Compressed; the Sun is capped |
| Moon distance | Same factor (about 60 Earth radii) | 8 displayed Earth radii in Earth–Moon, 2.2 elsewhere |
| Label | TRUE SCALE; dots mark bodies too small to see | **NOT TO SCALE** |

All of this is in `simulation/environment/scales.ts` and affects drawing only. The panel always shows real values.

- **Camera.** The focused body sits at the scene origin, so close-ups stay stable at Neptune's distance. "Up" is the ecliptic north pole.
- **Earth–Moon, educational.** Other planets are left out, because compression would place them between the Earth and the Moon.
- **Earth's shadow.** Drawn with the true umbra and penumbra radii at each distance. From the side the Moon can appear inside it while being far in front or behind, so the panel states the real angle.
- **Satellites.** The same server samples and display motion as the main scene, in proportion to the drawn Earth.
- **Clouds.** A representative map, not current weather.
- **Not modelled.** Planet rotation phase and planetary moons other than ours.
