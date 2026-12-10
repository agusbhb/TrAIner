"""Integración aislada del consumidor y API: todos los proveedores son simulados."""

import asyncio

import pytest
from bson import ObjectId
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError
from pymongo.errors import AutoReconnect

from app.config import Settings
from app.feedback_anthropic import FeedbackProviderError
from app.feedback_contracts import FeedbackResponse
from app.feedback_worker import (
    LEASE,
    RETRY,
    FeedbackWorker,
    now,
)
from app.main import create_app
from app.models import AIModel, FeedbackProcess
from app.models import TestDocument as StoredTest
from app.seed import seed_database


class SimulatedFeedback:
    model = AIModel(proveedor="anthropic", modelo="claude-haiku-4-5-20251001")

    def __init__(self, outcomes=()):
        self.outcomes = list(outcomes)
        self.requests = []

    async def explain(self, request):
        self.requests.append(request)
        outcome = self.outcomes.pop(0) if self.outcomes else None
        if isinstance(outcome, BaseException):
            raise outcome
        if callable(outcome):
            return await outcome(request)
        label_id = request.etiquetas_por_codigo["error_vocabulario"]
        return FeedbackResponse(
            resultados=[
                {
                    "pregunta_id": q.pregunta_id,
                    "feedback": "Revisa la palabra que completa la oración.",
                    "etiqueta_error_id": label_id,
                }
                for q in request.entrada.respuestas
            ],
            tokens_entrada=100,
            tokens_salida=20,
            id_llamada=f"msg_{len(self.requests)}",
            modelo_utilizado=self.model.modelo,
            proveedor_utilizado="Anthropic",
            latencia_ms=7,
            stop_reason="end_turn",
        )


@pytest.fixture
def scenario(api, registration):
    client, db, settings = api
    counter = 0

    def create(kind="mixed", enabled=True):
        nonlocal counter
        counter += 1
        settings.feedback_enabled = enabled
        payload = {**registration, "email": f"feedback{counter}@example.com"}
        assert client.post("/auth/register", json=payload).status_code == 201
        token = client.post(
            "/auth/login", json={"email": payload["email"], "password": payload["password"]}
        ).json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        topic = client.get("/asignaturas").json()[0]["niveles"][0]["temas"][0]["tema_id"]
        created = client.post("/tests", headers=headers, json={"tema_id": topic})
        assert created.status_code == 201
        test_id = created.json()["id"]
        raw = db.Tests.find_one({"_id": ObjectId(test_id)})
        answers = []
        for index, q in enumerate(raw["preguntas_generadas"]):
            value = q["solucion"]["respuestas_aceptadas"][0]
            if kind == "empty" or (kind == "mixed" and index == 1):
                value = "  " if index % 2 else ""
            elif kind == "wrong" or (kind == "mixed" and index == 0):
                value = "wrong"
            answers.append({"pregunta_id": q["pregunta_id"], "respuesta_dada": value})
        submitted = client.post(
            f"/tests/{test_id}/respuestas", headers=headers, json={"respuestas": answers}
        )
        assert submitted.status_code == 200
        test = StoredTest.model_validate(db.Tests.find_one({"_id": ObjectId(test_id)}))
        return test, headers, answers, submitted

    return create


def worker(api, provider=None, **changes):
    client, _, settings = api
    data = settings.model_dump()
    data.update(feedback_enabled=True, feedback_retry_seconds=0)
    data.update(changes)
    configuration = Settings(_env_file=None, **data)
    return FeedbackWorker(client.app.state.database, configuration, provider or SimulatedFeedback())


def claim_process(api, consumer, test_id):
    client = api[0]
    claimed = client.portal.call(consumer.claim, test_id)
    assert claimed is not None
    client.portal.call(consumer.process, claimed)
    return claimed


def stored(api, identifier):
    return StoredTest.model_validate(api[1].Tests.find_one({"_id": identifier}))


def expire(api, identifier):
    raw = api[1].Tests.find_one({"_id": identifier})
    api[1].Tests.update_one(
        {"_id": identifier}, {"$set": {LEASE: raw["feedback_proceso"]["creado_en"]}}
    )


