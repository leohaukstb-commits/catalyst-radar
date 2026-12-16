"""LLM providers: the tool works with several kinds of access, not only a Claude subscription.

Configure in the `.env` file in the project folder (template: `.env.example`) or as environment variables:

  RADAR_PROVIDER = claude-cli | anthropic | openai        (empty = detect automatically)

  claude-cli  – the `claude` command line (Claude subscription or Claude Code login). Web search: yes.
  anthropic   – Anthropic API with your own key (ANTHROPIC_API_KEY). Web search: yes (server-side).
  openai      – any OpenAI-compatible provider: OpenAI, OpenRouter, Google Gemini, Groq, Mistral,
                DeepSeek or local Ollama / LM Studio (RADAR_BASE_URL + OPENAI_API_KEY).
                Web search: no – the agents then rely only on the collected data.

  RADAR_MODEL        – large model for the analysis agents
  RADAR_MODEL_SMALL  – small, cheap model for simple tasks (extracting dates from text)

Automatic detection (when RADAR_PROVIDER is empty): ANTHROPIC_API_KEY → anthropic,
OPENAI_API_KEY or RADAR_BASE_URL → openai, otherwise `claude` installed → claude-cli.
Keys live only in `.env` or your environment – `.env` is excluded from the repo by .gitignore.
"""
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent


def _load_env() -> None:
    """Reads `.env` in the project folder (simple KEY=VALUE format). Variables already set win."""
    path = PROJECT / ".env"
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if k and v and k not in os.environ:
            os.environ[k] = v


_load_env()

DEFAULT_MODELS = {
    "claude-cli": ("opus", "haiku"),
    "anthropic": ("claude-opus-5-5", "claude-haiku-5-5"),
    "openai": (None, None),          # depends on the provider – set in .env
}


def provider() -> str:
    a = os.environ.get("RADAR_PROVIDER", "").strip().lower()
    if a:
        if a not in DEFAULT_MODELS:
            raise RuntimeError(f"RADAR_PROVIDER={a!r} unknown – allowed: {', '.join(DEFAULT_MODELS)}")
        return a
    if os.environ.get("ANTHROPIC_API_KEY"):
        return "anthropic"
    if os.environ.get("OPENAI_API_KEY") or os.environ.get("RADAR_BASE_URL"):
        return "openai"
    if shutil.which("claude"):
        return "claude-cli"
    raise RuntimeError("No LLM access found. Create a .env (template: .env.example) with "
                       "ANTHROPIC_API_KEY or an OpenAI-compatible provider, or install Claude Code.")


def model(small: bool = False) -> str:
    a = provider()
    large, sm = DEFAULT_MODELS[a]
    name = os.environ.get("RADAR_MODEL_SMALL" if small else "RADAR_MODEL") or (sm if small else large)
    if small and not name:                      # no small model set: use the large one
        name = os.environ.get("RADAR_MODEL") or large
    if not name:
        raise RuntimeError(f"For provider {a!r} please set RADAR_MODEL (and optionally RADAR_MODEL_SMALL) in .env.")
    return name


def can_search_web() -> bool:
    return provider() in ("claude-cli", "anthropic")


# ---------------------------------------------------------------- helpers

def _strict(schema):
    """Schema for strict JSON output of the APIs: additionalProperties=false everywhere,
    numeric/length limits removed (they stay in the description text)."""
    if isinstance(schema, dict):
        s = {k: _strict(v) for k, v in schema.items()
             if k not in ("minimum", "maximum", "maxItems", "minItems")}
        if s.get("type") == "object":
            s["additionalProperties"] = False
            s.setdefault("required", list(s.get("properties", {})))
        return s
    if isinstance(schema, list):
        return [_strict(x) for x in schema]
    return schema


def _json_from_text(text: str) -> dict:
    text = (text or "").strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.DOTALL)
        if not m:
            raise RuntimeError(f"Answer contains no JSON: {text[:200]}")
        return json.loads(m.group(0))


# ---------------------------------------------------------------- providers

