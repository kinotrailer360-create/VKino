"""Independent ElevenLabs V2/V4 presets for the selected voice."""
from copy import deepcopy
from hashlib import sha256
from math import isfinite

MODELS = {"v2": "eleven_multilingual_v2", "v4": "eleven_v4"}
FIELDS = {
    "stability": (0.0, 1.0, 0.05, 0.5),
    "style": (0.0, 1.0, 0.05, 0.0),
    "speed": (0.7, 1.2, 0.01, 1.0),
}
START_V4 = {"stability": 0.70, "style": 0.0, "speed": 1.13}


def _tts(config):
    tts = config.get("tts_settings") if isinstance(config, dict) else None
    return tts if isinstance(tts, dict) else {}


def model(config):
    return next((k for k, v in MODELS.items() if v == _tts(config).get("model_id")), None)


def tag(voice):
    return sha256(voice.encode()).hexdigest()[:12]


def values(config):
    saved = _tts(config).get("voice_settings")
    saved = saved if isinstance(saved, dict) else {}
    result = {}
    for key, (low, high, _, default) in FIELDS.items():
        value = saved.get(key)
        result[key] = (min(high, max(low, value))
                       if isinstance(value, (int, float)) and isfinite(value) else default)
    return result


def _set_values(config, update):
    tts = config["tts_settings"]
    tts["advanced_voice_settings"] = True
    if not isinstance(tts.get("voice_settings"), dict):
        tts["voice_settings"] = {}
    tts["voice_settings"].update(update)


def _starting(base, target):
    config = deepcopy(base)
    tts = config["tts_settings"]
    tts["model_id"] = MODELS[target]
    if target == "v4":
        tts["prev_next_text"] = False
        tts.pop("request_ids", None)
        _set_values(config, START_V4)
    return config


def change(active, saved, action, arg):
    """Return a new active configuration and bank; never mutate either input."""
    current = model(active)
    voice = _tts(active).get("voice_id")
    if not isinstance(voice, str) or not voice:
        raise ValueError("No current voice")
    saved = saved if isinstance(saved, dict) else {}
    bank = {k: deepcopy(v) for k, v in saved.items()
            if k in {"v2", "v4", "original_v2", "original_v4"}
            and model(v) == k[-2:] and _tts(v).get("voice_id") == voice}
    if current:
        bank.setdefault("original_" + current, deepcopy(active))
        bank[current] = deepcopy(active)

    if action in {"pick", "reset"} and arg in MODELS:
        if action == "reset" and arg != current:
            raise ValueError("Preset is not active")
        baseline = (bank.get("original_v2") or active) if arg == "v2" else active
        if action == "pick" and arg in bank:
            updated = deepcopy(bank[arg])
        elif action == "reset" and arg == "v2" and "original_v2" in bank:
            updated = deepcopy(bank["original_v2"])
        elif action == "reset" and arg == "v4" and "original_v4" in bank:
            updated = deepcopy(bank["original_v4"])
        else:
            updated = _starting(baseline, arg)
        bank[arg] = deepcopy(updated)
        bank.setdefault("original_" + arg, deepcopy(updated))
    elif action in FIELDS and arg in {"+", "-"} and current:
        low, high, step, _ = FIELDS[action]
        value = values(active)[action] + (step if arg == "+" else -step)
        updated = deepcopy(active)
        _set_values(updated, {action: round(min(high, max(low, value)), 2)})
        bank[current] = deepcopy(updated)
    else:
        raise ValueError("Invalid preset action")
    return updated, bank