@pytest.mark.integration
@pytest.mark.parametrize(
    "kind,enabled,state",
    [
        ("correct", True, "no_necesario"),
        ("empty", True, "no_necesario"),
        ("mixed", True, "pendiente"),
        ("wrong", True, "pendiente"),
        ("mixed", False, "error"),
        ("empty", False, "no_necesario"),
    ],
)
def test_submission_is_immediate_atomic_and_deterministic(api, scenario, kind, enabled, state):
    test, headers, answers, response = scenario(kind, enabled)
    assert test.estado == "completado"
    assert test.feedback_proceso.estado == state
    assert test.feedback_proceso.intentos == 0
    assert test.feedback_proceso.llamadas_autorizadas == 0
    assert api[0].app.state.feedback_worker.task is None
    assert response.json()["aciertos"] == sum(a.es_correcta for a in test.respuestas_alumno)
    for answer in test.respuestas_alumno:
        if not answer.respuesta_dada.strip():
            label = api[1].EtiquetasError.find_one({"_id": answer.etiqueta_error_id})
            assert label["codigo"] == "respuesta_vacia"
            assert answer.feedback is None
    duplicate = api[0].post(
        f"/tests/{test.id}/respuestas", headers=headers, json={"respuestas": answers}
    )
    assert duplicate.status_code == 409
    assert stored(api, test.id) == test
    if not enabled and kind == "mixed":
        assert test.feedback_proceso.error_codigo == "feedback_desactivado"
        assert api[0].portal.call(worker(api).claim, test.id) is None


@pytest.mark.integration
def test_success_persists_all_feedback_without_changing_academic_data(api, scenario):
    test, headers, _, _ = scenario()
    consumer = worker(api)
    original = test.model_dump(
        exclude={
            "respuestas_alumno",
            "feedback_proceso",
            "prompt_evaluacion_id",
            "prompt_evaluacion_version",
            "modelo_evaluacion",
        }
    )
    claimed = claim_process(api, consumer, test.id)
    api[0].portal.call(consumer.process, claimed)
    result = stored(api, test.id)
    assert result.feedback_proceso.estado == "completado"
    assert result.feedback_proceso.llamadas_autorizadas == 1
    assert len(consumer.provider.requests) == 1
    assert len(consumer.provider.requests[0].entrada.respuestas) == 1
    assert result.model_dump(include=set(original)) == original
    for before, after in zip(test.respuestas_alumno, result.respuestas_alumno, strict=True):
        assert before.respuesta_dada == after.respuesta_dada
        assert before.es_correcta == after.es_correcta
        if before.es_correcta or not before.respuesta_dada.strip():
            assert before == after
    assert result.respuestas_alumno[0].feedback is not None
    assert result.prompt_evaluacion_version == 1
    assert result.modelo_evaluacion == consumer.provider.model
    assert result.feedback_proceso.metricas.tokens_entrada == 100
    assert result.feedback_proceso.metricas.tokens_salida == 20
    assert result.feedback_proceso.metricas.coste_estimado_usd is None
    before = api[1].Tests.find_one({"_id": test.id})
    first = api[0].get(f"/tests/{test.id}/feedback", headers=headers)
    assert first.status_code == 200
    public = first.json()
    assert public["estado"] == "completado"
    assert len(public["resultados"]) == 2
    assert public["resultados"][0]["etiqueta"]["feedback_teorico"] is not None
    assert public["resultados"][1]["etiqueta"]["codigo"] == "respuesta_vacia"
    assert public["resultados"][1]["etiqueta"]["feedback_teorico"] is None
    assert api[0].get(f"/tests/{test.id}/feedback", headers=headers).json() == public
    assert api[1].Tests.find_one({"_id": test.id}) == before
    assert len(consumer.provider.requests) == 1
    for forbidden in ("token", "lease_hasta", "metricas", "diagnosticos", "prompt_id"):
        assert forbidden not in public
    assert api[0].portal.call(consumer.claim, test.id) is None


@pytest.mark.integration
def test_concurrent_consumers_and_call_authorizations_are_unique(api, scenario):
    test, _, _, _ = scenario()
    first, second = worker(api), worker(api)

    async def race():
        return await asyncio.gather(first.claim(test.id), second.claim(test.id))

    claims = api[0].portal.call(race)
    assert sum(c is not None for c in claims) == 1
    claimed = next(c for c in claims if c is not None)

    async def reserve_twice():
        return await asyncio.gather(first.prepare(claimed), second.prepare(claimed))

    reservations = api[0].portal.call(reserve_twice)
    assert sum(r[1] is not None for r in reservations) == 1
    assert stored(api, test.id).feedback_proceso.llamadas_autorizadas == 1


