"""Captions in other languages, through a translation service the owner picks and pays for himself:

  deepl      DeepL (free keys end in ":fx" and use the free address)
  anthropic  Anthropic's Claude, with the owner's own key
  openai     any "OpenAI-compatible" service: address, key, model name

Standard library only (urllib). What leaves the PC, and only when the owner presses Translate: the caption
text, the language names, and a short description of the speaker. Nothing that identifies the owner or the
PC (no file names, no paths, a neutral User-Agent).

The network call is a parameter (`transport`) so tests never use the network.
"""
import json
import re
import urllib.error
import urllib.request

# The text-language codes the studio already uses (build_index.TEXT_LANGS), in the same order.
LANGUAGES = {
    "eng": "English", "kor": "Korean", "jpn": "Japanese", "rus": "Russian", "tur": "Turkish",
    "spa-es": "Spanish (Spain)", "spa-mx": "Spanish (Latin America)", "fre": "French",
    "ger": "German", "ita": "Italian", "pol": "Polish", "por-br": "Portuguese (Brazil)",
    "zho-tw": "Chinese (traditional)", "zho-cn": "Chinese (simplified)", "ara": "Arabic",
}
# DeepL target codes (https://developers.deepl.com/docs/resources/supported-languages)
DEEPL_TARGET = {
    "eng": "EN-US", "kor": "KO", "jpn": "JA", "rus": "RU", "tur": "TR", "spa-es": "ES", "spa-mx": "ES-419",
    "fre": "FR", "ger": "DE", "ita": "IT", "pol": "PL", "por-br": "PT-BR", "zho-tw": "ZH-HANT",
    "zho-cn": "ZH-HANS", "ara": "AR",
}
DEEPL_SOURCE = {
    "eng": "EN", "kor": "KO", "jpn": "JA", "rus": "RU", "tur": "TR", "spa-es": "ES", "spa-mx": "ES",
    "fre": "FR", "ger": "DE", "ita": "IT", "pol": "PL", "por-br": "PT", "zho-tw": "ZH", "zho-cn": "ZH",
    "ara": "AR",
}
# Precise names for the AI services
AI_NAMES = {
    "eng": "English", "kor": "Korean", "jpn": "Japanese", "rus": "Russian", "tur": "Turkish",
    "spa-es": "Spanish as spoken in Spain", "spa-mx": "Latin American Spanish", "fre": "French",
    "ger": "German", "ita": "Italian", "pol": "Polish", "por-br": "Brazilian Portuguese",
    "zho-tw": "Traditional Chinese", "zho-cn": "Simplified Chinese", "ara": "Arabic",
}

SERVICES = {
    "deepl": "DeepL",
    "anthropic": "Claude (Anthropic)",
    "openai": "Another AI service (OpenAI-compatible)",
}
CLAUDE_MODELS = ["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5", "claude-fable-5-2"]
CLAUDE_MODEL_NAMES = {"claude-opus-5-5": "Claude Opus 5.5 (recommended)", "claude-sonnet-5-5": "Claude Sonnet 5.5 (cheaper)",
                      "claude-haiku-5-5": "Claude Haiku 5.5 (cheapest)",
                      "claude-fable-5-2": "Claude Fable 5.2 (most capable, most expensive)"}
DEFAULT_CLAUDE_MODEL = "claude-opus-5-5"
# A model's safety checks can misjudge a harsh line from a game and decline it. For these models Anthropic's
# service can then let another of its models answer inside the same request (its documented default for them;
# Haiku has no such option). If the service does not accept the option, the request is repeated without it.
CLAUDE_FALLBACK_BETA = "server-side-fallback-2026-07-01"
CLAUDE_FALLBACK_MODELS = ("claude-fable-5-2", "claude-opus-5-5", "claude-sonnet-5-5")
ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VERSION = "2026-10-21"
DEEPL_FREE = "https://api-free.deepl.com/v2/translate"
DEEPL_PRO = "https://api.deepl.com/v2/translate"
USER_AGENT = "CDBanterStudio"
TIMEOUT = 60

DEFAULT_CONFIG = {"service": "deepl", "claudeModel": DEFAULT_CLAUDE_MODEL, "openaiUrl": "", "openaiModel": ""}

