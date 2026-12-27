"""Pack what an independent reviewer (for example Claude Science) needs into one file: docs/claude-science/aegis-review.zip.

    python scripts/make-review-package.py

Only physics code, public reference data and the 3D model go in: no settings, no keys, no user data."""
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs/claude-science/aegis-review.zip"
KEEP = ["backend/app/__init__.py", "backend/app/aegis/*.py", "backend/app/orbital_physics/*.py", "backend/app/environment/*.py", "backend/app/decision_engine/*.py", "tests/physics/test_aegis*.py", "tests/physics/data/*.json", "scripts/physics-audit.py", "scripts/aegis-experiment.py",
        "docs/PHASE_12_AEGIS_LABORATORY.md", "docs/AEGIS_SPACECRAFT_AND_LAUNCH.md", "docs/AEGIS_02_MANTA.md", "backend/app/aegis/*.json", "scripts/real-dodges.py", "scripts/blender/wind_test.py", "docs/data/aegis_experiment.json", "docs/data/breakup_comparison.json", "frontend/public/assets/models/aegis-01.glb", "frontend/public/assets/models/aegis-02.glb"]
with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
    z.write(ROOT / "docs/claude-science/REVIEW_REQUEST.md", "1_READ_FIRST.md")
    z.writestr("2_our_answers.json", json.dumps({"warning": "Open only after finishing step 1.", **json.loads((ROOT / "docs/data/physics_audit.json").read_text(encoding="utf-8"))}, indent=1, ensure_ascii=False))
    z.writestr("requirements.txt", "numpy\nscipy\npillow\npytest\n")
    for pattern in KEEP:
        files = sorted(ROOT.glob(pattern))
        assert files, pattern
        for f in files:
            z.write(f, f.relative_to(ROOT).as_posix())
print(OUT, f"{OUT.stat().st_size / 1e6:.1f} MB")