@pytest.mark.integration
def test_restart_lease_recovery_fences_old_worker_and_keeps_unknown_consumption(api, scenario):
    test, _, _, _ = scenario()
    first, second = worker(api), worker(api)
    old = api[0].portal.call(first.claim, test.id)
    request1, reserved1 = api[0].portal.call(first.prepare, old)
    response1 = api[0].portal.call(first.provider.explain, request1)
    expire(api, test.id)
    assert api[0].portal.call(first.publish, reserved1, request1, response1) is False
    assert api[0].portal.call(first.fail, reserved1, "proveedor_timeout", True) is False
    assert api[0].portal.call(first.reserve_call, reserved1, request1, first.provider.model) is None
    current = api[0].portal.call(second.claim, test.id)
    assert current.feedback_proceso.token != old.feedback_proceso.token
    assert current.feedback_proceso.intentos == 2
    api[0].portal.call(second.process, current)
    result = stored(api, test.id)
    assert result.feedback_proceso.estado == "completado"
    assert result.feedback_proceso.llamadas_autorizadas == 2
    metrics = result.feedback_proceso.metricas
    assert len(metrics.llamadas) == 2
    assert metrics.llamadas[0].tokens_entrada is None
    assert metrics.tokens_entrada is None
    assert metrics.tokens_entrada_conocidos == 100
    assert metrics.tokens_salida is None
    assert metrics.tokens_salida_conocidos == 20


@pytest.mark.integration
def test_crashes_cannot_reset_durable_budget_or_authorize_fourth_call(api, scenario):
    test, _, _, _ = scenario()
    provider = SimulatedFeedback()
    for attempt in range(1, 4):
        consumer = worker(api, provider)
        current = api[0].portal.call(consumer.claim, test.id)
        _, authorized = api[0].portal.call(consumer.prepare, current)
        assert authorized.feedback_proceso.llamadas_autorizadas == attempt
        expire(api, test.id)
    restarted = worker(api, provider)
    assert api[0].portal.call(restarted.claim, test.id) is None
    result = stored(api, test.id)
    assert result.feedback_proceso.estado == "error"
    assert result.feedback_proceso.error_codigo == "presupuesto_agotado"
    assert result.feedback_proceso.intentos == 3
    assert result.feedback_proceso.llamadas_autorizadas == 3
    assert len(result.feedback_proceso.metricas.llamadas) == 3
    assert result.feedback_proceso.metricas.tokens_entrada is None
    assert provider.requests == []


@pytest.mark.integration
@pytest.mark.parametrize(
    "code,temporary,retryable",
    [
        ("proveedor_timeout", True, True),
        ("proveedor_http_429", True, True),
        ("proveedor_http_529", True, True),
        ("contrato_invalido", False, True),
        ("proveedor_http_401", False, False),
        ("proveedor_no_configurado", False, False),
    ],
)
def test_error_policy_and_public_status(api, scenario, code, temporary, retryable):
    test, headers, _, _ = scenario()
    error = FeedbackProviderError(
        code,
        temporary,
        {
            "tokens_entrada": 42,
            "tokens_salida": None,
            "id_llamada": "req_error",
            "errores": [
                {"campo": "resultados.0.feedback", "regla": "string_too_long", "input": "NO_LOG"}
            ],
        },
    )
    consumer = worker(api, SimulatedFeedback([error]))
    claim_process(api, consumer, test.id)
    result = stored(api, test.id)
    process = result.feedback_proceso
    assert process.estado == "error"
    assert (process.reintento_en is not None) is retryable
    assert (process.finalizado_en is None) is retryable
    assert process.metricas.tokens_entrada == 42
    assert process.metricas.tokens_salida is None
    assert process.metricas.llamadas[0].error_codigo == code
    assert process.metricas.llamadas[0].diagnosticos[0].campo == "resultados.0.feedback"
    assert "NO_LOG" not in str(process.model_dump())
    public = api[0].get(f"/tests/{test.id}/feedback", headers=headers).json()
    assert public["reintentable"] is retryable
    assert public["definitivo"] is (not retryable)
    assert result.respuestas_alumno == test.respuestas_alumno
    assert result.estadisticas == test.estadisticas
    if retryable:
        claim_process(api, consumer, test.id)
        final = stored(api, test.id)
        assert final.feedback_proceso.estado == "completado"
        assert final.feedback_proceso.metricas.tokens_entrada == 142
        assert final.feedback_proceso.metricas.tokens_salida is None
        assert final.feedback_proceso.metricas.tokens_salida_conocidos == 20
    else:
        assert api[0].portal.call(consumer.claim, test.id) is None


