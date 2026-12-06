"""LLM and embedding factories. Provider and model names come from .env, never from code."""
import asyncio
import logging
import re
import time
from functools import lru_cache

from langchain_core.embeddings import Embeddings

from . import config

log = logging.getLogger(__name__)


class LLMNotConfigured(RuntimeError):
    pass


def _has_key(provider: str) -> bool:
    return bool(config.GROQ_API_KEY if provider == "groq" else config.GOOGLE_API_KEY)


def _models_of(provider: str) -> list[str]:
    """GEMINI_MODEL / GROQ_MODEL may list several models, comma separated, in order of preference."""
    raw = config.GROQ_MODEL if provider == "groq" else config.GEMINI_MODEL
    return [m.strip() for m in raw.split(",") if m.strip()]


def _build(provider: str, model: str, retries: int = 2):
    if provider == "groq":
        from langchain_groq import ChatGroq
        return ChatGroq(model=model, api_key=config.GROQ_API_KEY, temperature=0, max_retries=retries)
    from langchain_google_genai import ChatGoogleGenerativeAI
    return ChatGoogleGenerativeAI(model=model, google_api_key=config.GOOGLE_API_KEY,
                                  temperature=0, max_retries=retries, **_gemini_thinking(model))


def _gemini_thinking(model: str) -> dict:
    """Gemini 2.x takes a thinking token budget; Gemini 3+ (and the '-latest' aliases) take a level."""
    if re.match(r"gemini-[12]\.", model):
        return {} if config.GEMINI_THINKING_BUDGET < 0 else {"thinking_budget": config.GEMINI_THINKING_BUDGET}
    return {} if config.GEMINI_THINKING_LEVEL in ("", "default") else {"thinking_level": config.GEMINI_THINKING_LEVEL}


def candidates() -> list[tuple[str, str]]:
    """(provider, model) pairs to try in order: the LLM_PROVIDER models first, then the other
    provider's models as backups (only providers whose key is set)."""
    primary = config.LLM_PROVIDER
    backup = "gemini" if primary == "groq" else "groq"
    return [(p, m) for p in (primary, backup) if _has_key(p) for m in _models_of(p)]


def get_llm():
    """The first configured model (no fallback)."""
    if not candidates():
        key = "GROQ_API_KEY" if config.LLM_PROVIDER == "groq" else "GOOGLE_API_KEY"
        raise LLMNotConfigured(f"{key} is empty. Add it to backend/.env and restart.")
    return _build(*candidates()[0])


# Free tiers have small quotas, counted per model. When a model reports a rate limit, skip it for a
# while so later calls go straight to the next model instead of waiting on retries.
COOLDOWN_SECONDS = 600
# A single call that takes longer than this is abandoned for the next model (if there is one).
# Free tiers sometimes queue requests for minutes instead of answering or refusing.
CALL_TIMEOUT_SECONDS = 120
# How often the last available model may wait out a short per-minute limit before giving up.
SHORT_WAIT_RETRIES = 3
_cooldown_until: dict[tuple[str, str], float] = {}


def is_rate_limit(e: Exception) -> bool:
    text = f"{type(e).__name__} {e}".lower()
    return any(k in text for k in ("ratelimit", "rate limit", "rate_limit", "429", "resource_exhausted", "quota"))


def is_overloaded(e: Exception) -> bool:
    """Temporary server-side overload (e.g. 503 'high demand'): another model may still answer."""
    text = f"{type(e).__name__} {e}".lower()
    return bool(re.search(r"\b503\b|unavailable|overloaded|high demand", text))


def _retry_seconds(text: str) -> float | None:
    """Seconds from 'try again in 7.5s' / 'retry in 1m2s' (None if not stated)."""
    m = re.search(r"(?:try again|retry) in (?:(\d+)h)?(?:(\d+)m(?!s))?(?:([\d.]+)s)?(?:([\d.]+)ms)?", text)
    if not m or not any(m.groups()):
        return None
    h, mins, s, ms = (float(x) if x else 0.0 for x in m.groups())
    return h * 3600 + mins * 60 + s + ms / 1000


