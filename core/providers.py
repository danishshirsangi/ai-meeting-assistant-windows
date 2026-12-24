"""Fixed API hosts. Credentials never follow redirects or switch providers."""
import json
import os
import re
import requests
from core.gemini_client import GeminiClient
from core.user_settings import saved_api_key

# Display name, default model, API root
PROVIDERS = {
    "ANTHROPIC": ("Claude", "claude-haiku-4-5-20251001", "https://api.anthropic.com/v1"),
    "OPENAI": ("ChatGPT · OpenAI", "gpt-5-mini", "https://api.openai.com/v1"),
    "GEMINI": ("Gemini", GeminiClient.DEFAULT_CHAT_MODEL, None),
    "GROQ": ("Groq", "openai/gpt-oss-120b", "https://api.groq.com/openai/v1"),
    "OPENROUTER": ("OpenRouter · Free models", "openrouter/free", "https://openrouter.ai/api/v1"),
    "MISTRAL": ("Mistral", "mistral-small-latest", "https://api.mistral.ai/v1"),
    "CEREBRAS": ("Cerebras", "gpt-oss-120b", "https://api.cerebras.ai/v1"),
    "DEEPSEEK": ("DeepSeek", "deepseek-v4-flash", "https://api.deepseek.com/v1"),
}


def profile(provider):
    key = provider + "_API_KEY"
    model = provider + "_MODEL"
    selected = saved_api_key(model) or os.getenv(model) or PROVIDERS[provider][1]
    if not re.fullmatch(r"[\w.:/-]{1,160}", selected):
        selected = PROVIDERS[provider][1]
    return saved_api_key(key) or os.getenv(key), selected


def active_provider():
    name = saved_api_key("ASSISTANT_PROVIDER")
    return name if name in PROVIDERS else "GEMINI"


def make_client(provider, key, model):
    if not re.fullmatch(r"[\w.:/-]{1,160}", model):
        raise ValueError("Enter a model ID without spaces.")
    if provider == "GEMINI":
        return GeminiClient(api_key=key, chat_model=model)
    return ChatClient(provider, key, model)


class ChatClient:
    def __init__(self, provider, key, model):
        self.provider = provider
        self.api_key = key
        self.chat_model = model
        self.root = PROVIDERS[provider][2]
        self.claude = provider == "ANTHROPIC"
        # A single answer is in flight per client. Reuse TLS connections between turns.
        self._session = requests.Session()

    def _request(self, path, payload=None, on_chunk=None):
        headers = ({"x-api-key": self.api_key, "anthropic-version": "2023-06-01"}
                   if self.claude else {"Authorization": "Bearer " + self.api_key})
        stream = on_chunk is not None
        if stream:
            payload = dict(payload, stream=True)
        request = self._session.request if stream else requests.request
        try:
            response = request("POST" if payload else "GET", self.root + path,
                               headers=headers, json=payload, timeout=(8, 90),
                               stream=stream, allow_redirects=False)
            try:
                if response.status_code in (401, 403):
                    raise ValueError("Access denied. Check this provider’s API key and permissions.")
                if response.status_code in (402, 429):
                    raise RuntimeError("Usage limit reached. Check credits or try again later.")
                if response.status_code != 200:
                    raise RuntimeError(f"Provider returned HTTP {response.status_code}. Check model access.")
                if stream and "application/json" not in response.headers.get("Content-Type", "").lower():
                    return _read_stream(response, on_chunk)
                return response.json()
            finally:
                if stream:
                    response.close()
        except requests.RequestException:
            raise RuntimeError("Connection interrupted. Check your internet and try again.") from None

    def health(self):
        # OpenRouter's public model catalog does not validate credentials.
        data = self._request("/key" if self.provider == "OPENROUTER" else "/models")
        if not isinstance(data.get("data"), (list, dict)):
            raise RuntimeError("Unexpected API response.")
        return {"models": [{"name": self.chat_model}]}

    def chat(self, messages, temperature=0.35, on_chunk=None, on_stage=None):
        body = {"model": self.chat_model, "messages": messages}
        if self.claude:
            body.update(system=messages[0]["content"], messages=messages[1:], max_tokens=4096)
        data = self._request("/messages" if self.claude else "/chat/completions", body, on_chunk)
        if isinstance(data, str):
            return data
        # Some endpoints return ordinary JSON even when streaming was requested.
        if self.claude:
            answer = "".join(part.get("text", "") for part in data["content"])
        else:
            answer = data["choices"][0]["message"]["content"]
        if not answer or not answer.strip():
            raise RuntimeError("Empty response. Try a different model.")
        if on_chunk:
            on_chunk(answer)
        return answer