@pytest.mark.integration
def test_retry_wait_and_terminal_exhaustion_preserve_three_call_metrics(api, scenario):
    test, _, _, _ = scenario()
    errors = [
        FeedbackProviderError(
            "proveedor_http_500", True, {"tokens_entrada": 10, "tokens_salida": 3}
        )
        for _ in range(3)
    ]
    consumer = worker(api, SimulatedFeedback(errors), feedback_retry_seconds=5)
    for attempt in range(1, 4):
        claim_process(api, consumer, test.id)
        result = stored(api, test.id)
        assert result.feedback_proceso.intentos == attempt
        assert result.feedback_proceso.metricas.tokens_entrada == 10 * attempt
        assert result.feedback_proceso.metricas.tokens_salida == 3 * attempt
        assert api[0].portal.call(consumer.claim, test.id) is None
        if attempt < 3:
            api[1].Tests.update_one(
                {"_id": test.id}, {"$set": {RETRY: result.feedback_proceso.creado_en}}
            )
    assert len(consumer.provider.requests) == 3
    assert result.feedback_proceso.reintento_en is None
    assert result.feedback_proceso.finalizado_en is not None
    assert result.estadisticas == test.estadisticas


@pytest.mark.integration
def test_invalid_last_result_never_publishes_partial_feedback(api, scenario):
    test, _, _, _ = scenario("wrong")

    async def invalid(request):
        response = await SimulatedFeedback().explain(request)
        response.resultados[-1].etiqueta_error_id = ObjectId()
        return response

    consumer = worker(api, SimulatedFeedback([invalid]))
    claim_process(api, consumer, test.id)
    result = stored(api, test.id)
    assert result.feedback_proceso.error_codigo == "contrato_invalido"
    assert result.feedback_proceso.reintento_en is not None
    assert result.respuestas_alumno == test.respuestas_alumno
    assert result.feedback_proceso.metricas.tokens_entrada == 100
    claim_process(api, consumer, test.id)
    assert stored(api, test.id).feedback_proceso.estado == "completado"


@pytest.mark.integration
def test_missing_credentials_is_terminal_without_authorizing_http(api, scenario):
    test, _, _, _ = scenario()
    consumer = worker(api)
    consumer.provider = None
    claim_process(api, consumer, test.id)
    result = stored(api, test.id)
    assert result.feedback_proceso.error_codigo == "proveedor_no_configurado"
    assert result.feedback_proceso.llamadas_autorizadas == 0
    assert result.feedback_proceso.reintento_en is None
    assert result.estadisticas == test.estadisticas


@pytest.mark.integration
def test_feedback_query_auth_ownership_pending_legacy_and_historical_theory(api, scenario):
    test, headers, _, _ = scenario()
    other, other_headers, _, _ = scenario()
    client, db, _ = api
    assert client.get(f"/tests/{test.id}/feedback").status_code == 401
    assert client.get(f"/tests/{test.id}/feedback", headers=other_headers).status_code == 404
    assert client.get(f"/tests/{ObjectId()}/feedback", headers=headers).status_code == 404
    assert client.get("/tests/invalid/feedback", headers=headers).status_code == 422
    db.Tests.update_one({"_id": other.id}, {"$unset": {"feedback_proceso": ""}})
    legacy = client.get(f"/tests/{other.id}/feedback", headers=other_headers).json()
    assert legacy["estado"] is None
    before = list(db.Tests.find())
    assert client.get(f"/tests/{test.id}/feedback", headers=headers).status_code == 200
    assert list(db.Tests.find()) == before
    claim_process(api, worker(api), test.id)
    db.EtiquetasError.update_one({"codigo": "error_vocabulario"}, {"$set": {"activo": False}})
    historical = client.get(f"/tests/{test.id}/feedback", headers=headers).json()
    assert historical["resultados"][0]["etiqueta"]["codigo"] == "error_vocabulario"
    db.EtiquetasError.update_one(
        {"codigo": "respuesta_vacia"}, {"$set": {"feedback_teorico": "TEORIA_ANTIGUA_NO_MOSTRAR"}}
    )
    assert (
        client.get(f"/tests/{test.id}/feedback", headers=headers).json()["resultados"][1][
            "etiqueta"
        ]["feedback_teorico"]
        is None
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"feedback_lease_seconds": 60},
        {"feedback_poll_seconds": 0},
        {"feedback_retry_seconds": -1},
        {"feedback_max_attempts": 4},
        {"feedback_max_calls": 4},
    ],
)
def test_invalid_feedback_configuration_is_rejected(changes):
    data = {"mongodb_uri": "mongodb://isolated.invalid/test", "jwt_secret": "a" * 40, **changes}
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **data)


