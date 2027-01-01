"""Conjunction Data Message reader: CCSDS 508.0-B-1 (June 2013, with Technical Corrigenda 1 and 2), KVN and XML.

The original text is kept unchanged with its SHA-256, every normalised value names the field it came from, unknown
fields are kept (never dropped), and nothing missing is filled in. Units in a message must equal the units in the
standard's tables (section 6.2.4); a different unit is an error, not something to guess around.
States and covariance in a CDM are given AT TCA (section 5.2.2) and every time is UTC (section 6.2.3.4).
"""
from __future__ import annotations

import hashlib
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

PARSER_VERSION = "vyoma-cdm-1.0"
MAX_CHARS = 500_000

HEADER = ("CCSDS_CDM_VERS", "CREATION_DATE", "ORIGINATOR", "MESSAGE_FOR", "MESSAGE_ID")
RELATIVE = ("TCA", "MISS_DISTANCE", "RELATIVE_SPEED", "RELATIVE_POSITION_R", "RELATIVE_POSITION_T", "RELATIVE_POSITION_N",
            "RELATIVE_VELOCITY_R", "RELATIVE_VELOCITY_T", "RELATIVE_VELOCITY_N", "START_SCREEN_PERIOD", "STOP_SCREEN_PERIOD",
            "SCREEN_VOLUME_FRAME", "SCREEN_VOLUME_SHAPE", "SCREEN_VOLUME_X", "SCREEN_VOLUME_Y", "SCREEN_VOLUME_Z",
            "SCREEN_ENTRY_TIME", "SCREEN_EXIT_TIME", "COLLISION_PROBABILITY", "COLLISION_PROBABILITY_METHOD")
AXES = ("R", "T", "N", "RDOT", "TDOT", "NDOT", "DRG", "SRP", "THR")
COV6 = [f"C{AXES[i]}_{AXES[j]}" for i in range(6) for j in range(i + 1)]
COV9 = [f"C{AXES[i]}_{AXES[j]}" for i in range(6, 9) for j in range(i + 1)]
STATE = ("X", "Y", "Z", "X_DOT", "Y_DOT", "Z_DOT")
OBJECT = ("OBJECT", "OBJECT_DESIGNATOR", "CATALOG_NAME", "OBJECT_NAME", "INTERNATIONAL_DESIGNATOR", "OBJECT_TYPE",
          "OPERATOR_CONTACT_POSITION", "OPERATOR_ORGANIZATION", "OPERATOR_PHONE", "OPERATOR_EMAIL", "EPHEMERIS_NAME", "COVARIANCE_METHOD",
          "MANEUVERABLE", "ORBIT_CENTER", "REF_FRAME", "GRAVITY_MODEL", "ATMOSPHERIC_MODEL", "N_BODY_PERTURBATIONS", "SOLAR_RAD_PRESSURE",
          "EARTH_TIDES", "INTRACK_THRUST", "TIME_LASTOB_START", "TIME_LASTOB_END", "RECOMMENDED_OD_SPAN", "ACTUAL_OD_SPAN",
          "OBS_AVAILABLE", "OBS_USED", "TRACKS_AVAILABLE", "TRACKS_USED", "RESIDUALS_ACCEPTED", "WEIGHTED_RMS", "AREA_PC", "AREA_DRG",
          "AREA_SRP", "MASS", "CD_AREA_OVER_MASS", "CR_AREA_OVER_MASS", "THRUST_ACCELERATION", "SEDR", *STATE, *COV6, *COV9)
MUST_HEADER = ("CCSDS_CDM_VERS", "CREATION_DATE", "ORIGINATOR", "MESSAGE_ID")
MUST_RELATIVE = ("TCA", "MISS_DISTANCE")
MUST_OBJECT = ("OBJECT", "OBJECT_DESIGNATOR", "CATALOG_NAME", "OBJECT_NAME", "INTERNATIONAL_DESIGNATOR", "EPHEMERIS_NAME",
               "COVARIANCE_METHOD", "MANEUVERABLE", "REF_FRAME", *STATE, *COV6)
