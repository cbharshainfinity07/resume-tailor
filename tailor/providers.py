"""Talks to any supported AI service through one small interface.

Claude uses Anthropic's own library. Every other service uses the "chat completions" format
that OpenAI, Gemini, Groq, OpenRouter, Ollama and many others accept.
"""
import base64
import json
import re
import time

import anthropic
import httpx
import pydantic

from . import settings


class AIError(Exception):
    """A problem worth showing to the person using the app."""


class Busy(AIError):
    """The service can't answer with this key right now. Another key may work."""


class TooLong(AIError):
    """The request is larger than this model or plan allows."""


BASE_URLS = {
    "openai": "https://api.openai.com/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "groq": "https://api.groq.com/openai/v1",
    "openrouter": "https://openrouter.ai/api/v1",
}
PROVIDERS = ("claude", *BASE_URLS, "custom")
CLAUDE_DEFAULT = "claude-opus-5-6"
# If a safety filter declines a request by mistake, another Claude model answers it.
CLAUDE_FALLBACK = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
NOT_CHAT = re.compile(r"embed|whisper|tts|audio|image|imagen|veo|dall|moderation|realtime|transcri|guard|rerank|"
                      r"speech|live|aqa|sora|babbage|davinci|turbo-instruct|:batch$", re.I)
GROQ_READS_PHOTOS = re.compile(r"qwen3\.\d+-27b|muse-spark|llama-4", re.I)
MAX_WAIT = 65  # seconds; free plans often count usage per minute