def cooling_down() -> list[str]:
    """Models currently skipped because of a rate limit."""
    now = time.monotonic()
    return [m for (_, m), until in _cooldown_until.items() if until > now]


class AllModelsRateLimited(RuntimeError):
    pass


class ToolCallingLLM:
    """Chat model with tools bound, which moves to the next configured model on rate limits."""

    def __init__(self, tools):
        get_llm()                                       # raises LLMNotConfigured with a clear message
        keys = candidates()
        # With backups configured, fail fast on a limit and move on, instead of the client's own
        # retries (which wait out the provider's retry delay, often a minute or more).
        retries = 0 if len(keys) > 1 else 2
        self._models = [(key, _build(*key, retries=retries).bind_tools(tools)) for key in keys]
        self.used: str | None = None                    # model that answered the last call

    async def ainvoke(self, messages):
        now = time.monotonic()
        ready = [m for m in self._models if _cooldown_until.get(m[0], 0) <= now]
        order = ready or self._models                   # all cooling down: try them anyway
        last = len(order) - 1
        for i, (key, model) in enumerate(order):
            for attempt in range(1, SHORT_WAIT_RETRIES + 2):
                try:
                    t0 = time.monotonic()
                    call = model.ainvoke(messages)
                    reply = await (call if i == last else asyncio.wait_for(call, CALL_TIMEOUT_SECONDS))
                    if time.monotonic() - t0 > 30:
                        log.warning("slow LLM call: %s took %.0f s", key[1], time.monotonic() - t0)
                    self.used = key[1]
                    return reply
                except Exception as e:                  # noqa: BLE001
                    timed_out = isinstance(e, asyncio.TimeoutError)
                    busy = timed_out or is_overloaded(e)
                    if not is_rate_limit(e) and not busy:
                        raise
                    text = str(e).lower()
                    daily = any(k in text for k in ("per day", "perday"))
                    short = _retry_seconds(text)
                    # Last model left and only a short per-minute limit: wait it out once.
                    if (i == last and attempt <= SHORT_WAIT_RETRIES and not daily
                            and short is not None and short <= 90):
                        log.warning("%s: per-minute limit, waiting %.0f s", key[1], short)
                        await asyncio.sleep(short + 1)
                        continue
                    # A used-up daily quota will not recover soon; a per-minute limit or busy server will.
                    wait = COOLDOWN_SECONDS * 6 if daily else 60 if busy or short is not None else COOLDOWN_SECONDS
                    _cooldown_until[key] = time.monotonic() + wait
                    if timed_out:
                        e = TimeoutError(f"{key[1]} did not answer within {CALL_TIMEOUT_SECONDS} s")
                    if i == last:
                        if len(self._models) > 1:
                            raise AllModelsRateLimited(f"All {len(self._models)} configured models are "
                                                       f"rate limited. Last error: {e}") from e
                        raise
                    reason = "timed out" if timed_out else "is busy" if busy else "is rate limited"
                    log.warning("%s %s; trying %s (skipping it for %d s)", key[1], reason,
                                order[i + 1][0][1], wait)
                    break


class FastEmbedEmbeddings(Embeddings):
    """Small wrapper so LangChain/Chroma can use FastEmbed (free, local, no API key)."""

    def __init__(self, model_name: str):
        from fastembed import TextEmbedding
        self._model = TextEmbedding(model_name=model_name)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [v.tolist() for v in self._model.embed(texts)]

    def embed_query(self, text: str) -> list[float]:
        return next(iter(self._model.query_embed(text))).tolist()


@lru_cache(maxsize=1)
def get_embeddings() -> Embeddings:
    return FastEmbedEmbeddings(config.EMBEDDING_MODEL)
