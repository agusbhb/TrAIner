"""Preparación y presupuesto global del ensayo, sin red ni proveedor real."""

import asyncio
import json
from types import SimpleNamespace

import pytest
from bson import ObjectId
from test_feedback_worker import SimulatedFeedback

from app import practice
from app.config import Settings
from app.feedback_anthropic import FeedbackProviderError
from app.feedback_worker import FeedbackWorker
from app.models import TestDocument as StoredTest
from scripts.feedback_trial import (
    CONTROL,
    DB_NAME,
    BudgetedTrialProvider,
    TrialError,
    answers_for,
    authorize,
    check_database,
    check_isolation,
    inspect_trial,
    prepare_account,
    prepare_content,
    real_provider,
    report,
)


@pytest.fixture
def trial(api, tmp_path):
    client, db, settings = api
    settings.feedback_enabled = True
    settings.feedback_max_attempts = 1
    settings.feedback_max_calls = 1
    access = tmp_path / "access.json"
    access.write_text("{}", encoding="utf-8")
    client.portal.call(prepare_content, client.app.state.database)
    client.portal.call(prepare_account, client.app.state.database, access)
    return api, access


def inspect(trial):
    return trial[0][0].portal.call(inspect_trial, trial[0][0].app.state.database)


@pytest.mark.integration
def test_prepare_matches_exact_ten_question_scenario_and_sends_five_errors(trial):
    control, test, prepared, _ = inspect(trial)
    assert test.estado == "pendiente"
    assert len(test.preguntas_generadas) == 10
    assert len(prepared.entrada.respuestas) == 5
    assert [r.respuesta_dada for r in prepared.entrada.respuestas] == [
        "close",
        "don't like",
        "don't plays",
        "lve",
        "Quiero hablar de videojuegos.",
    ]
    assert prepared.prompt_version == 1
    assert len(prepared.etiquetas_por_codigo) == 9
    assert "respuesta_vacia" not in prepared.etiquetas_por_codigo
    assert control["autorizado"] is False
    assert control["llamadas_autorizadas"] == 0
    assert control["worker_habilitado"] is False
    grades = practice.grade(test.preguntas_generadas, answers_for(test))
    assert sum(answer.es_correcta for answer in grades) == 4
    assert sum(not a.respuesta_dada.strip() for a in grades) == 1


@pytest.mark.integration
def test_preparation_is_idempotent_and_preserves_attempt_account_and_budget(trial):
    api, access = trial
    client, db, _ = api
    before = {name: list(db[name].find()) for name in db.list_collection_names()}
    credentials = access.read_bytes()
    client.portal.call(prepare_content, client.app.state.database)
    client.portal.call(prepare_account, client.app.state.database, access)
    assert {name: list(db[name].find()) for name in db.list_collection_names()} == before
    assert access.read_bytes() == credentials
    summary = client.portal.call(report, client.app.state.database)
    assert summary["guia_orientativa"]["nota"] == 4
    assert summary["cupo_global_consumido"] == 0
    assert "password" not in json.dumps(summary)


@pytest.mark.integration
def test_no_explicit_authorization_cannot_call_provider(trial):
    api, _ = trial
    _, _, request, _ = inspect(trial)
    inner = SimulatedFeedback()
    gate = BudgetedTrialProvider(api[2], api[0].app.state.database, inner)
    with pytest.raises(FeedbackProviderError):
        api[0].portal.call(gate.explain, request)
    operation = authorize(api[0].app.state.database, api[2])
    with pytest.raises(TrialError):
        api[0].portal.call(lambda: operation)
    assert inner.requests == []
    assert api[1][CONTROL].find_one()["autorizado"] is False


@pytest.mark.integration
def test_authorized_budget_accepts_changed_answers_and_ignores_historical_fingerprint(trial):
    api, _ = trial
    _, _, request, _ = inspect(trial)
    inner = SimulatedFeedback()
    gate = BudgetedTrialProvider(api[2], api[0].app.state.database, inner)
    api[1][CONTROL].update_one({}, {"$set": {"peticion_sha256": "huella_historica_distinta"}})
    api[0].portal.call(
        lambda: authorize(api[0].app.state.database, api[2], authorized=True, validate_key=False)
    )
    altered = request.model_copy(deep=True)
    altered.entrada.respuestas[0].respuesta_dada = "otra respuesta"
    api[0].portal.call(gate.explain, altered)
    assert len(inner.requests) == 1
    assert inner.requests[0].entrada.respuestas[0].respuesta_dada == "otra respuesta"
    control = api[1][CONTROL].find_one()
    assert control["llamadas_autorizadas"] == 1
    assert control["peticion_sha256"] == "huella_historica_distinta"


