"""Ledger de llamadas autorizado antes del HTTP y consumos conocidos, sin payloads."""

import re

from pydantic import ValidationError

from app.llm_contracts import LLMMetrics
from app.models import FeedbackCallMetrics, FeedbackMetrics


def safe_metric_fields(diagnostic, redact):
    # Validar cada metadato por separado para no perder tokens válidos por otro campo inválido.
    fields = {}
    for key in LLMMetrics.model_fields:
        value = diagnostic.get(key)
        if isinstance(value, str):
            value = redact(value)
        try:
            fields[key] = getattr(LLMMetrics.model_validate({key: value}), key)
        except ValidationError:
            fields[key] = None
    return fields


def diagnostic_word(value):
    if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_.$\[\]-]{1,100}", value):
        return value
    return "contrato"


def safe_issues(diagnostic, redact):
    raw = diagnostic.get("errores")
    if not isinstance(raw, list):
        return []
    # Solo rutas/reglas, nunca mensajes libres, cuerpos o inputs del proveedor.
    return [
        {
            key: diagnostic_word(
                redact(value) if isinstance(value := issue.get(key), str) else value
            )
            for key in ("campo", "regla")
        }
        for issue in raw[:20]
        if isinstance(issue, dict)
    ]


def call_metrics(request, diagnostic, error_code=None, redact=lambda value: value):
    fields = safe_metric_fields(diagnostic, redact)
    details = {
        "intento": request.intento,
        "prompt_id": request.prompt_id,
        "prompt_version": request.prompt_version,
        "respuestas_solicitadas": len(request.entrada.respuestas),
        "error_codigo": error_code,
        "diagnosticos": safe_issues(diagnostic, redact),
    }
    for key in ("latencia_ms", "respuestas_recibidas"):
        value = diagnostic.get(key)
        if type(value) is int and value >= 0:
            details[key] = value
    stop = diagnostic.get("stop_reason")
    if isinstance(stop, str) and re.fullmatch(r"[a-z_]{1,100}", stop):
        details["stop_reason"] = stop
    return FeedbackCallMetrics(**fields, **details)


def aggregate_calls(calls):
    changes = {
        "llamadas": calls,
        "latencia_ms": sum(call.latencia_ms or 0 for call in calls),
    }
    for key in ("tokens_entrada", "tokens_salida", "coste_estimado_usd"):
        values = [getattr(call, key) for call in calls]
        changes[key] = sum(values) if values and all(v is not None for v in values) else None
        if key != "coste_estimado_usd":
            known = [value for value in values if value is not None]
            changes[key + "_conocidos"] = sum(known) if known else None
    if calls:
        for key in ("id_llamada", "modelo_utilizado", "proveedor_utilizado"):
            changes[key] = getattr(calls[-1], key)
    return FeedbackMetrics(**changes)