class Provider:
    def __init__(self, name: str, api_key: str = "", model: str = "", base_url: str = "",
                 transport: httpx.BaseTransport | None = None):
        if name not in PROVIDERS:
            raise AIError("Choose an AI provider first.")
        if name == "custom" and settings.PUBLIC:  # it could be pointed at the host's own private network
            raise AIError("Other services work only when you run the app on your own computer. Choose a listed provider.")
        if not api_key and name != "custom":  # a local service such as Ollama needs no key
            raise AIError("Add your API key first.")
        self.name, self.model = name, model or (CLAUDE_DEFAULT if name == "claude" else "")
        self.tokens = 0
        self.free_only = False  # an account without credit, which only free models answer
        self.photo_models: list[str] | None = None  # filled by models() when the service says which can read photos
        if name == "claude":
            self.claude = anthropic.Anthropic(api_key=api_key)
            return
        url = BASE_URLS.get(name) or base_url.strip().rstrip("/")
        if not re.match(r"https?://", url):
            raise AIError("Enter the service's address, starting with https://")
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self.http = httpx.Client(base_url=url, headers=headers, timeout=httpx.Timeout(180, connect=15),
                                 transport=transport)

    # ---- models ----
    def models(self) -> list[str]:
        """Models this key can use. Doubles as the check that the key works."""
        if self.name == "claude":
            return [m.id for m in self.call_claude(lambda: list(self.claude.models.list(limit=100)))]
        if self.name == "openrouter":  # its model list is public, so check the key separately
            about = self._http("GET", "/key").get("data")
            self.free_only = isinstance(about, dict) and about.get("is_free_tier") is True
        found = self._http("GET", "/models").get("data") or []
        found = [m for m in found if m.get("id") and not NOT_CHAT.search(m["id"])]
        found.sort(key=lambda m: -(m.get("created") or 0))
        if self.name == "openrouter":
            self.photo_models = [m["id"] for m in found
                                 if "image" in ((m.get("architecture") or {}).get("input_modalities") or [])]
        elif self.name == "groq":  # its list doesn't say, so go by the names in its documentation
            self.photo_models = [m["id"] for m in found if GROQ_READS_PHOTOS.search(m["id"])] or None
        return [m["id"] for m in found]

    # ---- one question, one validated answer ----
    def structured(self, shape, system: str, parts: list[tuple], effort="medium"):
        """parts holds ("text", str), ("image", jpeg bytes) or ("pdf", bytes) items."""
        if not self.model:
            raise AIError("Choose a model first.")
        if self.name == "claude":
            return self._claude_structured(shape, system, parts, effort)
        return self._compatible_structured(shape, system, parts)

    def _claude_structured(self, shape, system, parts, effort):
        reply = self.claude_send(
            max_tokens=32000, system=system, output_config={"effort": effort}, output_format=shape,
            messages=[{"role": "user", "content": [_claude_part(*p) for p in parts]}])
        if reply.stop_reason != "end_turn" or reply.parsed_output is None:
            raise AIError(f"The AI couldn't finish this step ({reply.stop_reason}). Please try again.")
        return reply.parsed_output

    def _compatible_structured(self, shape, system, parts):
        system = (f"{system}\n\nReply with one JSON object and nothing else. You have no tools to call. It must follow this JSON Schema:\n"
                  f"{json.dumps(shape.model_json_schema())}")
        messages = [{"role": "system", "content": system},
                    {"role": "user", "content": [_compatible_part(*p) for p in parts]}]
        # OpenRouter holds back credit for the longest possible answer, so cap it.
        limit = {"max_tokens": 32000} if self.name == "openrouter" else {}
        # Left alone, several of its models think as long as they can, which takes minutes. gpt-oss is quick by itself.
        if self.name == "openrouter" and "gpt-oss" not in self.model:
            limit["reasoning"] = {"effort": "low"}
        # The surest way first. A service that refuses one is asked in the next.
        ways = [{"response_format": {"type": "json_object"}}, {}]
        if self.name == "groq" and "gpt-oss" in self.model:
            ways.insert(0, {"response_format": {"type": "json_schema", "json_schema": {"name": shape.__name__, "strict": True, "schema": _strict(shape)}}})
        problem = ""
        for _ in range(3):  # up to two retries, telling the model what was wrong
            while True:
                try:
                    data = self._answer({"model": self.model, "messages": messages, **limit, **ways[0]})
                    break
                except AIError as e:
                    if "reasoning" in limit and re.search(r"reasoning|effort", str(e), re.I):
                        del limit["reasoning"]
                        continue
                    if len(ways) < 2 or not re.search("response_format|json|schema|usable answer", str(e), re.I):
                        raise
                    ways.pop(0)  # it isn't supported, or it failed on this answer
            self.tokens += (data.get("usage") or {}).get("total_tokens") or 0
            text = ((data.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
            try:
                return shape.model_validate_json(_json_only(text))
            except pydantic.ValidationError as e:
                problem = "; ".join(f"{'.'.join(map(str, x['loc'])) or 'reply'}: {x['msg']}" for x in e.errors()[:6])
                if text.strip():
                    messages = [*messages[:2], {"role": "assistant", "content": text},
                                {"role": "user", "content": f"That didn't fit the schema ({problem}). Send corrected JSON only."}]
                elif len(ways) > 1:
                    ways.pop(0)  # an empty answer says nothing to correct, so ask in another way
        raise AIError("This model didn't return a usable answer. Try again, or choose a stronger model.")

    def _answer(self, body: dict) -> dict:
        """Now and then a model tries to use a tool it wasn't given, and the service refuses its answer. Asking again usually works."""
        for left in (1, 0):
            try:
                return self._http("POST", "/chat/completions", json=body)
            except AIError as e:
                if not re.search(r"tool.?choice|called a tool|tool call", str(e), re.I):
                    raise
                if not left:
                    raise AIError("This model didn't return a usable answer. Try again, or choose a stronger model.") from e

    # ---- plumbing ----
    def _http(self, method: str, path: str, waited: float = 0, **kw) -> dict:
        try:
            r = self.http.request(method, path, **kw)
        except httpx.TimeoutException as e:
            raise AIError("The AI service took too long to answer. Please try again.") from e
        except httpx.HTTPError as e:
            raise AIError("Couldn't reach the AI service. Check your connection and the address.") from e
        if r.status_code in (401, 403):
            raise AIError("The service didn't accept this key. Check that it's copied fully and matches the provider.")
        if r.status_code == 402:
            raise Busy("This account doesn't have enough credit for this model. Add credit, or choose a free model. "
                          f"The service said: {_detail(r)}")
        if r.status_code == 413 or r.is_error and re.search(r"too large|too long|context.length|maximum context", _detail(r), re.I):
            raise TooLong("There's more text here than this model or plan allows. Use a model with a higher limit.")
        if r.status_code == 429 or r.status_code >= 500:
            # Busy free models often don't say how long to wait, so try again after 5 and then 15 seconds.
            pause = _seconds(r.headers.get("retry-after")) or (0 if self.name != "openrouter" else {0: 5, 5: 15}.get(waited, 0))
            if pause and waited + pause <= MAX_WAIT:
                time.sleep(pause)
                return self._http(method, path, waited + pause, **kw)
            if r.status_code >= 500:
                raise Busy("The AI service is having trouble right now. Try again soon, or choose another model. "
                              f"The service said: {_detail(r)}")
            if re.search(r"per day|\bTPD\b|\bRPD\b", _detail(r)):
                wait = re.search(r"try again in ((?:\d+h)?(?:\d+m)?)", _detail(r))
                when = f"Try again in about {wait[1]}" if wait and wait[1] else "Try again later"
                raise Busy(f"You've used today's free allowance for {self.model}. {when}, or open View key and choose "
                              "another model, which may have its own allowance.")
            raise Busy("This model is busy, or your key has hit its limit. Wait a minute, or choose another model. "
                          f"The service said: {_detail(r)}")
        if r.is_error:
            raise AIError(f"The AI service returned an error: {_detail(r)}")
        try:
            return r.json()
        except ValueError as e:
            raise AIError("That address didn't answer like an AI service. Check it.") from e

    def claude_send(self, **kw):
        def go():
            with self.claude.beta.messages.stream(model=self.model, **CLAUDE_FALLBACK, **kw) as stream:
                return stream.get_final_message()
        reply = self.call_claude(go)
        self.tokens += reply.usage.input_tokens + reply.usage.output_tokens
        return reply

    @staticmethod
    def call_claude(action):
        try:
            return action()
        except pydantic.ValidationError as e:
            raise AIError("The AI's answer was incomplete. Please try again.") from e
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as e:
            raise AIError("Claude didn't accept this key.") from e
        except anthropic.RateLimitError as e:
            raise AIError("This key has hit its limit. Wait a minute and try again.") from e
        except anthropic.APIStatusError as e:
            raise AIError(f"Claude returned an error: {e.message}") from e
        except anthropic.APIConnectionError as e:
            raise AIError("Couldn't reach Claude. Check your internet connection.") from e


def _seconds(value: str | None) -> float:
    try:
        return max(1.0, float(value or 0)) if value else 0
    except ValueError:  # some services send a date instead
        return 0


def _detail(r: httpx.Response) -> str:
    try:
        data = r.json()
        data = data[0] if isinstance(data, list) and data else data
        error = data.get("error", data)
        text = error.get("message") if isinstance(error, dict) else error
        if isinstance(error, dict) and isinstance(error.get("metadata"), dict):
            text = error["metadata"].get("raw") or text  # OpenRouter puts the real reason here
            inner = re.search(r'"message"\s*:\s*"([^"]+)"', str(text))
            text = inner[1] if inner else text
    except (ValueError, AttributeError):
        text = None
    return str(text or f"code {r.status_code}")[:300]


def _json_only(text: str) -> str:
    """Drop reasoning text and code fences that some models put around their JSON."""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    text = text.replace(r'\\\"', r'\"')  # quotation marks escaped twice
    # Some models use special hyphens and spaces, which resume scanners can misread.
    text = re.sub(r"[\u2010\u2011]|\\u201[01]", "-", text)
    text = re.sub(r"[\u00a0\u202f]|\\u(?:00a0|202f)", " ", text, flags=re.I)
    start, end = text.find("{"), text.rfind("}")
    return text[start:end + 1] if 0 <= start < end else text


def _claude_part(kind, value):
    if kind == "text":
        return {"type": "text", "text": value}
    media = {"image": "image/jpeg", "pdf": "application/pdf"}[kind]
    return {"type": "image" if kind == "image" else "document",
            "source": {"type": "base64", "media_type": media, "data": base64.b64encode(value).decode()}}


def _strict(shape) -> dict:
    """The answer's shape in the form Groq's strict mode needs: every field required, and nothing extra."""
    whole = shape.model_json_schema()
    parts = whole.pop("$defs", {})

    def fix(x):
        if isinstance(x, list):
            return [fix(v) for v in x]
        if not isinstance(x, dict):
            return x
        if "$ref" in x:
            return fix(parts[x["$ref"].split("/")[-1]])
        if x.get("type") == "object":
            fields = {k: fix(v) for k, v in x["properties"].items()}
            return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}
        return {k: fix(v) for k, v in x.items() if k not in ("title", "default")}

    return fix(whole)


def _compatible_part(kind, value):
    if kind == "image":
        return {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{base64.b64encode(value).decode()}"}}
    return {"type": "text", "text": value}
