"""Enhanced 3D Beacon package: unified collider soundscape, predictive avoidance flow, and turn countdown."""
from __future__ import annotations

from .models import (
    ASSETS_DIR,
    COLLIDER_MAX_GAIN,
    ColliderPoint,
    GuidedBeaconSolution,
    IMPACT_COOLDOWN_S,
    IMPACT_MAX_GAIN,
    MAX_COLLIDER_EMITTERS,
    MIN_BEACON_DUCK_SCALE,
    PATH_CLEAR_CHIME_GAIN,
    SOUNDSCAPE_RADIUS,
    STALE_COLLIDER_TIMEOUT_NS,
    _angles_from_unit_vec,
    _clone_compass_snapshot,
    _cross3,
    _dot3,
    _norm3,
    parse_speed_lookahead_scale,
    ship_angular_speed_deg_s,
    ship_local_linear_velocity,
)
from .planet_guide import PlanetFacts, PlanetGuide, apply_planet_step
from .router import EnhancedBeaconRouter
from .soundscape import (
    ColliderSoundscapeEngine,
    SynthizerSoundscapeBackend,
    load_soundscape_wav_bytes,
)
from .speech import (
    TurnCountdownMonitor,
    format_turn_directive,
)

__all__ = [
    'ASSETS_DIR',
    'COLLIDER_MAX_GAIN',
    'ColliderPoint',
    'ColliderSoundscapeEngine',
    'EnhancedBeaconRouter',
    'GuidedBeaconSolution',
    'IMPACT_COOLDOWN_S',
    'IMPACT_MAX_GAIN',
    'MAX_COLLIDER_EMITTERS',
    'MIN_BEACON_DUCK_SCALE',
    'PATH_CLEAR_CHIME_GAIN',
    'PlanetFacts',
    'PlanetGuide',
    'SOUNDSCAPE_RADIUS',
    'STALE_COLLIDER_TIMEOUT_NS',
    'SynthizerSoundscapeBackend',
    'TurnCountdownMonitor',
    'apply_planet_step',
    'format_turn_directive',
    'load_soundscape_wav_bytes',
    'parse_speed_lookahead_scale',
    'ship_angular_speed_deg_s',
    'ship_local_linear_velocity',
]
