"""Namens-Templating für den Staging/Rollout-Manager: erzeugt Gerätenamen aus
einem Muster wie "HAP-AX-{seq:03d}" oder "KH-{site}-AP-{seq}" für die
Masseninbetriebnahme (z.B. 300 HAP AX für ein Krankenhaus an einem Tag)."""

from __future__ import annotations


def render_identity(pattern: str, seq: int, **context: str) -> str:
    try:
        return pattern.format(seq=seq, **context)
    except (KeyError, ValueError, IndexError) as exc:
        raise ValueError(f"Namensmuster '{pattern}' konnte nicht aufgelöst werden: {exc}") from exc
