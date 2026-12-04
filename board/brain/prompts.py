"""board/brain/prompts.py - Prompt template rendering for SAHAY (§14.3, §11.4)"""

from __future__ import annotations
from typing import Any, Dict, Optional
from common.config import PromptsConfig, ZonesConfig

DEFAULT_PROMPTS: Dict[str, str] = {
    "spill_ask": "There may be water {zone}. Shall I turn the light on?",
    "floor_ask": "Something is on the floor {zone}. Please be careful. Shall I turn on the light?",
    "spill_announce": "There looks like a spill {zone}. Please be careful.",
    "object_announce": "There's an object {zone}.",
    "obstacle_announce": "There's something {zone}.",
    "climate_ask": "It's warm in here, {temp} degrees. Shall I set the AC to {target}?",
    "reprompt": "I'll ask once more. {prompt}",
    "lamp_on_done": "Turning the light on.",
    "lamp_off_done": "Turning the light off.",
    "ac_on_done": "Turning the AC on.",
    "ac_off_done": "Turning the AC off.",
    "ac_set_done": "Setting the AC to {temp}.",
    "temp_now": "It's {temp} degrees.",
    "no_reading": "I don't have a reading yet.",
    "unknown_person": "Someone I don't recognize is {zone}.",
    "greet_morning": "Good morning, {name}.",
    "greet_afternoon": "Good afternoon, {name}.",
    "greet_evening": "Good evening, {name}.",
    "ok": "Okay.",
    "action_failed": "I couldn't do that.",
    "ready": "SAHAY is ready.",
}


class _SafeDict(dict):
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


class PromptBuilder:
    """Formats spoken prompt strings from prompts.yaml templates and zone names."""

    def __init__(
        self,
        prompts_cfg: Optional[PromptsConfig | Dict[str, str]] = None,
        zones_cfg: Optional[ZonesConfig] = None,
    ):
        self._templates: Dict[str, str] = dict(DEFAULT_PROMPTS)
        if isinstance(prompts_cfg, PromptsConfig):
            self._templates.update(prompts_cfg.prompts)
        elif isinstance(prompts_cfg, dict):
            self._templates.update(prompts_cfg)
        self._zones_cfg = zones_cfg

    def zone_spoken_as(self, zone: Optional[str]) -> str:
        if not zone:
            return "in the room"
        if self._zones_cfg and zone in self._zones_cfg.zones:
            spoken = self._zones_cfg.zones[zone].spoken_as
            if spoken:
                return spoken
        return zone.replace("_", " ")

    def render(
        self,
        prompt_id: Optional[str],
        fallback: Optional[str] = None,
        zone: Optional[str] = None,
        **kwargs: Any,
    ) -> str:
        params: Dict[str, Any] = dict(kwargs)
        # config/prompts.yaml (§14.3) uses {t} for the current temperature and {n} for the
        # AC set-point; callers pass temp= / target=. Alias them so the robot never speaks a
        # literal "{t}" (review R-08).
        if "t" not in params and params.get("temp") is not None:
            params["t"] = params["temp"]
        if "n" not in params and params.get("target") is not None:
            params["n"] = params["target"]
        if "zone" not in params:
            params["zone"] = self.zone_spoken_as(zone)
        tpl = self._templates.get(prompt_id or "") or fallback or ""
        if not tpl:
            return ""
        text = tpl.format_map(_SafeDict(params))
        # Clean extra whitespace/punctuation when optional {name} is empty
        return " ".join(text.split()).replace(" ,", ",").replace(", .", ".")
