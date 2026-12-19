# Last updated: 2026-12-19 UTC · Claude (Sonnet 5.5, advisory) · new: environment switches for the answer step of both Oracles (model, max tokens, timeout, effort); every default leaves today's behaviour unchanged
"""Environment switches for the ANSWER step of the Classic and the Graph Oracle.

Why: the answer model, its token limit, its timeout and its reasoning effort were fixed in code, so trying a newer
model (for example claude-sonnet-5-5, which thinks by default and counts that thinking against max_tokens) meant
editing the server. These four switches let one process run the Oracles with other settings, for example a local
server or a separate service, without touching the live site's behaviour:

    ORACLE_ANSWER_MODEL        model id for the answer step            (unset: the server's MODEL, today claude-sonnet-4-6)
    ORACLE_ANSWER_MAX_TOKENS   max_tokens of the answer step           (unset: the call site's own value)
    ORACLE_ANSWER_TIMEOUT      seconds before the answer call is cut   (unset: the call site's own value)
    ORACLE_ANSWER_EFFORT       low | medium | high | xhigh | max       (unset: nothing is sent, so the model's own default)

Unset, empty or invalid values fall back to the default, so nothing changes unless a switch is set on purpose.
The Graph Oracle's older KG_ORACLE_MODEL and KG_ORACLE_MAX_TOKENS still win over these for the graph answer.
Not covered on purpose: the small decision, keyword, rewrite and consensus calls keep their own models and limits.
"""
import os

EFFORT_LEVELS = ("low", "medium", "high", "xhigh", "max")


def _clean(name):
    return (os.environ.get(name) or "").strip()


def model(default):
    return _clean("ORACLE_ANSWER_MODEL") or default


def max_tokens(default):
    raw = _clean("ORACLE_ANSWER_MAX_TOKENS")
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if value > 0 else default


def timeout(default):
    raw = _clean("ORACLE_ANSWER_TIMEOUT")
    try:
        value = float(raw)
    except ValueError:
        return default
    return value if value > 0 else default


def extra_kwargs():
    """Extra keyword arguments for the answer call: {'output_config': {'effort': ...}} or nothing."""
    effort = _clean("ORACLE_ANSWER_EFFORT").lower()
    return {"output_config": {"effort": effort}} if effort in EFFORT_LEVELS else {}
