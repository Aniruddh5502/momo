"""Turn an exception from a model call into a few readable lines.

The full error is still written to .momo/last_error.log so nothing is lost for debugging.
"""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

LOG_FILE = Path(__file__).resolve().parents[1] / ".momo" / "last_error.log"

HINTS = {
    400: "The provider rejected the request.",
    401: "Authentication failed. Check the API key for this provider in .env.",
    403: "Access denied by the provider. Check the key and its permissions.",
    404: "Model or endpoint not found. Check the model name in config.json.",
    408: "The provider timed out.",
    413: "The request is too large for this model. Try /compact or /clear.",
    429: "Rate limited by the provider.",
    500: "The provider had an internal error.",
    502: "The provider gateway failed.",
    503: "The provider is unavailable right now.",
}
RETRY_HINT = "Wait a moment, then send the message again."
MAX_DETAIL = 160


def _status(exc: BaseException) -> int | None:
    for obj in (exc, getattr(exc, "response", None)):
        code = getattr(obj, "status_code", None)
        if isinstance(code, int):
            return code
    return None


def _provider_detail(exc: BaseException) -> tuple[str, str]:
    """(provider name, short upstream message) from an OpenAI-style error body, if present."""
    body = getattr(exc, "body", None)
    if not isinstance(body, dict):
        return "", ""
    err = body.get("error", body)
    if not isinstance(err, dict):
        return "", ""
    meta = err.get("metadata") if isinstance(err.get("metadata"), dict) else {}
    provider = str(meta.get("provider_name") or "")
    text = str(meta.get("raw") or err.get("message") or "")
    # keep the first sentence only; the rest is usually links and advice
    first = re.split(r"(?<=[.!?])\s", text.strip(), maxsplit=1)[0]
    return provider, first


def _is_connection_problem(exc: BaseException) -> bool:
    names = {c.__name__ for c in type(exc).__mro__}
    return bool(names & {"APIConnectionError", "ConnectError", "ConnectionError", "APITimeoutError", "ReadTimeout"})


def _clip(text: str, limit: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _log(exc: BaseException) -> None:
    try:
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        LOG_FILE.write_text(f"{stamp}\n{type(exc).__name__}: {exc}\n", encoding="utf-8")
    except OSError:
        pass  # logging must never hide the real error


def format_error(exc: BaseException) -> list[str]:
    """Lines to show the user for an exception. Also logs the full error."""
    _log(exc)

    if _is_connection_problem(exc):
        return ["Could not reach the model server.", "Check that it is running and the URL in config is right."]

    status = _status(exc)
    provider, detail = _provider_detail(exc)
    if status is not None:
        title = HINTS.get(status, f"The request failed with status {status}.")
        if provider:
            title = title.rstrip(".") + f" ({provider})."
        lines = [title]
        if detail:
            lines.append(_clip(detail, MAX_DETAIL))
        lines.append(RETRY_HINT if status in (408, 429, 500, 502, 503) else "See .momo/last_error.log for details.")
        return lines

    first = _clip(str(exc).splitlines()[0] if str(exc).strip() else "no details", MAX_DETAIL)
    return [f"{type(exc).__name__}: {first}", "See .momo/last_error.log for details."]