FRAMES = ("GCRF", "EME2000", "ITRF")


def _cov_unit(k: str) -> str | None:
    a, b = k[1:].split("_")
    if "DRG" in (a, b) or "SRP" in (a, b) or "THR" in (a, b):
        return None  # the consider-parameter rows are kept as written and not used in a calculation
    return {0: "m**2", 1: "m**2/s", 2: "m**2/s**2"}[a.endswith("DOT") + b.endswith("DOT")]


UNITS: dict[str, str] = {
    **{k: "m" for k in ("MISS_DISTANCE", "RELATIVE_POSITION_R", "RELATIVE_POSITION_T", "RELATIVE_POSITION_N", "SCREEN_VOLUME_X", "SCREEN_VOLUME_Y", "SCREEN_VOLUME_Z")},
    **{k: "m/s" for k in ("RELATIVE_SPEED", "RELATIVE_VELOCITY_R", "RELATIVE_VELOCITY_T", "RELATIVE_VELOCITY_N")},
    **{k: "km" for k in STATE[:3]}, **{k: "km/s" for k in STATE[3:]},
    "RECOMMENDED_OD_SPAN": "d", "ACTUAL_OD_SPAN": "d", "RESIDUALS_ACCEPTED": "%", "AREA_PC": "m**2", "AREA_DRG": "m**2", "AREA_SRP": "m**2",
    "MASS": "kg", "CD_AREA_OVER_MASS": "m**2/kg", "CR_AREA_OVER_MASS": "m**2/kg", "THRUST_ACCELERATION": "m/s**2", "SEDR": "W/kg",
    **{k: u for k in COV6 if (u := _cov_unit(k))}}
NUMERIC = {*UNITS, *COV9, "COLLISION_PROBABILITY", "WEIGHTED_RMS"}


class CdmError(ValueError):
    """The message cannot be read as a CDM. `problems` lists every reason found."""

    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems[:6]) + (f" (and {len(problems) - 6} more)" if len(problems) > 6 else ""))
        self.problems = problems


def parse_time(t: str) -> datetime:
    """CCSDS calendar (2010-03-12T22:31:12.000) or day-of-year (2010-071T22:31:12.000) time, UTC, optional Z."""
    m = re.fullmatch(r"(\d{4})-(?:(\d{2})-(\d{2})|(\d{3}))T(\d{2}):(\d{2}):(\d{2})(?:\.(\d+))?Z?", t.strip())
    if not m:
        raise ValueError(f"'{t}' is not a CCSDS time")
    y, mo, da, doy, h, mi, s, frac = m.groups()
    day = f"{y}-{doy}" if doy else f"{y}-{mo}-{da}"
    d = datetime.strptime(f"{day} {h}:{mi}:{s}", "%Y-%j %H:%M:%S" if doy else "%Y-%m-%d %H:%M:%S")
    return d.replace(microsecond=int((frac or "0")[:6].ljust(6, "0")), tzinfo=timezone.utc)


def _read_kvn(text: str) -> tuple[dict, list[dict], list[str]]:
    shared: dict = {}
    objects: list[dict] = []
    comments: list[str] = []
    problems: list[str] = []
    for n, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        if line.startswith("COMMENT"):
            comments.append(line[7:].strip())
            continue
        if "=" not in line:
            problems.append(f"line {n}: not 'KEYWORD = value'")
            continue
        k, v = (p.strip() for p in line.split("=", 1))
        m = re.fullmatch(r"(.*?)\s*\[([^\]]*)\]", v)
        v, unit = (m.group(1).strip(), m.group(2).strip()) if m else (v, None)
        if k == "OBJECT":
            objects.append({})
        target = objects[-1] if objects else shared
        if k in target:
            problems.append(f"line {n}: {k} is given twice")
        target[k] = (v, unit)
    if not text.lstrip().startswith("CCSDS_CDM_VERS"):
        problems.append("the first line must be CCSDS_CDM_VERS")
    if problems:
        raise CdmError(problems)
    return shared, objects, comments