INSTRUCTION = (
    "You translate captions for a medieval fantasy video game. Each caption is a short line spoken aloud by "
    "a character. Keep the tone, the register and roughly the same length, so the caption still fits the "
    "spoken line. Keep names of people and places exactly as they are. Do not add notes or explanations. "
    "Answer with JSON only: one object whose keys are the language codes you were given and whose values "
    "are the translated captions."
)


class TranslateError(Exception):
    """Plain-language problem; never contains the key."""


class TransportError(Exception):
    pass


def urllib_transport(method, url, headers, body, timeout=TIMEOUT):
    """-> (status, body bytes). Raises TransportError when the service cannot be reached."""
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        try:
            return e.code, e.read()
        except Exception:
            return e.code, b""
    except (urllib.error.URLError, OSError, ValueError):
        raise TransportError()


def clean_config(cfg):
    out = dict(DEFAULT_CONFIG)
    for k in DEFAULT_CONFIG:
        if k in (cfg or {}):
            out[k] = str(cfg[k] or "").strip()
    if out["service"] not in SERVICES:
        raise TranslateError("Pick a translation service.")
    if out["claudeModel"] not in CLAUDE_MODELS:
        out["claudeModel"] = DEFAULT_CLAUDE_MODEL
    if out["openaiUrl"] and not re.match(r"^https?://[^\s]+$", out["openaiUrl"]):
        raise TranslateError("The service address must start with https:// (or http:// for a service on this PC).")
    return out


class Translator:
    def __init__(self, config, get_key, transport=urllib_transport):
        """config: see DEFAULT_CONFIG. get_key(service) -> the saved key or ""."""
        self.config = clean_config(config)
        self._get_key = get_key
        self.transport = transport

    # ------------------------------------------------ entry point
    def translate(self, text, source_language, target_languages, context=""):
        """-> {language code: text}. Raises TranslateError in plain words."""
        text = (text or "").strip()
        if not text:
            raise TranslateError("There is no caption to translate yet. Write the caption first.")
        if source_language not in LANGUAGES:
            raise TranslateError("Unknown caption language.")
        targets = [t for t in dict.fromkeys(target_languages or []) if t in LANGUAGES and t != source_language]
        if not targets:
            return {}
        service = self.config["service"]
        key = self._get_key(service)
        if not key:
            raise TranslateError(f"No key is saved for {SERVICES[service]}. Add it in the translation settings.")
        try:
            if service == "deepl":
                out = self._deepl(key, text, source_language, targets, context)
            elif service == "anthropic":
                out = self._anthropic(key, text, source_language, targets, context)
            else:
                out = self._openai(key, text, source_language, targets, context)
        except TranslateError as e:
            raise TranslateError(_scrub(str(e), key)) from None
        except TransportError:
            raise TranslateError(f"Could not reach {SERVICES[service]}. Check the internet connection "
                                 "(and the service address) and try again.") from None
        return {k: v for k, v in out.items() if k in targets}

    def _send(self, url, headers, payload):
        h = {"Content-Type": "application/json", "User-Agent": USER_AGENT, "Accept": "application/json"}
        h.update(headers)
        status, body = self.transport("POST", url, h, json.dumps(payload).encode("utf-8"), TIMEOUT)
        try:
            data = json.loads(body.decode("utf-8")) if body else {}
        except (ValueError, UnicodeDecodeError):
            data = {}
        return status, data

    # ------------------------------------------------ DeepL
    def _deepl(self, key, text, src, targets, context):
        url = DEEPL_FREE if key.endswith(":fx") else DEEPL_PRO
        out = {}
        for t in targets:   # DeepL takes one target language per request
            payload = {"text": [text], "source_lang": DEEPL_SOURCE[src], "target_lang": DEEPL_TARGET[t]}
            if context:
                payload["context"] = context
            status, data = self._send(url, {"Authorization": f"DeepL-Auth-Key {key}"}, payload)
            if status == 200:
                try:
                    out[t] = data["translations"][0]["text"]
                except (KeyError, IndexError, TypeError):
                    raise TranslateError("DeepL sent an answer the studio did not understand.")
                continue
            raise TranslateError(_status_msg("DeepL", status, {403: "wrong", 401: "wrong", 456: "credit"}))
        return out

    # ------------------------------------------------ Claude
    def _anthropic(self, key, text, src, targets, context):
        model = self.config["claudeModel"]
        payload = {
            "model": model,
            "max_tokens": 4000,
            "system": INSTRUCTION,
            "messages": [{"role": "user", "content": _ai_request(text, src, targets, context)}],
            "output_config": {"effort": "low"},
        }
        headers = {"x-api-key": key, "anthropic-version": ANTHROPIC_VERSION}
        status = None
        if model in CLAUDE_FALLBACK_MODELS:
            status, data = self._send(ANTHROPIC_URL, dict(headers, **{"anthropic-beta": CLAUDE_FALLBACK_BETA}),
                                      dict(payload, fallbacks="default"))
        if status is None or status == 400:     # no such option for this model, or the service did not accept it
            status, data = self._send(ANTHROPIC_URL, headers, payload)
        if status != 200:
            msg = str(((data or {}).get("error") or {}).get("message") or "").lower()
            kind = {401: "wrong", 403: "denied", 402: "credit", 404: "model"}.get(status)
            if status == 400 and ("credit" in msg or "billing" in msg):
                kind = "credit"
            raise TranslateError(_status_msg("Claude", status, {status: kind} if kind else {}))
        if data.get("stop_reason") == "refusal":
            raise TranslateError("Claude declined to translate this caption.")
        reply = "".join(b.get("text", "") for b in data.get("content") or [] if b.get("type") == "text")
        return _parse_ai(reply, targets, "Claude")

    # ------------------------------------------------ OpenAI-compatible
    def _openai(self, key, text, src, targets, context):
        base = self.config["openaiUrl"].rstrip("/")
        model = self.config["openaiModel"]
        if not base or not model:
            raise TranslateError("Fill in the service address and the model name in the translation settings.")
        url = base if base.endswith("/chat/completions") else base + "/chat/completions"
        payload = {"model": model, "messages": [{"role": "system", "content": INSTRUCTION},
                                                {"role": "user", "content": _ai_request(text, src, targets, context)}]}
        status, data = self._send(url, {"Authorization": f"Bearer {key}"}, payload)
        if status != 200:
            err = (data or {}).get("error")
            code = str((err or {}).get("code") or (err or {}).get("type") or "") if isinstance(err, dict) else ""
            kind = {401: "wrong", 403: "denied", 402: "credit", 404: "model"}.get(status)
            if status == 429 and "quota" in code:
                kind = "credit"
            raise TranslateError(_status_msg("The AI service", status, {status: kind} if kind else {}))
        try:
            reply = data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError):
            raise TranslateError("The AI service sent an answer the studio did not understand.")
        return _parse_ai(reply, targets, "The AI service")


