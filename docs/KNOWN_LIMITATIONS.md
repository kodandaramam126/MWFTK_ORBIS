# Known limitations

**Not tested**
- Space-Track access: no login on the development laptop. The rules were tested with a simulated server.
- A real CDM from an operator: only the standard's printed sample was available.
- Two paired laptops with the new pages.
- Any real spacecraft, engine or flight software.

**Physics**
- No drag, solar pressure or Sun and Moon gravity in response studies. At low heights or over several days this matters.
- Mass and force-model errors are not sampled. Covariance realism cannot be judged.
- Spacecraft power, heat and duty cycles are not modelled.

**Method**
- The search is a grid with six directions. It proves neither the smallest burn nor that none exists.
- New encounters are checked against about 1,500 live objects, not the full public catalogue of tens of thousands. "No new encounter" means none among those.
- Secondary approaches are judged by distance only.

**Product**
- Studies are kept in memory and lost on restart.
- The home page's films come from a media host; offline, painted planets replace them.
- Historical risk models: the 5-day model misses 12 of 14 dangerous test events ([MODEL_EVALUATION.md](MODEL_EVALUATION.md)).