def _read_xml(text: str) -> tuple[dict, list[dict], list[str]]:
    if re.search(r"<!\s*(DOCTYPE|ENTITY)", text, re.I):
        raise CdmError(["DOCTYPE and ENTITY declarations are not accepted"])  # entity-expansion attacks
    try:
        root = ET.fromstring(text.strip())
    except ET.ParseError as exc:
        raise CdmError([f"not well-formed XML: {exc}"]) from None
    tag = lambda e: e.tag.rsplit("}", 1)[-1]  # noqa: E731
    cdm = root if tag(root) == "cdm" else next((e for e in root.iter() if tag(e) == "cdm"), None)
    if cdm is None:
        raise CdmError(["no <cdm> element"])
    if sum(tag(e) == "cdm" for e in root.iter()) > 1:
        raise CdmError(["the file holds more than one CDM: give them one at a time"])
    shared: dict = {"CCSDS_CDM_VERS": (cdm.get("version", ""), None)}
    objects: list[dict] = []
    comments: list[str] = []
    problems: list[str] = []

    def walk(e, target):
        for c in e:
            if tag(c) == "segment":
                objects.append({})
                walk(c, objects[-1])
            elif len(c):
                walk(c, target)
            elif tag(c) == "COMMENT":
                comments.append((c.text or "").strip())
            elif tag(c) in target:
                problems.append(f"{tag(c)} is given twice")
            else:
                target[tag(c)] = ((c.text or "").strip(), c.get("units"))
    walk(cdm, shared)
    if problems:
        raise CdmError(problems)
    return shared, objects, comments