@pytest.mark.parametrize(
    "changes",
    [
        {"intentos": 4},
        {"llamadas_autorizadas": 1},
        {"intentos": 2, "llamadas_autorizadas": 3},
        {"limite_llamadas": 4},
    ],
)
def test_durable_budget_contract_is_validated(changes):
    data = {"creado_en": now(), **changes}
    with pytest.raises(ValidationError):
        FeedbackProcess.model_validate(data)


@pytest.mark.integration
def test_disabled_worker_and_budgets_are_independent_of_refill(api, scenario):
    test, _, _, _ = scenario()
    client, _, settings = api
    settings.feedback_enabled = False
    disabled = FeedbackWorker(client.app.state.database, settings, SimulatedFeedback())
    disabled.start()
    assert disabled.task is None
    assert client.portal.call(disabled.claim, test.id) is None
    client.portal.call(disabled.process, test)
    assert disabled.provider.requests == []
    consumer = worker(api, feedback_max_calls=1, feedback_max_attempts=2)
    assert consumer.settings.bank_refill_max_attempts == 3
    assert consumer.settings.bank_refill_enabled is False
    claim_process(api, consumer, test.id)
    assert stored(api, test.id).feedback_proceso.estado == "completado"


@pytest.mark.integration
def test_uncertain_publication_does_not_overwrite_committed_feedback(api, scenario, monkeypatch):
    test, _, _, _ = scenario()
    consumer = worker(api)
    original = consumer.publish

    async def committed_then_disconnected(*args):
        await original(*args)
        raise AutoReconnect("no registrar credenciales")

    monkeypatch.setattr(consumer, "publish", committed_then_disconnected)
    claim_process(api, consumer, test.id)
    assert stored(api, test.id).feedback_proceso.estado == "completado"
    assert api[0].portal.call(consumer.claim, test.id) is None


@pytest.mark.integration
def test_lifespan_runs_one_test_at_a_time_and_stops_cleanly(api):
    _, db, settings = api
    data = settings.model_dump()
    data.update(feedback_enabled=True, feedback_poll_seconds=0.01)
    provider = SimulatedFeedback()
    app = create_app(Settings(_env_file=None, **data), feedback_provider=provider)
    with TestClient(app) as client:
        client.portal.call(seed_database, app.state.database)
        task = app.state.feedback_worker.task
        assert task.get_name() == "test-feedback"
        assert app.state.refiller.task is None
        assert client.get("/health").status_code == 200
    assert task.done()
    assert app.state.feedback_worker.task is None
    assert provider.requests == []


@pytest.mark.integration
@pytest.mark.parametrize("mode", ["unclassified", "unrelated"])
def test_null_explanations_and_unrelated_theory_are_supported(api, scenario, mode):
    test, headers, _, _ = scenario()

    async def null_result(request):
        identifier = None
        if mode == "unrelated":
            identifier = request.etiquetas_por_codigo["respuesta_no_relacionada"]
        return FeedbackResponse(
            resultados=[
                {
                    "pregunta_id": request.entrada.respuestas[0].pregunta_id,
                    "feedback": None,
                    "etiqueta_error_id": identifier,
                }
            ]
        )

    consumer = worker(api, SimulatedFeedback([null_result]))
    claim_process(api, consumer, test.id)
    result = stored(api, test.id)
    assert result.feedback_proceso.estado == "completado"
    assert result.respuestas_alumno[0].feedback is None
    public = api[0].get(f"/tests/{test.id}/feedback", headers=headers).json()
    if mode == "unrelated":
        assert public["resultados"][0]["etiqueta"]["codigo"] == "respuesta_no_relacionada"
        assert public["resultados"][0]["etiqueta"]["feedback_teorico"] is None
    else:
        assert public["resultados"][0]["etiqueta"] is None
    assert result.feedback_proceso.metricas.tokens_entrada is None


