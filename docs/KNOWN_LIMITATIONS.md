# Known limitations

**Not tested**
- Space-Track access: no login on the development laptop. The rules were tested with a simulated server.
- A real CDM from an operator: only the standard's printed sample was available.
- Two paired laptops with the new pages.
- Any real spacecraft, engine or flight software.

**Physics**
- No drag, solar pressure or Sun and Moon gravity in response studies. At low heights or over several days this matters.
- Force-model errors are not sampled. Covariance realism cannot be judged, and the two objects' errors are assumed independent.
- Slow encounters: the risk after a burn is not supported.
- Spacecraft power, heat and duty cycles are not modelled.

**Method**
- The search is a grid with six directions. It proves neither the smallest burn nor that none exists.
- The robust deadline is the latest robust burn *found*. A later one may exist.
- New encounters are checked against about 1,500 live objects, not the full public catalogue of tens of thousands. "No new encounter" means none among those.
- Secondary approaches are judged by distance only.

**Product**
- A study takes about 10 to 20 seconds, and up to a minute on a laptop that is saving power.
- A CDM's sender is not authenticated. VYOMA checks the form, not the source.
- Studies are kept in memory and lost on restart.
- The home page's films come from a media host; offline, painted planets replace them.
- Historical risk models: the 5-day model misses 12 of 14 dangerous test events ([MODEL_EVALUATION.md](MODEL_EVALUATION.md)).
