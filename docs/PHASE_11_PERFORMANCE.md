# Phase 11: performance

Built-in benchmark (`/simulator?bench=8&env=<view>`), 1920×1080, 8 s per run, 1,533 live objects, headless Edge, development build, one run each, 2026-12-22. The display limit is 60 FPS.

| View | RTX 4050: average / lowest second / p95 | Intel UHD: average / lowest second / p95 |
|---|---|---|
| Original | 54 / 42 / 18 ms | 34 / 31 / 50 ms |
| Near-Earth (enhanced) | 60 / 60 / 17 ms | 28 / 26 / 66 ms |
| Earth orbital network | 60 / 60 / 17 ms | 28 / 27 / 67 ms |
| Earth–Moon | 60 / 60 / 17 ms | 59 / 50 / 17 ms |
| Full solar system | 60 / 60 / 17 ms | 54 / 10 / 17 ms |

- **RTX 4050:** the 60 FPS target is met in every new view. Original's lower figure is one 222 ms hitch in the first run after start-up, so it does not show that the new views are faster.
- **Integrated GPU:** the enhanced Earth costs about 15 % against Original. Switching off Atmosphere or Clouds under Layers should recover some of it (not measured).
- **Bug found by this benchmark:** the solar views first ran at 13 FPS, because the star map was reloaded on every update. Fixed before the figures above.
- **Network:** about 2 KB every 30 s while a solar view is open, plus the orbit paths once an hour.
- **Bundle:** 1,652 to 1,684 kB (472 to 483 kB compressed). The cloud map adds 2.8 MB, loaded only by the new views.
- **Not measured:** CPU and GPU utilisation, GPU memory, catalogues above 1,533 objects, and a second laptop.