def parse_cdm(text: str, source: str = "uploaded by the operator") -> dict:
    """Read one CDM. Raises CdmError when it cannot be trusted; otherwise returns the normalised record."""
    if len(text) > MAX_CHARS:
        raise CdmError(["the message is too long"])
    text_ = text.lstrip("\ufeff")
    is_xml = text_.lstrip().startswith("<")
    shared, objects, comments = (_read_xml if is_xml else _read_kvn)(text_)
    problems, warnings = [], []
    if len(objects) != 2:
        raise CdmError([f"a CDM describes exactly two objects; found {len(objects)}"])
    for where, got, must in (("message", shared, MUST_HEADER + MUST_RELATIVE), ("object 1", objects[0], MUST_OBJECT), ("object 2", objects[1], MUST_OBJECT)):
        missing = [k for k in must if not got.get(k, ("",))[0]]
        absent_cov = [k for k in missing if k in COV6]
        if absent_cov:  # the standard requires covariance, but a message without it still says useful things
            warnings.append(f"{where}: {len(absent_cov)} of 21 covariance terms are missing; the covariance is not used")
        problems += [f"{where}: {k} is missing" for k in missing if k not in COV6]
    num: list[dict] = [{}, {}, {}]
    for out, where, got, known in zip(num, ("message", "object 1", "object 2"), (shared, *objects), (HEADER + RELATIVE, OBJECT, OBJECT)):
        for k, (v, unit) in got.items():
            if k not in known:
                warnings.append(f"{where}: {k} is not a keyword of the standard; kept but not used")
                continue
            if unit is not None and k in UNITS and unit != UNITS[k]:
                problems.append(f"{where}: {k} is given in [{unit}]; the standard requires [{UNITS[k]}]")
            elif k in UNITS and unit is None and v and k not in COV6:
                warnings.append(f"{where}: {k} shows no unit; the standard's unit [{UNITS[k]}] applies")
            if k in NUMERIC and v:
                try:
                    out[k] = float(v)
                    if not abs(out[k]) < 1e30:
                        raise ValueError
                except ValueError:
                    problems.append(f"{where}: {k} = '{v}' is not a number")
    if [o.get("OBJECT", ("",))[0] for o in objects] != ["OBJECT1", "OBJECT2"]:
        problems.append("the objects must be OBJECT1 then OBJECT2")
    frames = [o.get("REF_FRAME", ("",))[0] for o in objects]
    if frames[0] != frames[1]:
        problems.append("both objects must use the same REF_FRAME")
    elif frames[0] not in FRAMES:
        problems.append(f"REF_FRAME '{frames[0]}' is not one of {', '.join(FRAMES)}")
    times = {}
    for k in ("CREATION_DATE", "TCA"):
        try:
            times[k] = parse_time(shared.get(k, ("",))[0]).isoformat()
        except ValueError as exc:
            problems.append(f"{k}: {exc}")
    p = num[0].get("COLLISION_PROBABILITY")
    if p is not None and not 0 <= p <= 1:
        problems.append("COLLISION_PROBABILITY must lie between 0 and 1")
    if problems:
        raise CdmError(problems)
    text_of = lambda d, k: d.get(k, (None,))[0] or None  # noqa: E731
    objs = []
    for raw, n in zip(objects, num[1:]):
        has = all(k in n for k in COV6)
        cov = None
        if has:
            cov = [[0.0] * 6 for _ in range(6)]
            for i in range(6):
                for j in range(i + 1):
                    cov[i][j] = cov[j][i] = n[f"C{AXES[i]}_{AXES[j]}"] * 1e-6  # m**2 -> km**2
        objs.append({"catalogue_id": text_of(raw, "OBJECT_DESIGNATOR"), "catalogue": text_of(raw, "CATALOG_NAME"), "name": text_of(raw, "OBJECT_NAME"),
                     "international_designator": text_of(raw, "INTERNATIONAL_DESIGNATOR"), "type": text_of(raw, "OBJECT_TYPE"),
                     "manoeuvrable": text_of(raw, "MANEUVERABLE"), "r_km": [n[k] for k in STATE[:3]], "v_km_s": [n[k] for k in STATE[3:]],
                     "state_epoch_utc": times["TCA"], "frame": frames[0], "covariance_rtn_km": cov,
                     "covariance_frame": "RTN of this object", "covariance_method": text_of(raw, "COVARIANCE_METHOD"),
                     "mass_kg": n.get("MASS"), "area_pc_m2": n.get("AREA_PC"),
                     "fields": {k: {"value": v, "unit": u} for k, (v, u) in raw.items()}})
    rel = num[0]
    return {"provenance": "provider_conjunction_message", "source": source, "format": "XML" if is_xml else "KVN", "parser_version": PARSER_VERSION,
            "provider": text_of(shared, "ORIGINATOR"), "provider_event_id": text_of(shared, "MESSAGE_ID"), "created_utc": times["CREATION_DATE"],
            "tca_utc": times["TCA"], "time_system": "UTC", "ingested_utc": datetime.now(timezone.utc).isoformat(),
            "provider_miss_km": rel["MISS_DISTANCE"] / 1000, "provider_rel_rtn_km": [rel[k] / 1000 for k in RELATIVE[3:6]] if all(k in rel for k in RELATIVE[3:6]) else None,
            "provider_pc": rel.get("COLLISION_PROBABILITY"), "provider_pc_method": text_of(shared, "COLLISION_PROBABILITY_METHOD"),
            "objects": objs, "hard_body_radius_km": None,  # the standard has no such field: the operator must supply it with its source
            "fields": {k: {"value": v, "unit": u} for k, (v, u) in shared.items()}, "comments": comments, "warnings": warnings,
            "normalised_from": {"tca_utc": "TCA", "provider_miss_km": "MISS_DISTANCE [m] / 1000", "r_km": "X, Y, Z", "v_km_s": "X_DOT, Y_DOT, Z_DOT",
                                "covariance_rtn_km": "CR_R .. CNDOT_NDOT [m**2, m**2/s, m**2/s**2] x 1e-6", "provider_pc": "COLLISION_PROBABILITY"},
            "raw": text, "raw_sha256": hashlib.sha256(text.encode()).hexdigest()}
