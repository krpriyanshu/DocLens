"""List the model names your API keys can use (one cheap metadata call per provider).

Usage (from backend/):  python -m scripts.list_models
Model listing does not count against generation quotas. Keys are never printed.
"""

from __future__ import annotations

import httpx

from app.config import get_settings


def gemini_models(key: str) -> list[str]:
    from google import genai

    client = genai.Client(api_key=key)
    names = []
    for m in client.models.list():
        actions = getattr(m, "supported_actions", None) or []
        if "generateContent" in actions:
            names.append(m.name.removeprefix("models/"))
    return sorted(names)


def groq_models(key: str, base_url: str) -> list[str]:
    resp = httpx.get(f"{base_url}/models", headers={"Authorization": f"Bearer {key}"}, timeout=30)
    resp.raise_for_status()
    return sorted(m["id"] for m in resp.json().get("data", []))


def main() -> None:
    s = get_settings()
    if s.gemini_api_key.get_secret_value():
        try:
            print("Gemini models (use as gemini:<name>):")
            for name in gemini_models(s.gemini_api_key.get_secret_value()):
                print("  ", name)
        except Exception as exc:  # show the reason, not the key
            print("   Gemini error:", type(exc).__name__, str(exc)[:200])
    else:
        print("GEMINI_API_KEY is empty in backend/.env")
    if s.groq_api_key.get_secret_value():
        try:
            print("Groq models (use as groq:<name>):")
            for name in groq_models(s.groq_api_key.get_secret_value(), s.groq_base_url):
                print("  ", name)
        except Exception as exc:
            print("   Groq error:", type(exc).__name__, str(exc)[:200])
    else:
        print("GROQ_API_KEY is empty in backend/.env")
    print("\nConfigured ANSWER_MODELS:", s.answer_models or "(none)")
    print("Configured VISION_MODELS:", s.vision_models or "(none)")


if __name__ == "__main__":
    main()