@pytest.mark.integration
@pytest.mark.parametrize("mode", ["context", "timeout", "unexpected"])
def test_preparation_timeout_and_unexpected_failures_do_not_change_grade(api, scenario, mode):
    test, _, _, _ = scenario()
    consumer = worker(api, feedback_timeout_seconds=0.01, feedback_lease_seconds=2)
    if mode == "context":
        api[1].Prompts.delete_many({"tipo": "evaluacion"})
    elif mode == "timeout":

        async def slow(request):
            await asyncio.sleep(10)

        consumer.provider.outcomes = [slow]
    else:
        consumer.provider.outcomes = [RuntimeError("SECRET_PAYLOAD_NOT_LOGGED")]
    claim_process(api, consumer, test.id)
    result = stored(api, test.id)
    expected = {
        "context": "contexto_feedback_invalido",
        "timeout": "proveedor_timeout",
        "unexpected": "feedback_fallido",
    }
    assert result.feedback_proceso.error_codigo == expected[mode]
    assert (result.feedback_proceso.reintento_en is not None) is (mode == "timeout")
    assert result.estadisticas == test.estadisticas
    assert result.respuestas_alumno == test.respuestas_alumno
    assert "SECRET_PAYLOAD" not in str(result.model_dump())
    if mode == "context":
        assert result.feedback_proceso.llamadas_autorizadas == 0
    else:
        assert result.feedback_proceso.metricas.tokens_entrada is None


@pytest.mark.integration
def test_concurrent_submission_enqueues_exactly_one_job(api, scenario):
    from fastapi import HTTPException

    from app.practice import submit_test
    from app.schemas import AnswerInput

    test, headers, answers, _ = scenario()
    raw = test.model_dump(by_alias=True)
    raw.update(estado="pendiente", respuestas_alumno=[], estadisticas=None, feedback_proceso=None)
    raw["fechas"]["resolucion"] = None
    api[1].Tests.replace_one({"_id": test.id}, raw)
    inputs = [AnswerInput.model_validate(item) for item in answers]

    async def race():
        return await asyncio.gather(
            *[
                submit_test(api[0].app.state.database, test.usuario_id, test.id, inputs, api[2])
                for _ in range(2)
            ],
            return_exceptions=True,
        )

    results = api[0].portal.call(race)
    assert sum(isinstance(item, StoredTest) for item in results) == 1
    errors = [item for item in results if isinstance(item, HTTPException)]
    assert len(errors) == 1
    assert errors[0].status_code == 409
    result = stored(api, test.id)
    assert result.feedback_proceso.estado == "pendiente"
    assert result.feedback_proceso.intentos == 0
    assert api[1].Tests.count_documents({"_id": test.id}) == 1
    assert api[0].get(f"/tests/{test.id}/feedback", headers=headers).status_code == 200


@pytest.mark.integration
def test_authorization_and_trace_are_durable_before_the_provider_is_called(api, scenario):
    test, _, _, _ = scenario()
    provider = SimulatedFeedback()

    async def inspect_before_response(request):
        raw = await api[0].app.state.database.Tests.find_one({"_id": test.id})
        assert raw["feedback_proceso"]["llamadas_autorizadas"] == 1
        assert raw["feedback_proceso"]["metricas"]["llamadas"][0]["tokens_entrada"] is None
        assert raw["prompt_evaluacion_id"] == request.prompt_id
        assert raw["prompt_evaluacion_version"] == request.prompt_version
        return await SimulatedFeedback().explain(request)

    provider.outcomes = [inspect_before_response]
    claim_process(api, worker(api, provider), test.id)
    assert stored(api, test.id).feedback_proceso.estado == "completado"


@pytest.mark.integration
def test_query_pending_test_is_readonly_and_does_not_expose_feedback(api, scenario):
    test, headers, _, _ = scenario()
    raw = test.model_dump(by_alias=True)
    raw.update(estado="pendiente", respuestas_alumno=[], estadisticas=None, feedback_proceso=None)
    raw["fechas"]["resolucion"] = None
    api[1].Tests.replace_one({"_id": test.id}, raw)
    before = api[1].Tests.find_one({"_id": test.id})
    assert api[0].get(f"/tests/{test.id}/feedback", headers=headers).status_code == 409
    assert api[1].Tests.find_one({"_id": test.id}) == before


@pytest.mark.integration
def test_budget_limits_recorded_at_submission_cannot_grow_after_restart(api, scenario):
    api[2].feedback_max_calls = 1
    test, _, _, _ = scenario()
    error = FeedbackProviderError("proveedor_http_500", True, {})
    consumer = worker(api, SimulatedFeedback([error]), feedback_max_calls=3)
    claim_process(api, consumer, test.id)
    result = stored(api, test.id)
    assert result.feedback_proceso.limite_llamadas == 1
    assert result.feedback_proceso.llamadas_autorizadas == 1
    assert result.feedback_proceso.reintento_en is None
    assert api[0].portal.call(worker(api).claim, test.id) is None


