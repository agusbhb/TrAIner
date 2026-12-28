from datetime import timedelta

import pytest
from bson import BSON, ObjectId
from pydantic import ValidationError
from test_models import fixed_test

from app.models import (
    ErrorLabelDocument,
    FeedbackMetrics,
    FeedbackProcess,
    Level,
    StudentAnswer,
    Topic,
)
from app.models import (
    TestDocument as StoredTest,
)
from app.seed import SEED_DATE


def completed():
    return {
        **fixed_test(),
        "estado": "completado",
        "estadisticas": {"aciertos": 0, "total_preguntas": 1},
        "respuestas_alumno": [
            {"pregunta_id": "q1", "respuesta_dada": "wrong", "es_correcta": False}
        ],
        "fechas": {"generacion": SEED_DATE, "resolucion": SEED_DATE},
    }


@pytest.mark.parametrize(
    "changes",
    [
        {"codigo": "Invalid code"},
        {"ambito": "otro"},
        {"nombre": "  "},
        {"descripcion": ""},
        {"feedback_teorico": "  "},
        {"activo": "true"},
        {"version": 1},
        {"ejemplos": []},
    ],
)
def test_label_contract_rejects_invalid_fields(changes):
    data = {
        "codigo": "codigo_valido",
        "nombre": "Nombre",
        "ambito": "general",
        "descripcion": "Criterio",
        "feedback_teorico": None,
        **changes,
    }
    with pytest.raises(ValidationError):
        ErrorLabelDocument.model_validate(data)


@pytest.mark.parametrize("kind", [Topic, Level])
def test_duplicate_curricular_label_references_are_rejected(kind):
    label_id = ObjectId()
    data = {"etiquetas_error_ids": [label_id, label_id]}
    if kind is Topic:
        data.update(tema_id=ObjectId(), nombre="Tema")
    else:
        data.update(nivel_id=ObjectId(), nombre_curso="Curso")
    with pytest.raises(ValidationError, match="repetirse"):
        kind.model_validate(data)


@pytest.mark.parametrize(
    "changes",
    [
        {"es_correcta": True, "etiqueta_error_id": "730000000000000000000001"},
        {"es_correcta": True, "feedback": "Texto"},
        {"feedback": "Texto"},
        {"feedback": "  ", "etiqueta_error_id": "730000000000000000000001"},
        {
            "respuesta_dada": "  ",
            "feedback": "Texto",
            "etiqueta_error_id": "730000000000000000000001",
        },
        {"etiqueta_error_id": "not-an-id"},
    ],
)
def test_answer_feedback_invariants(changes):
    data = {"pregunta_id": "q1", "respuesta_dada": "wrong", "es_correcta": False, **changes}
    with pytest.raises(ValidationError):
        StudentAnswer.model_validate(data)


def test_unclassified_answer_is_null_and_individual_feedback_uses_bson_reference():
    answer = StudentAnswer(pregunta_id="q1", respuesta_dada="wrong", es_correcta=False)
    assert answer.feedback is None
    assert answer.etiqueta_error_id is None
    answer.etiqueta_error_id = ObjectId()
    answer.feedback = "Revisa la forma del verbo."
    stored = BSON.encode(answer.model_dump())
    assert BSON(stored).decode()["etiqueta_error_id"] == answer.etiqueta_error_id


@pytest.mark.parametrize("state", ["pendiente", "en_curso", "completado", "error", "no_necesario"])
def test_feedback_states_do_not_replace_completed_test_state(state):
    data = completed()
    process = {"estado": state, "creado_en": SEED_DATE}
    if state == "en_curso":
        process.update(intentos=1, token=ObjectId(), lease_hasta=SEED_DATE + timedelta(seconds=90))
    if state in ("completado", "no_necesario"):
        process["finalizado_en"] = SEED_DATE
    if state == "no_necesario":
        data["respuestas_alumno"][0]["respuesta_dada"] = "  "
    if state == "completado":
        data.update(
            prompt_evaluacion_id=ObjectId(),
            prompt_evaluacion_version=1,
            modelo_evaluacion={"proveedor": "anthropic", "modelo": "model-test"},
        )
    data["feedback_proceso"] = process
    test = StoredTest.model_validate(data)
    assert test.estado == "completado"
    assert test.estadisticas.aciertos == 0
    assert test.feedback_proceso.estado == state


@pytest.mark.parametrize(
    "changes",
    [
        {"estado": "unknown"},
        {"estado": "en_curso"},
        {"intentos": -1},
        {"token": "730000000000000000000001"},
        {"reintento_en": SEED_DATE},
        {"estado": "completado"},
        {"finalizado_en": SEED_DATE - timedelta(seconds=1)},
    ],
)
def test_feedback_process_rejects_invalid_state_or_execution(changes):
    data = {"creado_en": SEED_DATE, **changes}
    with pytest.raises(ValidationError):
        FeedbackProcess.model_validate(data)


def test_feedback_requires_completed_grade_eligible_errors_and_trace():
    data = fixed_test()
    data["feedback_proceso"] = {"creado_en": SEED_DATE}
    with pytest.raises(ValidationError, match="completado"):
        StoredTest.model_validate(data)
    data = completed()
    data["respuestas_alumno"][0]["respuesta_dada"] = ""
    data["feedback_proceso"] = {"creado_en": SEED_DATE}
    with pytest.raises(ValidationError, match="excluye"):
        StoredTest.model_validate(data)
    data = completed()
    data["feedback_proceso"] = {
        "creado_en": SEED_DATE,
        "estado": "no_necesario",
        "finalizado_en": SEED_DATE,
    }
    with pytest.raises(ValidationError, match="errores no vacíos"):
        StoredTest.model_validate(data)
    data["feedback_proceso"]["estado"] = "completado"
    with pytest.raises(ValidationError, match="trazabilidad"):
        StoredTest.model_validate(data)


def test_legacy_empty_fields_are_read_without_mutating_input_or_reserializing_them():
    data = completed()
    data.update(feedback_ia=None, etiquetas_error=[])
    test = StoredTest.model_validate(data)
    assert "feedback_ia" in data
    assert data["etiquetas_error"] == []
    assert "feedback_ia" not in test.model_dump()
    assert "etiquetas_error" not in test.model_dump()
    assert test.feedback_proceso is None


@pytest.mark.parametrize(
    "changes", [{"feedback_ia": "Conservar texto"}, {"etiquetas_error": ["anterior"]}]
)
def test_nonempty_legacy_feedback_requires_explicit_migration(changes):
    data = {**completed(), **changes}
    with pytest.raises(ValidationError, match="migración"):
        StoredTest.model_validate(data)


def test_feedback_metrics_preserve_unknown_total_and_known_subtotal():
    metrics = FeedbackMetrics(
        latencia_ms=100,
        tokens_entrada=None,
        tokens_entrada_conocidos=40,
        llamadas=[
            {"intento": 1, "tokens_entrada": 40},
            {"intento": 2, "error_codigo": "proveedor_error"},
        ],
    )
    assert metrics.tokens_entrada is None
    assert metrics.tokens_entrada_conocidos == 40
    assert metrics.llamadas[1].tokens_entrada is None
