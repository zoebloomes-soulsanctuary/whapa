"""Calls an online AI service (OpenAI-compatible chat completions API)."""
import json
import os
import urllib.error
import urllib.request


class AIError(Exception):
    pass


def is_configured():
    return bool(os.environ.get("OPENAI_API_KEY"))


def chat(messages):
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise AIError(
            "The AI key is not set yet. Add OPENAI_API_KEY in the app's Secrets, "
            "then send your message again."
        )

    base_url = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    model = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
    body = json.dumps({"model": model, "messages": messages}).encode("utf-8")
    req = urllib.request.Request(
        f"{base_url}/chat/completions",
        data=body,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            err = json.loads(e.read().decode("utf-8"))
            detail = err.get("error", {}).get("message", "")
        except Exception:
            pass
        if e.code == 401:
            raise AIError("The AI service rejected the key. Check OPENAI_API_KEY in Secrets.")
        raise AIError(f"The AI service returned an error ({e.code}). {detail}".strip())
    except urllib.error.URLError as e:
        raise AIError(f"Could not reach the AI service: {e.reason}")

    try:
        return data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        raise AIError("The AI service sent an unexpected response.")