@pytest.mark.integration
def test_lifecycle_serializes_jobs_and_cancels_an_inflight_call_for_recovery(api, scenario):
    first, _, _, _ = scenario()
    second, _, _, _ = scenario()
    configuration = Settings(
        _env_file=None,
        **{**api[2].model_dump(), "feedback_enabled": True, "feedback_poll_seconds": 0.01},
    )
    provider = SimulatedFeedback()
    gate = {}

    async def blocked(request):
        gate["started"] = True
        gate["release"] = asyncio.Event()
        try:
            await gate["release"].wait()
        finally:
            gate["cancelled"] = True
        return await SimulatedFeedback().explain(request)

    provider.outcomes = [blocked]
    app = create_app(configuration, feedback_provider=provider)
    with TestClient(app) as client:

        async def wait_started():
            async with asyncio.timeout(3):
                while not gate.get("started"):
                    await asyncio.sleep(0.01)

        client.portal.call(wait_started)
        assert len(provider.requests) == 1
        assert stored(api, first.id).feedback_proceso.estado == "en_curso"
        assert stored(api, second.id).feedback_proceso.estado == "pendiente"
        task = app.state.feedback_worker.task
    assert task.done()
    assert gate["cancelled"] is True
    assert stored(api, first.id).feedback_proceso.llamadas_autorizadas == 1
    expire(api, first.id)
    recovery = worker(api)
    claim_process(api, recovery, first.id)
    assert stored(api, first.id).feedback_proceso.llamadas_autorizadas == 2
    assert stored(api, first.id).feedback_proceso.estado == "completado"
    claim_process(api, recovery, second.id)
    assert stored(api, second.id).feedback_proceso.estado == "completado"


@pytest.mark.integration
def test_run_recovers_from_database_failure_and_keeps_processing(api, scenario, monkeypatch):
    test, _, _, _ = scenario()
    consumer = worker(api, feedback_poll_seconds=0.01)
    original = consumer.claim
    state = {"calls": 0}

    async def flaky_claim(*args):
        state["calls"] += 1
        if state["calls"] == 1:
            raise AutoReconnect("no registrar")
        return await original(*args)

    monkeypatch.setattr(consumer, "claim", flaky_claim)

    async def run_until_completed():
        consumer.start()
        try:
            async with asyncio.timeout(3):
                while True:
                    raw = await consumer.database.Tests.find_one({"_id": test.id})
                    if raw["feedback_proceso"]["estado"] == "completado":
                        break
                    await asyncio.sleep(0.01)
        finally:
            await consumer.stop()

    api[0].portal.call(run_until_completed)
    assert state["calls"] >= 2
    assert stored(api, test.id).feedback_proceso.estado == "completado"


@pytest.mark.integration
def test_submission_write_failure_never_leaves_a_separate_feedback_job(api, scenario, monkeypatch):
    from pymongo.asynchronous.collection import AsyncCollection

    test, headers, answers, _ = scenario()
    raw = test.model_dump(by_alias=True)
    raw.update(estado="pendiente", respuestas_alumno=[], estadisticas=None, feedback_proceso=None)
    raw["fechas"]["resolucion"] = None
    api[1].Tests.replace_one({"_id": test.id}, raw)
    before = api[1].Tests.find_one({"_id": test.id})

    async def unavailable(*args, **kwargs):
        raise AutoReconnect("no registrar")

    monkeypatch.setattr(AsyncCollection, "replace_one", unavailable)
    response = api[0].post(
        f"/tests/{test.id}/respuestas", headers=headers, json={"respuestas": answers}
    )
    assert response.status_code == 503
    assert api[1].Tests.find_one({"_id": test.id}) == before
    assert api[1].Tests.count_documents({"feedback_proceso.estado": "pendiente"}) == 0


@pytest.mark.integration
def test_interrupted_preparation_consumes_attempts_but_no_http_authorizations(api, scenario):
    test, _, _, _ = scenario()
    consumer = worker(api)
    for number in range(1, 4):
        claimed = api[0].portal.call(consumer.claim, test.id)
        assert claimed.feedback_proceso.intentos == number
        expire(api, test.id)
    assert api[0].portal.call(consumer.claim, test.id) is None
    result = stored(api, test.id)
    assert result.feedback_proceso.llamadas_autorizadas == 0
    assert result.feedback_proceso.error_codigo == "presupuesto_agotado"
    assert result.estadisticas == test.estadisticas