@pytest.mark.integration
def test_global_budget_is_atomic_and_survives_provider_restart(trial):
    api, _ = trial
    _, _, request, _ = inspect(trial)
    db = api[0].app.state.database
    api[0].portal.call(lambda: authorize(db, api[2], authorized=True, validate_key=False))
    inner = SimulatedFeedback()
    first, second = (
        BudgetedTrialProvider(api[2], db, inner),
        BudgetedTrialProvider(api[2], db, inner),
    )
    altered = request.model_copy(deep=True)
    altered.entrada.respuestas[0].respuesta_dada = "otra respuesta concurrente"

    async def race():
        return await asyncio.gather(
            first.explain(request), second.explain(altered), return_exceptions=True
        )

    result = api[0].portal.call(race)
    assert sum(isinstance(item, FeedbackProviderError) for item in result) == 1
    assert len(inner.requests) == 1
    assert api[1][CONTROL].find_one()["llamadas_autorizadas"] == 1
    restarted = BudgetedTrialProvider(api[2], db, inner)
    with pytest.raises(FeedbackProviderError):
        api[0].portal.call(restarted.explain, request)
    api[0].portal.call(prepare_content, db)
    assert api[1][CONTROL].find_one()["llamadas_autorizadas"] == 1
    assert len(inner.requests) == 1
    operation = authorize(db, api[2], authorized=True, validate_key=False)
    with pytest.raises(TrialError):
        api[0].portal.call(lambda: operation)


@pytest.mark.integration
def test_complete_simulated_worker_keeps_grade_empty_label_and_one_global_call(trial):
    api, access = trial
    client, db, settings = api
    _, test, _, _ = inspect(trial)
    database = client.app.state.database
    inner = SimulatedFeedback()
    gate = BudgetedTrialProvider(settings, database, inner)
    client.portal.call(lambda: authorize(database, settings, authorized=True, validate_key=False))
    credentials = json.loads(access.read_text(encoding="utf-8"))
    token = client.post(
        "/auth/login", json={"email": credentials["email"], "password": credentials["password"]}
    ).json()["access_token"]
    headers = {"Authorization": "Bearer " + token}
    payload = {"respuestas": [a.model_dump() for a in answers_for(test)]}
    delivered = client.post(f"/tests/{test.id}/respuestas", headers=headers, json=payload)
    assert delivered.status_code == 200
    assert delivered.json()["puntuacion"] == 4
    consumer = FeedbackWorker(database, settings, gate)
    claimed = client.portal.call(consumer.claim, test.id)
    client.portal.call(consumer.process, claimed)
    response = client.get(f"/tests/{test.id}/feedback", headers=headers)
    assert response.json()["estado"] == "completado"
    assert len(response.json()["resultados"]) == 6
    assert response.json()["resultados"][-1]["etiqueta"]["codigo"] == "respuesta_vacia"
    before = list(db.Tests.find())
    assert client.get(f"/tests/{test.id}/feedback", headers=headers).status_code == 200
    assert list(db.Tests.find()) == before
    assert len(inner.requests) == 1
    assert len(inner.requests[0].entrada.respuestas) == 5
    assert db[CONTROL].find_one()["llamadas_autorizadas"] == 1


def free_attempt(trial, registration, correct=5, empty=False):
    api, _ = trial
    client, db, _ = api
    _, guide, _, _ = inspect(trial)
    credentials = {**registration, "email": "otro.alumno.ficticio@example.com"}
    assert client.post("/auth/register", json=credentials).status_code == 201
    token = client.post(
        "/auth/login", json={"email": credentials["email"], "password": credentials["password"]}
    ).json()["access_token"]
    headers = {"Authorization": "Bearer " + token}
    created = client.post("/tests", headers=headers, json={"tema_id": str(guide.tema_id)})
    assert created.status_code == 201
    test_id = created.json()["id"]
    raw = db.Tests.find_one({"_id": ObjectId(test_id)})
    answers = [
        {
            "pregunta_id": q["pregunta_id"],
            "respuesta_dada": q["solucion"]["respuestas_aceptadas"][0]
            if index < correct
            else ("   " if empty else "respuesta libre del alumno"),
        }
        for index, q in enumerate(raw["preguntas_generadas"])
    ]
    delivered = client.post(
        f"/tests/{test_id}/respuestas", headers=headers, json={"respuestas": answers}
    )
    assert delivered.status_code == 200
    assert delivered.json()["puntuacion"] == correct
    return StoredTest.model_validate(db.Tests.find_one({"_id": ObjectId(test_id)})), headers


