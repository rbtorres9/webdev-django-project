import json
import re

KEY_PREFIX = re.compile(r'^"\w+"\s*:\s*')


def strip_json_wrapping(text):
    """Remove a leading "key": and a trailing comma from a pasted JSON line."""
    raw = text.strip().rstrip(",").strip()
    return KEY_PREFIX.sub("", raw)


def unwrap_json_string(text):
    """If text is a pasted JSON string value, return the plain string; otherwise return it unchanged."""
    raw = strip_json_wrapping(text)
    if not (len(raw) >= 2 and raw.startswith('"') and raw.endswith('"')):
        return text
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        return text
    if not isinstance(value, str):
        return text
    return " ".join(value.split())


def format_instruction_list(text):
    """If text is a pasted JSON list of steps, return numbered lines; otherwise return it unchanged."""
    raw = strip_json_wrapping(text)
    if not raw.startswith("["):
        return text
    try:
        steps = json.loads(raw)
    except json.JSONDecodeError:
        return text
    if not isinstance(steps, list) or not all(isinstance(s, str) for s in steps):
        return text
    steps = [" ".join(s.split()) for s in steps if s.strip()]
    return "\n".join(f"{i}. {step}" for i, step in enumerate(steps, start=1))