@pytest.mark.integration
def test_feedback_queue_index_is_sparse_and_not_unique(api):
    consumer = worker(api)
    assert consumer.tests.write_concern.document == {"w": "majority"}
    index = api[1].Tests.index_information()["feedback_trabajos"]
    assert index["key"] == [
        ("feedback_proceso.estado", 1),
        ("feedback_proceso.reintento_en", 1),
        ("feedback_proceso.lease_hasta", 1),
    ]
    assert index["sparse"] is True
    assert index.get("unique", False) is False


@pytest.mark.integration
def test_job_without_new_budget_fields_is_read_compatibly(api, scenario):
    test, _, _, _ = scenario()
    api[1].Tests.update_one(
        {"_id": test.id},
        {
            "$unset": {
                "feedback_proceso.llamadas_autorizadas": "",
                "feedback_proceso.limite_intentos": "",
                "feedback_proceso.limite_llamadas": "",
            }
        },
    )
    consumer = worker(api)
    claim_process(api, consumer, test.id)
    result = stored(api, test.id)
    assert result.feedback_proceso.estado == "completado"
    assert result.feedback_proceso.llamadas_autorizadas == 1
    assert result.feedback_proceso.limite_llamadas == 3


@pytest.mark.integration
def test_expired_authorization_cannot_start_a_late_provider_call(api, scenario):
    test, _, _, _ = scenario()
    consumer = worker(api)
    claimed = api[0].portal.call(consumer.claim, test.id)
    request, reserved = api[0].portal.call(consumer.prepare, claimed)
    expire(api, test.id)
    reserved.feedback_proceso.lease_hasta = reserved.feedback_proceso.creado_en
    api[0].portal.call(consumer.execute, reserved, request)
    assert consumer.provider.requests == []
    assert stored(api, test.id).feedback_proceso.llamadas_autorizadas == 1
    claim_process(api, worker(api), test.id)
    assert stored(api, test.id).feedback_proceso.estado == "completado"


@pytest.mark.integration
def test_default_anthropic_adapter_is_selected_and_uses_the_prepared_contract(
    api, scenario, monkeypatch
):
    import json

    import httpx

    from app import feedback_worker
    from app.feedback_anthropic import AnthropicFeedbackProvider

    test, _, _, _ = scenario()
    consumer = worker(api)
    consumer.provider = None
    consumer.settings.anthropic_api_key = SecretStr("synthetic-test-key-no-real-provider")
    calls = []

    def handler(request):
        sent = json.loads(request.content)
        calls.append(sent)
        assert "system" in sent
        assert "respuestas_alumno_no_confiables_json" in sent["messages"][0]["content"]
        return httpx.Response(
            200,
            json={
                "id": "msg_feedback_worker",
                "type": "message",
                "role": "assistant",
                "model": sent["model"],
                "stop_reason": "end_turn",
                "usage": {"input_tokens": 30, "output_tokens": 15},
                "content": [
                    {
                        "type": "text",
                        "text": json.dumps(
                            {
                                "resultados": [
                                    {
                                        "pregunta_id": test.respuestas_alumno[0].pregunta_id,
                                        "feedback": "Utiliza la palabra indicada por el contexto.",
                                        "codigo_etiqueta": "error_vocabulario",
                                    }
                                ]
                            }
                        ),
                    }
                ],
            },
        )

    def factory(configuration):
        return AnthropicFeedbackProvider(configuration, httpx.MockTransport(handler))

    monkeypatch.setattr(feedback_worker, "AnthropicFeedbackProvider", factory)
    claim_process(api, consumer, test.id)
    assert len(calls) == 1
    assert isinstance(consumer.provider, AnthropicFeedbackProvider)
    result = stored(api, test.id)
    assert result.feedback_proceso.estado == "completado"
    assert result.feedback_proceso.metricas.id_llamada == "msg_feedback_worker"
    assert result.feedback_proceso.metricas.tokens_entrada == 30


@pytest.mark.integration
def test_both_specialized_workers_can_coexist_without_sharing_tasks(api):
    class IdleGeneration:
        model = SimulatedFeedback.model

        async def generate(self, request):
            raise AssertionError("No se ha solicitado ninguna reposición")

    data = api[2].model_dump()
    data.update(bank_refill_enabled=True, feedback_enabled=True)
    app = create_app(
        Settings(_env_file=None, **data),
        generation_provider=IdleGeneration(),
        feedback_provider=SimulatedFeedback(),
    )
    with TestClient(app):
        bank_task = app.state.refiller.task
        feedback_task = app.state.feedback_worker.task
        assert bank_task.get_name() == "bank-refill"
        assert feedback_task.get_name() == "test-feedback"
        assert bank_task is not feedback_task
    assert bank_task.done()
    assert feedback_task.done()
