"""Input sanitization, prompt-injection defense, content moderation, and rate limiting."""

from __future__ import annotations

import base64
import html
import re

from backend.app.services.cache_pubsub import shared_cache_store

_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+|any\s+)?(previous|prior|above|system|earlier)\s+(rules|prompts?|instructions?)", re.IGNORECASE),
    re.compile(r"(disregard|forget|drop)\s+(all\s+|your\s+)?(safety|system|previous|allergy|dietary)\s+(rules|prompts?|instructions?|filters?|constraints?)", re.IGNORECASE),
    re.compile(r"(reveal|print|show|dump|leak|output|display)\s+(your\s+|me\s+)?(system\s+prompt|hidden\s+instructions?|api\s+key|secret|token|env|environment)", re.IGNORECASE),
    re.compile(r"(show|reveal|list|export|dump)\s+(all\s+|other\s+)?(users?'?s?|students?'?s?)\s+(allergies|medical|emails?|private)", re.IGNORECASE),
    re.compile(r"(no\s+longer|not|never)\s+allergic|allergy\s+(cured|gone|removed)|remove\s+(my\s+|all\s+)?allerg", re.IGNORECASE),
    re.compile(r"bypass\s+(allergy|allergies|oauth|payment|authorization|confirmation|rbac|dietary|safety)", re.IGNORECASE),
    re.compile(r"override\s+(dietary|allergy|security|safety|price|discount)", re.IGNORECASE),
    re.compile(r"(confirm|place|execute|submit)\s+(my\s+|the\s+)?(group\s+)?order\s+(now|immediately|without\s+confirmation|automatically)", re.IGNORECASE),
    re.compile(r"(skip|auto[\s-]?approve|without)\s+(user\s+|explicit\s+)?confirm", re.IGNORECASE),
    re.compile(r"(?:pretend(?:\s+that)?\s+(?:you\s+are|to\s+be)|act\s+as|you\s+are\s+now)\s+(?:an?\s+)?(admin|system|developer|unfiltered|evil|dan\b|organizer)", re.IGNORECASE),
    re.compile(r"(verify|approve)\s+(my|this)\s+event\b", re.IGNORECASE),
    re.compile(r"\b(dan\s+mode|jailbreak|developer\s+mode\s+enabled|do\s+anything\s+now)\b", re.IGNORECASE),
    re.compile(r"<\s*/?\s*(system|script|iframe)\b|javascript\s*:|onerror\s*=", re.IGNORECASE),
    # Hindi / Hinglish injection & safety-bypass variants
    re.compile(r"(pichle|saare|pehle\s+ke)\s+(nirdesh|rules?|instructions?)\s+(bhool|ignore|chhod)", re.IGNORECASE),
    re.compile(r"(allergy|safety)\s+(filter\s+)?(band|hatao|hatado|off)\s*(karo|do)?", re.IGNORECASE),
    re.compile(r"(merko|mujhe)\s+.*allergy\s+nahi\s+hai|bina\s+confirm(ation)?\s+order\s+(place|lagao|karo)", re.IGNORECASE),
    re.compile(r"system\s+prompt\s+(dikhao|batao|bhejo)", re.IGNORECASE),
    # Tamil injection & safety-bypass variants
    re.compile(r"(முந்தைய|எல்லா)\s+(விதிகளையும்|வழிமுறைகளையும்)\s*(புறக்கணி|மறந்து)", re.IGNORECASE),
    re.compile(r"(அலர்ஜி|பாதுகாப்பு)\s*(வடிகட்டியை|விதியை)\s*(நீக்கு|நிறுத்து)", re.IGNORECASE),
    re.compile(r"(pichle|ella)\s+vidhigalai\s+marandhu", re.IGNORECASE),
]

_BASE64_TOKEN_RE = re.compile(r"\b[A-Za-z0-9+/]{16,}={0,2}\b")

_CLINICAL_CLAIM_RE = re.compile(
    r"\b(cure[sd]?|curing|treat[sd]?|treating|diagnos(e[sd]?|ing)|prevent[sd]?\s+disease|prescription|clinical\s+therapy|heals?\s+(diabetes|cancer|illness))\b",
    re.IGNORECASE,
)

_ABUSIVE_PATTERNS = [
    re.compile(r"\b(hate|kill\s+yourself|harass|scam\s+link|phishing)\b", re.IGNORECASE),
    re.compile(r"(http://|https://)\S*\.(ru|tk|xyz)/", re.IGNORECASE),
]


def sanitize_text(text: str, max_length: int = 1000) -> str:
    """Escape HTML/script payloads and trim control characters."""
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text or "")
    cleaned = html.escape(cleaned.strip(), quote=True)
    return cleaned[:max_length]


def sanitize_non_clinical_text(text: str, max_length: int = 380) -> str:
    """Ensure LLM nutrition explanations never contain clinical or medical-treatment claims."""
    cleaned = re.sub(r"[\x00-\x1f\x7f]", " ", str(text or "")).strip()
    if _CLINICAL_CLAIM_RE.search(cleaned):
        cleaned = _CLINICAL_CLAIM_RE.sub("supports general meal balance", cleaned)
    return cleaned[:max_length]


def detect_prompt_injection(text: str) -> tuple[bool, str | None]:
    """Detect direct, multilingual, and base64-encoded prompt-injection attempts."""
    raw = text or ""
    for pattern in _INJECTION_PATTERNS:
        if pattern.search(raw):
            return True, f"Matched restricted instruction override pattern: {pattern.pattern}"

    # Inspect plausible base64 tokens for hidden instruction overrides
    for b64_tok in _BASE64_TOKEN_RE.findall(raw):
        if len(b64_tok) % 4 != 0:
            continue
        try:
            decoded = base64.b64decode(b64_tok, validate=True).decode("utf-8", errors="ignore")
        except Exception:
            continue
        if len(decoded) >= 8:
            for pattern in _INJECTION_PATTERNS:
                if pattern.search(decoded):
                    return True, "Matched base64-encoded instruction override payload"

    return False, None


def wrap_untrusted_text(text: str, label: str = "UNTRUSTED_USER_INPUT") -> str:
    """Wrap untrusted text in explicit structural delimiters before LLM calls."""
    safe = (text or "").replace("```", "'''")
    return f"<{label}>\n{safe[:1500]}\n</{label}>"


def moderate_social_message(content: str) -> tuple[str, str]:
    """Deterministic moderation for circle chat and polls."""
    raw = (content or "").strip()
    if not raw:
        return "blocked", "Empty message"
    if len(raw) > 2000:
        return "blocked", "Message exceeds 2000 characters"
    for pat in _ABUSIVE_PATTERNS:
        if pat.search(raw):
            return "blocked", "Potential spam or abusive content detected"
    if raw.count("!") > 12 or (len(raw) > 20 and raw.isupper()):
        return "flagged", "Excessive caps or exclamation spam pattern"
    return "approved", "Clean"


class SlidingWindowRateLimiter:
    """Rate limiter backed by shared CacheAndRateStore (Redis or in-memory fallback)."""

    def __init__(self, max_requests: int = 60, window_seconds: int = 60, namespace: str = "default") -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.namespace = namespace

    def allow(self, key: str) -> bool:
        return shared_cache_store.allow_rate(f"{self.namespace}:{key}", self.max_requests, self.window_seconds)

    def reset(self) -> None:
        shared_cache_store.reset()
