"""Small Groq Chat Completions API client using only the Python standard library."""

import json
import os
import urllib.error
import urllib.request


class ModelError(RuntimeError):
    pass


def complete(system: str, user: str, *, max_tokens: int = 5000) -> str:
    key = os.environ.get("GROQ_API_KEY")
    if not key:
        raise ModelError("Set GROQ_API_KEY in the environment.")
    body = json.dumps({
        "model": os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile"),
        "max_tokens": max_tokens,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
    }).encode()
    req = urllib.request.Request(
        "https://api.groq.com/openai/v1/chat/completions", data=body, method="POST",
        headers={"Authorization": f"Bearer {key}", "content-type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=90) as response:
            payload = json.loads(response.read())
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise ModelError(f"Anthropic request failed: {exc}") from exc
    try:
        return payload["choices"][0]["message"]["content"]
    except (KeyError, TypeError) as exc:
        raise ModelError("Anthropic returned an unexpected response shape.") from exc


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