def _claude_cli(prompt, web_search, system, schema, name):
    cmd = ["claude", "-p", prompt,
           "--model", name,
           "--system-prompt", system,
           "--setting-sources", "local",        # none of the user's own hooks/CLAUDE.md
           "--strict-mcp-config",
           "--no-session-persistence",
           "--tools", "WebSearch" if web_search else "",
           "--allowedTools", "WebSearch",
           "--output-format", "json",
           "--json-schema", json.dumps(schema)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=600, cwd=PROJECT)
    if r.returncode != 0:
        raise RuntimeError(f"claude error: {r.stderr.strip()[:300] or r.stdout[:300]}")
    d = json.loads(r.stdout)
    if d.get("is_error") or not d.get("structured_output"):
        raise RuntimeError(f"no answer: {str(d.get('result'))[:300]}")
    return d["structured_output"], {"cost_usd": d.get("total_cost_usd"), "duration_s": round(d.get("duration_ms", 0) / 1000, 1)}


def _anthropic(prompt, web_search, system, schema, name):
    import anthropic                          # pip install anthropic
    client = anthropic.Anthropic()            # reads ANTHROPIC_API_KEY
    start = time.time()
    params = {
        "model": name,
        "max_tokens": 16000,
        "system": system,
        "output_config": {"format": {"type": "json_schema", "schema": _strict(schema)}},
    }
    if web_search:
        params["tools"] = [{"type": "web_search_20260318", "name": "web_search", "max_uses": 3}]
    messages = [{"role": "user", "content": prompt}]
    for _ in range(5):                        # server-side web search can pause (pause_turn)
        answer = client.messages.create(messages=messages, **params)
        if answer.stop_reason != "pause_turn":
            break
        messages.append({"role": "assistant", "content": answer.content})
    if answer.stop_reason == "refusal":
        raise RuntimeError("The model declined the request (refusal).")
    if answer.stop_reason == "max_tokens":
        raise RuntimeError("Answer truncated (max_tokens).")
    # the JSON answer is in the text blocks after the last search result
    blocks = list(answer.content)
    last_search = max((i for i, b in enumerate(blocks) if b.type.endswith("tool_result")), default=-1)
    text = "".join(b.text for b in blocks[last_search + 1:] if b.type == "text")
    u = answer.usage
    return _json_from_text(text), {"tokens_in": u.input_tokens, "tokens_out": u.output_tokens,
                                  "duration_s": round(time.time() - start, 1)}


def _openai(prompt, web_search, system, schema, name):
    from openai import OpenAI, BadRequestError   # pip install openai
    client = OpenAI(base_url=os.environ.get("RADAR_BASE_URL") or None,
                    api_key=os.environ.get("OPENAI_API_KEY") or "ollama")   # local servers need no key
    start = time.time()
    note = ("\n\nIMPORTANT: You have no internet access. Rely only on the data provided and say "
            "when something is uncertain.") if web_search else ""
    sys_text = system + note
    messages = [{"role": "system", "content": sys_text}, {"role": "user", "content": prompt}]
    attempts = [
        {"response_format": {"type": "json_schema", "json_schema": {"name": "answer", "schema": _strict(schema), "strict": True}}},
        {"response_format": {"type": "json_object"}},
        {},
    ]
    last_error = None
    for extra in attempts:                    # not every provider supports strict JSON schema → relax step by step
        msgs = messages
        if "json_schema" not in json.dumps(extra):
            msgs = [{"role": "system", "content": sys_text + "\n\nAnswer only with a JSON object following this schema:\n"
                     + json.dumps(schema, ensure_ascii=False)}, messages[1]]
        try:
            r = client.chat.completions.create(model=name, messages=msgs, **extra)
            data = _json_from_text(r.choices[0].message.content)
            u = r.usage
            return data, {"tokens_in": getattr(u, "prompt_tokens", None), "tokens_out": getattr(u, "completion_tokens", None),
                           "duration_s": round(time.time() - start, 1)}
        except (BadRequestError, RuntimeError, json.JSONDecodeError) as ex:
            last_error = ex
    raise RuntimeError(f"OpenAI-compatible provider: no valid answer ({last_error})")


def ask(prompt: str, web_search: bool, system: str, schema: dict, small: bool = False) -> tuple[dict, dict]:
    """One LLM call with a fixed JSON schema – whichever provider is configured."""
    a = provider()
    name = model(small)
    fn = {"claude-cli": _claude_cli, "anthropic": _anthropic, "openai": _openai}[a]
    data, meta = fn(prompt, web_search, system, schema, name)
    meta.update({"provider": a, "model": name})
    return data, meta