def _ai_request(text, src, targets, context):
    return json.dumps({
        "caption": text,
        "written_in": AI_NAMES[src],
        "translate_into": {t: AI_NAMES[t] for t in targets},
        "context": context or "",
    }, ensure_ascii=False)


def _parse_ai(reply, targets, who):
    s = (reply or "").strip()
    s = re.sub(r"^```(?:json)?\s*|\s*```$", "", s)
    a, b = s.find("{"), s.rfind("}")
    try:
        d = json.loads(s[a:b + 1]) if a >= 0 and b > a else None
    except ValueError:
        d = None
    if isinstance(d, dict) and isinstance(d.get("translations"), dict):
        d = d["translations"]
    if not isinstance(d, dict):
        raise TranslateError(f"{who} sent an answer the studio did not understand. Try again.")
    out = {t: str(d[t]).strip() for t in targets if isinstance(d.get(t), (str, int, float)) and str(d[t]).strip()}
    if not out:
        raise TranslateError(f"{who} sent no translations. Try again.")
    return out


def _status_msg(who, status, kinds):
    kind = kinds.get(status)
    if kind == "wrong":
        return f"{who} did not accept the key. Check that the saved key is complete and still valid."
    if kind == "denied":
        return f"{who} accepted the key but does not allow it to do this. Check the key's permissions."
    if kind == "credit":
        return f"{who} says the account has no credit (or its limit is used up). Add credit there, then try again."
    if kind == "model":
        return f"{who} does not know the chosen model. Pick another model in the translation settings."
    if status == 429:
        return f"{who} says there were too many requests. Wait a minute, then try again."
    if status in (500, 502, 503, 504, 529):
        return f"{who} is busy or having problems right now. Try again in a few minutes."
    return f"{who} refused the request (code {status})."


def _scrub(msg, key):
    return msg.replace(key, "[key]") if key else msg
