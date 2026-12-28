from types import SimpleNamespace

import pytest
from bson import ObjectId

from app.feedback_metrics import aggregate_calls, call_metrics


@pytest.fixture
def request_data():
    return SimpleNamespace(
        intento=1,
        prompt_id=ObjectId(),
        prompt_version=1,
        entrada=SimpleNamespace(respuestas=["q1"]),
    )


def test_metrics_sanitize_each_field_without_losing_valid_zero_consumption(request_data):
    diagnostic = {
        "tokens_entrada": True,
        "tokens_salida": 0,
        "id_llamada": "invalid / id",
        "modelo_utilizado": "secret-model",
        "latencia_ms": False,
        "respuestas_recibidas": -1,
        "stop_reason": "not a safe stop reason",
        "errores": "bad",
    }
    metrics = call_metrics(request_data, diagnostic, redact=lambda s: s.replace("secret", "safe"))
    assert metrics.tokens_entrada is None
    assert metrics.tokens_salida == 0
    assert metrics.id_llamada is None
    assert metrics.modelo_utilizado == "safe-model"
    assert metrics.latencia_ms is None
    assert metrics.respuestas_recibidas is None
    assert metrics.stop_reason is None
    assert metrics.diagnosticos == []
    totals = aggregate_calls([metrics])
    assert totals.tokens_salida == 0
    assert totals.tokens_salida_conocidos == 0
    assert totals.tokens_entrada is None
    assert totals.tokens_entrada_conocidos is None


def test_metrics_diagnostics_keep_only_safe_bounded_paths_and_rules(request_data):
    raw = [None, "ignored", {"campo": "A response contains spaces and private text", "regla": 3}]
    raw.extend([{"campo": "resultados.0.feedback", "regla": "string_too_long", "input": "NO"}] * 30)
    metrics = call_metrics(request_data, {"errores": raw, "stop_reason": "max_tokens"})
    assert metrics.diagnosticos[0].campo == "contrato"
    assert metrics.diagnosticos[0].regla == "contrato"
    assert len(metrics.diagnosticos) == 18
    assert metrics.stop_reason == "max_tokens"
    assert "private" not in str(metrics.model_dump())
    assert "input" not in metrics.diagnosticos[1].model_dump()


def test_metrics_empty_ledger_keeps_unknown_totals(request_data):
    metrics = aggregate_calls([])
    assert metrics.llamadas == []
    assert metrics.tokens_entrada is None
    assert metrics.coste_estimado_usd is None
    unknown = call_metrics(request_data, {})
    known = call_metrics(
        request_data,
        {"tokens_entrada": 5, "tokens_salida": 7, "latencia_ms": 4, "respuestas_recibidas": 1},
    )
    totals = aggregate_calls([unknown, known])
    assert totals.tokens_entrada is None
    assert totals.tokens_entrada_conocidos == 5
    assert totals.tokens_salida_conocidos == 7
    assert totals.latencia_ms == 4
    assert totals.llamadas[1].respuestas_recibidas == 1


def test_diagnostic_paths_and_rules_also_redact_credentials(request_data):
    secret = "synthetic-test-secret"
    metrics = call_metrics(
        request_data,
        {"errores": [{"campo": secret, "regla": secret}]},
        redact=lambda value: value.replace(secret, "REDACTADO"),
    )
    assert secret not in str(metrics.model_dump())
    assert metrics.diagnosticos[0].campo == "REDACTADO"
    assert metrics.diagnosticos[0].regla == "REDACTADO"
