"""Inputs of a response assessment: spacecraft, delays, mission policy and the encounter. Every demonstration value says so."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

DEMO = "demonstration value chosen by VYOMA; replace with the mission's own"
NASA3 = "NASA CARA, close approach risk mitigation (https://www.nasa.gov/cara/step-3-close-approach-risk-mitigation/)"
NASA2 = "NASA CARA, close approach risk assessment (https://www.nasa.gov/cara/step-2-close-approach-risk-assessment/)"


@dataclass(frozen=True)
class Spacecraft:
    id: str
    name: str
    wet_mass_kg: float
    dry_mass_kg: float
    thrust_n: float
    isp_s: float
    reserve_propellant_kg: float = 0.0        # never spent by a response
    max_burn_s: float = 3600.0
    min_impulse_ns: float = 0.0               # smallest impulse the engine can deliver
    directions: tuple[str, ...] = ("+T", "-T", "+R", "-R", "+N", "-N")
    slew_s: float = 600.0                     # turning to the burn direction
    provenance: str = "synthetic spacecraft profile: not a real satellite"

    @property
    def usable_propellant_kg(self) -> float:
        return max(0.0, self.wet_mass_kg - self.dry_mass_kg - self.reserve_propellant_kg)

    def problems(self) -> list[str]:
        out = []
        if not 0 < self.dry_mass_kg <= self.wet_mass_kg:
            out.append("the dry mass must be positive and not above the wet mass")
        if self.thrust_n < 0 or self.isp_s <= 0 or self.max_burn_s <= 0 or self.reserve_propellant_kg < 0 or self.slew_s < 0 or self.min_impulse_ns < 0:
            out.append("thrust, specific impulse, burn limit, reserve and slew time must not be negative")
        if set(self.directions) - set(DIRECTIONS):
            out.append("unknown thrust direction")
        return out


DIRECTIONS = {"+T": (0, 1, 0), "-T": (0, -1, 0), "+R": (1, 0, 0), "-R": (-1, 0, 0), "+N": (0, 0, 1), "-N": (0, 0, -1)}
DIRECTION_NAMES = {"+T": "forward", "-T": "backward", "+R": "away from Earth", "-R": "towards Earth", "+N": "left of the orbit", "-N": "right of the orbit"}

PROFILES = {s.id: s for s in (
    Spacecraft("SYN-CHEM", "Medium satellite, chemical thruster (synthetic)", 500.0, 460.0, 20.0, 220.0, reserve_propellant_kg=10.0, max_burn_s=600.0, min_impulse_ns=1.0),
    Spacecraft("SYN-ELEC", "Small satellite, electric thruster (synthetic)", 200.0, 190.0, 0.015, 1500.0, reserve_propellant_kg=2.0, max_burn_s=5400.0, min_impulse_ns=0.01,
               directions=("+T", "-T")),
    Spacecraft("SYN-LOW", "Old satellite, almost out of fuel (synthetic)", 500.0, 489.97, 20.0, 220.0, reserve_propellant_kg=10.0, max_burn_s=600.0, min_impulse_ns=1.0),
    Spacecraft("SYN-NONE", "Satellite without engines (synthetic)", 5.0, 5.0, 0.0, 1.0, directions=()),
)}


@dataclass(frozen=True)
class Latency:
    """Minutes needed by each step between now and the burn."""
    assessment_min: float = 10.0
    review_min: float = 30.0
    command_min: float = 30.0
    uplink_min: float = 45.0                  # waiting for and using a ground-station pass
    reserve_min: float = 30.0
    source: str = DEMO

    def stages(self, slew_s: float) -> list[tuple[str, float]]:
        return [("Assess the encounter", self.assessment_min * 60), ("Operator review", self.review_min * 60), ("Prepare the commands", self.command_min * 60),
                ("Send them to the spacecraft", self.uplink_min * 60), ("Turn the spacecraft", slew_s), ("Reserve", self.reserve_min * 60)]


@dataclass(frozen=True)
class ExecutionError:
    """One-sigma errors of carrying out a burn."""
    magnitude: float = 0.01                   # fraction of the velocity change
    pointing_deg: float = 1.0                 # each of two axes
    timing_s: float = 2.0
    source: str = DEMO


@dataclass(frozen=True)
class Policy:
    """Mission limits. `SOURCES` gives the origin and purpose of each."""
    pc_target: float = 3e-6
    pc_act: float = 1e-4
    pc_watch: float = 1e-7
    separation_km: float = 2.0
    max_burn_dv_m_s: float = 1.0
    total_dv_m_s: float = 2.0
    min_perigee_km: float = 300.0
    max_sma_change_km: float = 5.0
    secondary_km: float = 1.0
    secondary_hours_after: float = 6.0
    robust_fraction: float = 0.95
    last_burn_end_s: float = 300.0

    def to_dict(self) -> dict:
        return {k: {"value": v, "source": SOURCES[k][0], "purpose": SOURCES[k][1]} for k, v in asdict(self).items()}


SOURCES = {
    "pc_target": (NASA3, "after a response the collision probability should be at most this (about 1.5 orders of magnitude below 1e-4)"),
    "pc_act": (NASA2, "above this a response is called for"),
    "pc_watch": (NASA2, "above this the encounter deserves attention"),
    "separation_km": (DEMO, "used in place of a probability when no valid one can be calculated"),
    "max_burn_dv_m_s": (DEMO, "largest single burn"),
    "total_dv_m_s": (DEMO, "velocity-change budget of the whole response"),
    "min_perigee_km": (DEMO, "lowest allowed point of the new orbit"),
    "max_sma_change_km": (DEMO, "keeps the spacecraft near its working orbit"),
    "secondary_km": (DEMO, "an approach to another object under this distance that is new, or closer than before, rejects the response"),
    "secondary_hours_after": (DEMO, "how long after the encounter the new orbit is checked"),
    "robust_fraction": (DEMO, "share of sampled burns that must still meet the goal, as the lower 95 % confidence limit"),
    "last_burn_end_s": (DEMO, "a burn must end at least this long before the encounter"),
}


@dataclass(frozen=True)
class Options:
    """Which parts of the model are used. The experiments switch them on one by one; the application uses all."""
    resources: bool = True
    finite_burn: bool = True
    covariance: bool = True
    execution: bool = True
    latency: bool = True
    secondary: bool = True
    sigma_check: bool = True                  # the goal must also hold if the stated uncertainty is half or double


@dataclass
class Encounter:
    """Both objects at the time of closest approach (TCA). All times in the engine are seconds from TCA (negative: before)."""
    source_id: str
    provenance: str                           # synthetic_scenario | provider_conjunction_message | propagated_estimate
    primary: dict                             # {"name", "catalogue_id", "r_km", "v_km_s", "covariance_rtn_km", "frame", "covariance_method"}
    secondary: dict
    tca_utc: str
    seconds_to_tca: float                     # from the moment of the assessment
    radius_km: float | None = None
    radius_source: str | None = None
    provider_pc: float | None = None
    data_age_h: float | None = None
    notes: list[str] = field(default_factory=list)
    other_objects: object | None = None       # states for the secondary check (see secondary.py); None: not available
