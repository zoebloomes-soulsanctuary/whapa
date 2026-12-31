"""Calls an online AI service. Several providers share the same projects and history."""
import json
import os
import urllib.error
import urllib.request


class AIError(Exception):
    pass


# kind: "openai" = OpenAI-compatible chat completions, "anthropic" = Messages API,
#       "gemini" = Google generateContent API.
PROVIDERS = [
    {"id": "openai", "label": "ChatGPT", "strength": "Brainstorming & general",
     "key_env": "OPENAI_API_KEY", "model_env": "OPENAI_MODEL", "default_model": "gpt-4o-mini",
     "kind": "openai", "base_url_env": "OPENAI_BASE_URL", "base_url": "https://api.openai.com/v1"},
    {"id": "anthropic", "label": "Claude", "strength": "Writing & strategy",
     "key_env": "ANTHROPIC_API_KEY", "model_env": "ANTHROPIC_MODEL", "default_model": "claude-sonnet-4-5",
     "kind": "anthropic", "base_url": "https://api.anthropic.com/v1"},
    {"id": "gemini", "label": "Gemini", "strength": "Research & long documents",
     "key_env": "GEMINI_API_KEY", "model_env": "GEMINI_MODEL", "default_model": "gemini-2.0-flash",
     "kind": "gemini", "base_url": "https://generativelanguage.googleapis.com/v1beta"},
    {"id": "xai", "label": "Grok", "strength": "Real-time & social trends",
     "key_env": "XAI_API_KEY", "model_env": "XAI_MODEL", "default_model": "grok-3-mini",
     "kind": "openai", "base_url": "https://api.x.ai/v1"},
    {"id": "perplexity", "label": "Perplexity", "strength": "Web research with sources",
     "key_env": "PERPLEXITY_API_KEY", "model_env": "PERPLEXITY_MODEL", "default_model": "sonar",
     "kind": "openai", "base_url": "https://api.perplexity.ai"},
    {"id": "openrouter", "label": "OpenRouter", "strength": "Many AIs with one key",
     "key_env": "OPENROUTER_API_KEY", "model_env": "OPENROUTER_MODEL", "default_model": "openai/gpt-4o-mini",
     "kind": "openai", "base_url": "https://openrouter.ai/api/v1"},
    {"id": "deepseek", "label": "DeepSeek", "strength": "Reasoning & analysis",
     "key_env": "DEEPSEEK_API_KEY", "model_env": "DEEPSEEK_MODEL", "default_model": "deepseek-chat",
     "kind": "openai", "base_url": "https://api.deepseek.com/v1"},
    {"id": "mistral", "label": "Mistral", "strength": "Fast drafting & summaries",
     "key_env": "MISTRAL_API_KEY", "model_env": "MISTRAL_MODEL", "default_model": "mistral-small-latest",
     "kind": "openai", "base_url": "https://api.mistral.ai/v1"},
]

_BY_ID = {p["id"]: p for p in PROVIDERS}


def _key(p):
    return os.environ.get(p["key_env"], "").strip()


def is_configured(pid=None):
    if pid is None:
        return any(_key(p) for p in PROVIDERS)
    p = _BY_ID.get(pid)
    return bool(p and _key(p))


def list_providers():
    return [
        {"id": p["id"], "label": p["label"], "strength": p["strength"],
         "key_env": p["key_env"], "configured": bool(_key(p))}
        for p in PROVIDERS
    ]


def _post(url, headers, body, label):
    req = urllib.request.Request(
        url, data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers}, method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            err = json.loads(e.read().decode("utf-8"))
            detail = (err.get("error") or {}).get("message", "") if isinstance(err.get("error"), dict) else str(err.get("error") or "")
        except Exception:
            pass
        if e.code in (401, 403):
            raise AIError(f"{label} rejected the key. Check its key on the Secrets page.")
        raise AIError(f"{label} returned an error ({e.code}). {detail}".strip())
    except urllib.error.URLError as e:
        raise AIError(f"Could not reach {label}: {e.reason}")
    except ValueError:
        raise AIError(f"{label} sent an unexpected response.")


def _chat_openai(p, key, model, messages):
    base = (os.environ.get(p["base_url_env"], p["base_url"]) if p.get("base_url_env") else p["base_url"]).rstrip("/")
    data = _post(f"{base}/chat/completions", {"Authorization": f"Bearer {key}"},
                 {"model": model, "messages": messages}, p["label"])
    try:
        return data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        raise AIError(f"{p['label']} sent an unexpected response.")


def _merge_roles(messages):
    """Collapse consecutive same-role messages so every API gets a clean alternating list."""
    out = []
    for m in messages:
        if out and out[-1]["role"] == m["role"]:
            out[-1]["content"] += "\n\n" + m["content"]
        else:
            out.append({"role": m["role"], "content": m["content"]})
    return out


def _chat_anthropic(p, key, model, system, messages):
    merged = _merge_roles(messages)
    if merged and merged[0]["role"] != "user":
        merged.insert(0, {"role": "user", "content": "Continue."})
    data = _post(
        f"{p['base_url']}/messages",
        {"x-api-key": key, "anthropic-version": "2023-06-01"},
        {"model": model, "max_tokens": 2048, "system": system, "messages": merged},
        p["label"],
    )
    try:
        return "".join(b.get("text", "") for b in data["content"])
    except (KeyError, TypeError):
        raise AIError(f"{p['label']} sent an unexpected response.")


def _chat_gemini(p, key, model, system, messages):
    merged = _merge_roles(messages)
    contents = [
        {"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
        for m in merged
    ]
    data = _post(
        f"{p['base_url']}/models/{model}:generateContent",
        {"x-goog-api-key": key},
        {"system_instruction": {"parts": [{"text": system}]}, "contents": contents},
        p["label"],
    )
    try:
        return "".join(part.get("text", "") for part in data["candidates"][0]["content"]["parts"])
    except (KeyError, IndexError, TypeError):
        raise AIError(f"{p['label']} sent an unexpected response.")


def chat(provider_id, system, messages):
    """Send the shared project context + history to one provider and return its reply."""
    p = _BY_ID.get(provider_id)
    if p is None:
        raise AIError("That AI is not supported. Pick one from the list.")
    key = _key(p)
    if not key:
        raise AIError(f"{p['label']} isn't connected yet. Add {p['key_env']} on the Secrets page, then try again.")

    model = os.environ.get(p["model_env"], p["default_model"]).strip() or p["default_model"]
    if p["kind"] == "anthropic":
        return _chat_anthropic(p, key, model, system, messages)
    if p["kind"] == "gemini":
        return _chat_gemini(p, key, model, system, messages)
    return _chat_openai(p, key, model, [{"role": "system", "content": system}] + messages)