@pytest.mark.integration
@pytest.mark.parametrize(
    "correct,empty", [(0, False), (5, False), (9, False), (10, False), (0, True)]
)
def test_free_user_answers_and_grade_do_not_restrict_authorization(
    trial, registration, correct, empty
):
    api, _ = trial
    client, db, settings = api
    test, headers = free_attempt(trial, registration, correct, empty)
    original_user = db[CONTROL].find_one()["usuario_id"]
    assert test.usuario_id != original_user
    database = client.app.state.database
    client.portal.call(lambda: authorize(database, settings, authorized=True, validate_key=False))
    inner = SimulatedFeedback()
    consumer = FeedbackWorker(database, settings, BudgetedTrialProvider(settings, database, inner))
    requires_llm = correct < 10 and not empty
    if requires_llm:
        claimed = client.portal.call(consumer.claim, test.id)
        client.portal.call(consumer.process, claimed)
    assert len(inner.requests) == int(requires_llm)
    assert db[CONTROL].find_one()["llamadas_autorizadas"] == int(requires_llm)
    response = client.get(f"/tests/{test.id}/feedback", headers=headers).json()
    assert response["estado"] == ("completado" if requires_llm else "no_necesario")
    summary = client.portal.call(report, database, str(test.id))
    assert summary["aciertos_observados"] == correct
    assert summary["respuestas_a_enviar"] == (10 - correct if requires_llm else 0)
    assert client.portal.call(report, database)["test_id"] == str(test.id)


@pytest.mark.integration
def test_new_attempt_preserves_failed_test_metrics_and_does_not_refund_any_budget(
    trial, registration
):
    api, access = trial
    client, db, settings = api
    _, guide, _, _ = inspect(trial)
    credentials = json.loads(access.read_text(encoding="utf-8"))
    token = client.post("/auth/login", json=credentials).json()["access_token"]
    delivered = client.post(
        f"/tests/{guide.id}/respuestas",
        headers={"Authorization": "Bearer " + token},
        json={"respuestas": [a.model_dump() for a in answers_for(guide)]},
    )
    assert delivered.status_code == 200
    database = client.app.state.database
    inner = SimulatedFeedback()
    gate = BudgetedTrialProvider(settings, database, inner)
    consumer = FeedbackWorker(database, settings, gate)
    claimed = client.portal.call(consumer.claim, guide.id)
    client.portal.call(consumer.process, claimed)  # Sin autorización: reproduce el bloqueo previo.
    failed = db.Tests.find_one({"_id": guide.id})
    assert failed["feedback_proceso"]["error_codigo"] == "ensayo_bloqueado"
    assert failed["feedback_proceso"]["llamadas_autorizadas"] == 1
    assert db[CONTROL].find_one()["llamadas_autorizadas"] == 0
    test, _ = free_attempt(trial, registration)
    client.portal.call(lambda: authorize(database, settings, authorized=True, validate_key=False))
    claimed = client.portal.call(consumer.claim, test.id)
    client.portal.call(consumer.process, claimed)
    assert db.Tests.find_one({"_id": guide.id}) == failed
    assert len(inner.requests) == 1
    assert db[CONTROL].find_one()["llamadas_autorizadas"] == 1
    assert client.portal.call(consumer.claim, guide.id) is None


@pytest.mark.integration
@pytest.mark.parametrize("change", ["label", "references", "snapshot", "prompt"])
def test_preflight_refuses_unreviewed_content(trial, change):
    api, _ = trial
    db = api[1]
    if change == "label":
        db.EtiquetasError.update_one({}, {"$set": {"activo": False}})
    elif change == "references":
        db.Asignaturas.update_one({}, {"$set": {"niveles.0.temas.0.etiquetas_error_ids": []}})
    elif change == "snapshot":
        db.Tests.update_one(
            {}, {"$set": {"preguntas_generadas.0.enunciado": "Cambio no revisado ___"}}
        )
    else:
        db.Prompts.update_one({"nombre": "feedback_errores"}, {"$set": {"activo": False}})
    with pytest.raises(ValueError):
        inspect(trial)