def _read_stream(response, on_chunk):
    """Forward only visible answer text from Claude and chat-completions events."""
    parts = []
    complete = False
    size = 64 if "chunked" in response.headers.get("Transfer-Encoding", "").lower() else 1
    for line in response.iter_lines(chunk_size=size):
        if not line.startswith(b"data:"):
            continue
        raw = line[5:].strip()
        if raw == b"[DONE]":
            complete = True
            break
        if not raw:
            continue
        try:
            event = json.loads(raw)
        except ValueError:
            raise RuntimeError("Invalid response stream.") from None
        kind = event.get("type")
        if kind == "error" or event.get("error"):
            raise RuntimeError("The provider interrupted the response.")
        if kind == "message_stop":
            complete = True
            break
        text = None
        reason = None
        if kind == "content_block_delta":
            delta = event.get("delta", {})
            if delta.get("type") == "text_delta":
                text = delta.get("text")
        elif kind == "message_delta":
            reason = event.get("delta", {}).get("stop_reason")
        elif event.get("choices"):
            choice = event["choices"][0]
            text = (choice.get("delta") or {}).get("content")
            reason = choice.get("finish_reason")
        if isinstance(text, str) and text:
            parts.append(text)
            on_chunk(text)
        if reason in ("max_tokens", "length", "content_filter", "error"):
            raise RuntimeError("The provider stopped before completing the answer.")
        if reason in ("stop", "end_turn", "stop_sequence"):
            complete = True
    if not complete:
        raise RuntimeError("The response stream closed early.")
    answer = "".join(parts)
    if not answer.strip():
        raise RuntimeError("Empty response. Try a different model.")
    return answer


def fetch_models(provider, key):
    """List text-generation candidates without generating content or following redirects."""
    if not key:
        return []
    root = PROVIDERS[provider][2]
    params = {}
    if provider == "GEMINI":
        root = "https://generativelanguage.googleapis.com/v1beta"
        headers = {"x-goog-api-key": key}
        params["pageSize"] = 100
    elif provider == "ANTHROPIC":
        headers = {"x-api-key": key, "anthropic-version": "2023-06-01"}
        params["limit"] = 100
    else:
        headers = {"Authorization": "Bearer " + key}
    names = set()
    for _ in range(10):
        result = requests.get(root + "/models", headers=headers, params=dict(params),
                              timeout=(4, 10), allow_redirects=False)
        if result.status_code != 200:
            raise ValueError("Model list unavailable.")
        data = result.json()
        for item in data.get("models" if provider == "GEMINI" else "data", []):
            if provider == "GEMINI" and "generateContent" not in item.get("supportedGenerationMethods", []):
                continue
            modalities = (item.get("architecture") or {}).get("output_modalities")
            if modalities and "text" not in modalities:
                continue
            name = (item.get("id") or item.get("name") or "").removeprefix("models/")
            if not re.fullmatch(r"[\w.:/-]{1,160}", name):
                continue
            if re.search(r"embed|moderation|whisper|transcri|dall-e|image|realtime|audio|tts|rerank|speech|veo-|imagen-|robotics|computer-use", name, re.I):
                continue
            names.add(name)
        if provider == "GEMINI" and data.get("nextPageToken"):
            params["pageToken"] = data["nextPageToken"]
        elif data.get("has_more") and data.get("last_id"):
            params["after_id" if provider == "ANTHROPIC" else "after"] = data["last_id"]
        else:
            break
    return sorted(names, key=str.casefold)


def discover_models(provider, key, generation):
    try:
        return provider, generation, fetch_models(provider, key)
    except (ValueError, TypeError, AttributeError, requests.RequestException):
        return provider, generation, []
