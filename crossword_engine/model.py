"""Small Groq Chat Completions API client using only the Python standard library."""

import json
import os
import urllib.error
import urllib.request
import time


class ModelError(RuntimeError):
    pass


def complete(system: str, user: str, *, max_tokens: int = 5000, attempts: int = 3) -> str:
    key = os.environ.get("GROQ_API_KEY")
    if not key:
        raise ModelError("Set GROQ_API_KEY in the environment.")
    body = json.dumps({
        "model": os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile"),
        "max_tokens": max_tokens,
        "temperature": float(os.environ.get("GROQ_TEMPERATURE", "0")),
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
    }).encode()
    last_error = None
    for attempt in range(max(1, attempts)):
        req = urllib.request.Request(
            "https://api.groq.com/openai/v1/chat/completions", data=body, method="POST",
            headers={"Authorization": f"Bearer {key}", "content-type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=90) as response:
                payload = json.loads(response.read())
            try:
                return payload["choices"][0]["message"]["content"]
            except (KeyError, TypeError) as exc:
                raise ModelError("Groq returned an unexpected response shape.") from exc
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ModelError) as exc:
            last_error = exc
            if attempt + 1 < max(1, attempts):
                time.sleep(0.5 * (2 ** attempt))
    raise ModelError(f"Groq request failed after {max(1, attempts)} attempts: {last_error}") from last_error


def json_from_text(text: str):
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1].rsplit("```", 1)[0].strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start_obj, end_obj = text.find("{"), text.rfind("}")
        start_arr, end_arr = text.find("["), text.rfind("]")
        if start_arr >= 0 and end_arr > end_obj:
            return json.loads(text[start_arr:end_arr + 1])
        start, end = start_obj, end_obj
        if start < 0 or end <= start:
            raise
        return json.loads(text[start:end + 1])


def complete_json(system: str, user: str, *, max_tokens: int = 5000, attempts: int = 3):
    """Call Groq with bounded retries for malformed JSON and transport failures."""
    last_error = None
    reminder = user
    for index in range(max(1, attempts)):
        try:
            value = json_from_text(complete(system, reminder, max_tokens=max_tokens, attempts=1))
            if not isinstance(value, (dict, list)):
                raise ValueError("response JSON must be an object or array")
            return value
        except (ModelError, ValueError, json.JSONDecodeError, TypeError) as exc:
            last_error = exc
            reminder = user + "\nReturn valid JSON only. Do not include markdown or commentary."
    raise ModelError(f"Malformed or unavailable Groq response after {max(1, attempts)} attempts: {last_error}")