@pytest.mark.integration
def test_preparation_refuses_activity_without_trial_marker(api):
    client, db, _ = api
    db.Usuarios.insert_one({"email": "preexisting@example.com"})
    with pytest.raises(TrialError):
        client.portal.call(prepare_content, client.app.state.database)


@pytest.mark.parametrize(
    "change", ["db", "host", "replica", "bank", "enabled", "attempts", "calls", "marker"]
)
def test_isolation_configuration_is_closed_by_default(monkeypatch, change):
    monkeypatch.setenv("TRAINER_FEEDBACK_TRIAL", "1")
    data = dict(
        mongodb_uri="mongodb://feedback_trial_app:fake@mongodb:27017/?replicaSet=trainer-feedback-trial",
        mongodb_db=DB_NAME,
        jwt_secret="x" * 40,
        feedback_enabled=True,
        feedback_max_calls=1,
        feedback_max_attempts=1,
    )
    if change == "db":
        data["mongodb_db"] = "trainer"
    elif change == "host":
        data["mongodb_uri"] = (
            "mongodb://feedback_trial_app:fake@localhost:27017/?replicaSet=trainer-feedback-trial"
        )
    elif change == "replica":
        data["mongodb_uri"] = (
            "mongodb://feedback_trial_app:fake@mongodb:27017/?replicaSet=trainer-local"
        )
    elif change == "bank":
        data["bank_refill_enabled"] = True
    elif change == "enabled":
        data["feedback_enabled"] = False
    elif change == "attempts":
        data["feedback_max_attempts"] = 2
    elif change == "calls":
        data["feedback_max_calls"] = 2
    else:
        monkeypatch.delenv("TRAINER_FEEDBACK_TRIAL")
    settings = Settings(_env_file=None, **data)
    with pytest.raises(TrialError):
        check_isolation(settings)


def test_fixture_helper_cannot_write_usual_database():
    database = SimpleNamespace(name="trainer")
    with pytest.raises(TrialError):
        check_database(database)


def test_real_adapter_cannot_be_built_with_empty_key(tmp_path, monkeypatch):
    from scripts import feedback_trial

    keyfile = tmp_path / "key"
    keyfile.write_text("", encoding="utf-8")
    monkeypatch.setattr(feedback_trial, "KEY_FILE", keyfile)
    settings = Settings(
        _env_file=None, mongodb_uri="mongodb://isolated.invalid/test", jwt_secret="x" * 40
    )
    with pytest.raises(TrialError):
        real_provider(settings)


@pytest.mark.integration
def test_prepare_mode_blocks_real_adapter_before_reading_any_key(trial, monkeypatch):
    from scripts import feedback_trial

    api, _ = trial
    _, _, request, _ = inspect(trial)
    monkeypatch.setenv("FEEDBACK_TRIAL_RUN", "0")

    def forbidden(*args):
        raise AssertionError("No debe construirse el adaptador real en preparación")

    monkeypatch.setattr(feedback_trial, "real_provider", forbidden)
    gate = BudgetedTrialProvider(api[2], api[0].app.state.database)
    with pytest.raises(FeedbackProviderError):
        api[0].portal.call(gate.explain, request)
    assert api[1][CONTROL].find_one()["llamadas_autorizadas"] == 0


@pytest.mark.integration
def test_failure_never_refunds_the_global_call_budget(trial):
    api, _ = trial
    _, _, request, _ = inspect(trial)
    db = api[0].app.state.database
    api[0].portal.call(lambda: authorize(db, api[2], authorized=True, validate_key=False))
    failing = SimulatedFeedback([FeedbackProviderError("proveedor_timeout", True, {})])
    gate = BudgetedTrialProvider(api[2], db, failing)
    with pytest.raises(FeedbackProviderError):
        api[0].portal.call(gate.explain, request)
    assert api[1][CONTROL].find_one()["llamadas_autorizadas"] == 1
    replacement = SimulatedFeedback()
    restarted = BudgetedTrialProvider(api[2], db, replacement)
    with pytest.raises(FeedbackProviderError):
        api[0].portal.call(restarted.explain, request)
    assert replacement.requests == []
