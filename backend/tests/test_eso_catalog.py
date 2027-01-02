import copy
import json
from functools import partial
from pathlib import Path
from types import SimpleNamespace

import pytest
from bson import ObjectId
from pydantic import ValidationError

from app.academic_content import ESO_TOPICS
from app.bank_contracts import BankMetadataDocument, ContentKey, modality_distribution
from app.content import load_educational_sheet
from app.error_labels import applicable_error_labels
from app.feedback import prepare_feedback_request
from app.generation import (
    GenerationBatch,
    GenerationResponse,
    collect_generation_batch,
    modality_counts,
    prepare_generation_context,
    sentence_key,
)
from app.models import AIModel, BlankQuestion, SubjectDocument
from app.models import TestDocument as StoredTest
from app.practice import grade
from app.prompts import GenerationParameters, validate_generated_question
from app.replenishment import BankRefiller
from app.schemas import AnswerInput
from scripts.activate_generation_prompt import activate
from scripts.data_snapshot import snapshot
from scripts.populate_eso import (
    SESSION_MODEL,
    BudgetedProvider,
    PopulationBudget,
    apply_catalog,
    audit,
    catalog_plan,
    generate_candidates,
    publish_candidates,
    require_idle,
)

EXAMPLES = json.loads((Path(__file__).parent / "eso_examples.json").read_text(encoding="utf-8"))
NEW_TOPICS = [t for t in ESO_TOPICS if t["codigo"] != "present-simple"]


def params(config, quantity=30):
    return GenerationParameters(
        codigo_tema=config["codigo"],
        tema=config["nombre"],
        nivel_mcer=config["mcer"],
        cantidad=quantity,
        ficha_version=config["ficha_version"],
        distribucion=modality_distribution(quantity, config["codigo"], config["mcer"]),
    )


@pytest.mark.parametrize("config", NEW_TOPICS, ids=lambda c: c["codigo"])
def test_sheets_contracts_and_deterministic_correction(config):
    sheet = load_educational_sheet(
        ContentKey(
            codigo_tema=config["codigo"], nivel_mcer=config["mcer"], version=config["ficha_version"]
        )
    )
    assert config["nombre"] in sheet.contenido
    assert "## Ejemplos revisados" in sheet.contenido
    for raw in EXAMPLES[config["codigo"]]:
        question = validate_generated_question(raw, params(config))
        blank = BlankQuestion(
            pregunta_id="q1",
            formato="fill_blanks",
            enunciado=question.enunciado,
            solucion=question.solucion,
        )
        for accepted in question.solucion.respuestas_aceptadas:
            answer = AnswerInput(pregunta_id="q1", respuesta_dada="  " + accepted.upper() + " ")
            assert grade([blank], [answer])[0].es_correcta is True
        for distractor in question.distractores:
            answer = AnswerInput(pregunta_id="q1", respuesta_dada=distractor)
            assert grade([blank], [answer])[0].es_correcta is False


@pytest.mark.parametrize("config", ESO_TOPICS, ids=lambda c: c["codigo"])
def test_each_policy_rounding_and_zero_quotas(config):
    for quantity in (1, 5, 10, 30, 50):
        distribution = modality_distribution(quantity, config["codigo"], config["mcer"])
        assert sum(distribution.values()) == quantity
        for mode, weight in zip(distribution, config["cuotas"], strict=True):
            if weight == 0:
                assert distribution[mode] == 0


@pytest.mark.parametrize(
    "bad", ["auxiliary", "contraction", "label", "case", "punctuation", "hint"]
)
def test_new_contract_rejects_bad_structures(bad):
    config = next(t for t in NEW_TOPICS if t["codigo"] == "present-continuous")
    raw = copy.deepcopy(EXAMPLES[config["codigo"]][1])
    if bad == "auxiliary":
        raw["respuesta_principal"] = "doesn't run"
        raw["solucion"]["respuestas_aceptadas"] = ["doesn't run", "does not run"]
    elif bad == "contraction":
        raw["solucion"]["respuestas_aceptadas"].pop()
    elif bad == "label":
        raw["enunciado"] += " (negative)"
    elif bad == "case":
        raw["solucion"]["sensible_mayusculas"] = True
    elif bad == "punctuation":
        raw["enunciado"] += "?"
    else:
        raw["enunciado"] = "The twins ___ right now."
    parameters = params(config)
    with pytest.raises(ValidationError):
        validate_generated_question(raw, parameters)


def test_interrogative_cannot_hide_subject_and_verb_inside_a_hint():
    config = next(t for t in NEW_TOPICS if t["codigo"] == "future-will-going-to")
    raw = copy.deepcopy(EXAMPLES[config["codigo"]][2])
    raw["enunciado"] = "___ (you / visit; use going to) the zoo tomorrow?"
    parameters = params(config)
    with pytest.raises(ValidationError, match="fuera de pistas"):
        validate_generated_question(raw, parameters)


@pytest.fixture
def eso(api):
    client, database, _ = api
    client.portal.call(activate, client.app.state.database, 4)
    client.portal.call(apply_catalog, client.app.state.database)
    return api


def test_additive_idempotent_catalog_and_contextual_labels(eso):
    client, database, settings = eso
    before = snapshot(settings)
    client.portal.call(apply_catalog, client.app.state.database)
    assert snapshot(settings) == before
    subject = SubjectDocument.model_validate(database.Asignaturas.find_one())
    assert len(subject.niveles) == 4
    assert [len(level.temas) for level in subject.niveles] == [4, 4, 3, 4]
    assert database.Bancos.count_documents({}) == 15
    assert database.EtiquetasError.count_documents({}) == 46
    assert database.Prompts.count_documents({"tipo": "generacion", "activo": True}) == 1
    assert database.Prompts.find_one({"tipo": "generacion", "activo": True})["version"] == 5
    assert database.Prompts.find_one({"tipo": "evaluacion", "activo": True})["version"] == 1
    for config in ESO_TOPICS:
        bank = database.Bancos.find_one({"codigo_tema": config["codigo"]})
        level = next(
            item
            for item in subject.niveles
            if any(t.tema_id == bank["tema_id"] for t in item.temas)
        )
        labels = client.portal.call(
            applicable_error_labels,
            client.app.state.database,
            subject,
            level.nivel_id,
            bank["tema_id"],
        )
        codes = {label.codigo for label in labels if label.ambito == "especifico"}
        assert codes == set(config["etiquetas"])
    assert len(client.get("/asignaturas").json()[0]["niveles"]) == 4


def test_plan_is_read_only_and_rejects_conflicting_existing_catalog(api):
    client, database, settings = api
    client.portal.call(activate, client.app.state.database, 4)
    before = snapshot(settings)
    client.portal.call(catalog_plan, client.app.state.database)
    assert snapshot(settings) == before
    database.Asignaturas.update_one({}, {"$set": {"niveles.0.temas.0.nivel_mcer_objetivo": "A2"}})
    with pytest.raises(ValueError, match="curso o MCER"):
        client.portal.call(apply_catalog, client.app.state.database)


class ExampleProvider:
    model = AIModel(proveedor="anthropic", modelo=SESSION_MODEL)

    def __init__(self, invalid=False):
        self.requests = []
        self.invalid = invalid

    async def generate(self, request):
        self.requests.append(request)
        templates = EXAMPLES[request.parameters.codigo_tema]
        questions = []
        for mode, count in request.parameters.distribucion.items():
            template = next((q for q in templates if q["modalidad"] == mode), None)
            for index in range(count):
                question = copy.deepcopy(template)
                text = question["enunciado"]
                question["enunciado"] = (
                    text[:-1] + f" (sample {len(self.requests)}-{index})" + text[-1]
                )
                questions.append(question)
        if self.invalid:
            questions[0]["distractores"] = ["x", "x"]
        return GenerationResponse(
            payload={"preguntas": questions},
            tokens_entrada=100,
            tokens_salida=200,
            id_llamada=f"fake_{len(self.requests)}",
        )


@pytest.mark.parametrize("code", [t["codigo"] for t in NEW_TOPICS])
def test_simulated_rounds_atomic_publication_and_idempotence(eso, tmp_path, code):
    client, database, settings = eso
    provider = ExampleProvider()
    bank = BankMetadataDocument.model_validate(database.Bancos.find_one({"codigo_tema": code}))
    before = snapshot(settings)
    result = client.portal.call(
        generate_candidates, client.app.state.database, bank, settings, tmp_path, provider
    )
    assert result["validas"] == 30
    assert result["completo"] is True
    assert snapshot(settings) == before
    published = client.portal.call(
        publish_candidates, client.app.state.database, settings, tmp_path, code
    )
    assert published["nuevas"] == 30
    rows = list(database.BancoEjercicios.find({"banco_id": bank.id}).sort("secuencia", 1))
    assert [q["secuencia"] for q in rows] == list(range(1, 31))
    assert database.Bancos.find_one({"_id": bank.id})["reposicion"]["estado"] == "completada"
    again = client.portal.call(
        publish_candidates, client.app.state.database, settings, tmp_path, code
    )
    assert again["estado"] == "ya_publicado"
    assert len(provider.requests) == 1
    client.portal.call(audit, client.app.state.database)
    subject = database.Asignaturas.find_one()
    level = next(
        item
        for item in subject["niveles"]
        if any(t["tema_id"] == bank.tema_id for t in item["temas"])
    )
    registration = {
        "email": "isolated@example.com",
        "nombre": "Prueba aislada",
        "password": "Correcta de prueba 123",
        "asignatura_id": str(subject["_id"]),
        "nivel_id": str(level["nivel_id"]),
    }
    assert client.post("/auth/register", json=registration).status_code == 201
    login = client.post("/auth/login", json={k: registration[k] for k in ("email", "password")})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    response = client.post("/tests", json={"tema_id": str(bank.tema_id)}, headers=headers)
    assert response.status_code == 201
    test_id = response.json()["id"]
    stored = database.Tests.find_one({"_id": ObjectId(test_id)})
    answers = [
        {
            "pregunta_id": q["pregunta_id"],
            "respuesta_dada": q["solucion"]["respuestas_aceptadas"][0],
        }
        for q in stored["preguntas_generadas"]
    ]
    answers[0]["respuesta_dada"] = "wrong"
    corrected = client.post(
        f"/tests/{test_id}/respuestas", json={"respuestas": answers}, headers=headers
    )
    assert corrected.status_code == 200
    assert corrected.json()["puntuacion"] == 9
    completed = StoredTest.model_validate(database.Tests.find_one({"_id": ObjectId(test_id)}))
    request = client.portal.call(prepare_feedback_request, client.app.state.database, completed)
    assert len(request.entrada.respuestas) == 1
    expected = next(t["etiquetas"] for t in NEW_TOPICS if t["codigo"] == code)
    assert set(expected) <= set(request.etiquetas_por_codigo)
    assert "respuesta_vacia" not in request.etiquetas_por_codigo


def test_review_resume_preserves_candidates_excludes_rejections_and_keeps_budget(eso, tmp_path):
    client, database, settings = eso
    bank = BankMetadataDocument.model_validate(
        database.Bancos.find_one({"codigo_tema": "present-continuous"})
    )
    provider = ExampleProvider()
    client.portal.call(
        generate_candidates, client.app.state.database, bank, settings, tmp_path, provider
    )
    result = client.portal.call(
        generate_candidates,
        client.app.state.database,
        bank,
        settings,
        tmp_path,
        provider,
        True,
        [0, 21],
    )
    assert result["completo"] is True
    assert provider.requests[1].parameters.cantidad == 2
    assert provider.requests[1].parameters.distribucion == {
        "afirmativa": 1,
        "negativa": 1,
        "interrogativa": 0,
    }
    assert "sample 1-0" in provider.requests[1].prompt
    evidence = json.loads((tmp_path / "present-continuous.candidatas.json").read_text())
    assert len(evidence["rechazos_revision"]) == 2
    assert evidence["metricas"]["preguntas_recibidas"] == 32
    assert evidence["metricas"]["rondas_consumidas"] == 2
    assert len(PopulationBudget(tmp_path / "consumo.json").data["llamadas"]) == 2
    assert database.BancoEjercicios.count_documents({"banco_id": bank.id}) == 0


def test_recovery_rounds_keep_quotas_and_incomplete_never_publishes(eso, tmp_path):
    client, database, settings = eso
    provider = ExampleProvider(invalid=True)
    bank = BankMetadataDocument.model_validate(
        database.Bancos.find_one({"codigo_tema": "past-continuous"})
    )
    result = client.portal.call(
        generate_candidates, client.app.state.database, bank, settings, tmp_path, provider
    )
    assert result["completo"] is False
    assert len(provider.requests) == 3
    assert [r.parameters.cantidad for r in provider.requests] == [30, 1, 1]
    assert provider.requests[1].parameters.distribucion == {
        "afirmativa": 1,
        "negativa": 0,
        "interrogativa": 0,
    }
    assert database.BancoEjercicios.count_documents({"banco_id": bank.id}) == 0
    with pytest.raises(ValueError, match="incompletas"):
        client.portal.call(
            publish_candidates, client.app.state.database, settings, tmp_path, bank.codigo_tema
        )


def test_new_banks_use_real_worker_and_reserve_independently(eso, registration):
    client, database, settings = eso
    assert client.post("/auth/register", json=registration).status_code == 201
    login = client.post("/auth/login", json={k: registration[k] for k in ("email", "password")})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    banks = [
        database.Bancos.find_one({"codigo_tema": code})
        for code in ("present-continuous", "there-is-there-are")
    ]
    provider = ExampleProvider()
    worker = BankRefiller(client.app.state.database, settings, provider)
    for bank in banks:
        client.portal.call(worker.request, bank["_id"], 0)
        claimed = client.portal.call(worker.claim, bank["_id"])
        client.portal.call(worker.process, claimed)
        assert database.Bancos.find_one({"_id": bank["_id"]})["publicado_hasta"] == 30
    assert len(provider.requests) == 2
    assert database.Progreso.count_documents({}) == 0
    for bank in banks:
        response = client.post("/tests", json={"tema_id": str(bank["tema_id"])}, headers=headers)
        assert response.status_code == 201
        progress = database.Progreso.find_one({"banco_id": bank["_id"]})
        assert progress["ultima_secuencia_reservada"] == 10
        duplicate = client.post("/tests", json={"tema_id": str(bank["tema_id"])}, headers=headers)
        assert duplicate.status_code == 409
    assert database.Progreso.count_documents({}) == 2
    other_course = database.Bancos.find_one({"codigo_tema": "past-simple"})
    forbidden = client.post(
        "/tests", json={"tema_id": str(other_course["tema_id"])}, headers=headers
    )
    assert forbidden.status_code == 422
    assert database.Progreso.count_documents({}) == 2


def test_pedagogical_block_prevents_publication_even_when_contract_is_complete(eso, tmp_path):
    client, database, settings = eso
    code = "present-continuous"
    bank = BankMetadataDocument.model_validate(database.Bancos.find_one({"codigo_tema": code}))
    provider = ExampleProvider()
    client.portal.call(
        generate_candidates, client.app.state.database, bank, settings, tmp_path, provider
    )
    path = tmp_path / f"{code}.candidatas.json"
    evidence = json.loads(path.read_text())
    assert evidence["completo"] is True
    evidence["bloqueo_revision"] = "Una alternativa válida figura como distractor"
    path.write_text(json.dumps(evidence))
    with pytest.raises(ValueError, match="revisión pedagógica"):
        client.portal.call(publish_candidates, client.app.state.database, settings, tmp_path, code)
    assert database.BancoEjercicios.count_documents({"banco_id": bank.id}) == 0
    assert database.Bancos.find_one({"_id": bank.id})["reposicion"] is None


def test_busy_workers_prevent_population(eso):
    client, database, _ = eso
    database.Tests.insert_one({"feedback_proceso": {"estado": "pendiente"}})
    with pytest.raises(ValueError, match="tareas activas"):
        client.portal.call(require_idle, client.app.state.database)


def test_budget_persistent_call_limit_cost_and_unknown_consumption(tmp_path):
    path = tmp_path / "consumo.json"
    request = SimpleNamespace(prompt="trusted prompt", output_schema={}, ronda=1)
    budget = PopulationBudget(path)
    for _ in range(3):
        call = budget.reserve("past-simple", request, 4096)
        budget.finish(
            call, response=GenerationResponse(payload={}, tokens_entrada=100, tokens_salida=200)
        )
    resumed = PopulationBudget(path)
    with pytest.raises(ValueError, match="Cupo"):
        resumed.reserve("past-simple", request, 4096)
    call = resumed.reserve("past-continuous", request, 4096)
    reserved = call["coste_contabilizado_usd"]
    resumed.finish(call, error=RuntimeError("no metrics"))
    assert call["tokens_entrada"] is None
    assert call["coste_contabilizado_usd"] == reserved
    with pytest.raises(ValueError, match="Cupo"):
        PopulationBudget(path).reserve("future-will-going-to", request, 4096)


def test_budget_rejects_cost_and_other_models(tmp_path):
    budget = PopulationBudget(tmp_path / "consumo.json")
    request = SimpleNamespace(prompt="x" * 2_000_000, output_schema={}, ronda=1)
    with pytest.raises(ValueError, match="2 EUR"):
        budget.reserve("past-simple", request, 4096)
    provider = SimpleNamespace(model=AIModel(proveedor="simulado", modelo="other"))
    with pytest.raises(ValueError, match="Proveedor/modelo"):
        BudgetedProvider(provider, budget, "past-simple", 4096)


class ThreeRoundProvider(ExampleProvider):
    async def generate(self, request):
        response = await super().generate(request)
        questions = response.payload["preguntas"]
        missing = {1: 2, 2: 1}.get(len(self.requests), 0)
        return response.model_copy(
            update={"payload": {"preguntas": questions[:-missing] if missing else questions}}
        )


def test_blocked_reported_batch_survives_resume_with_exhausted_budget(eso, tmp_path):
    client, database, settings = eso
    code = "reported-speech"
    bank = BankMetadataDocument.model_validate(database.Bancos.find_one({"codigo_tema": code}))
    provider = ThreeRoundProvider()
    client.portal.call(
        generate_candidates, client.app.state.database, bank, settings, tmp_path, provider
    )
    path = tmp_path / f"{code}.candidatas.json"
    before = json.loads(path.read_text(encoding="utf-8"))
    assert len(before["preguntas"]) == 30
    assert before["metricas"]["rondas_consumidas"] == 3
    before["bloqueo_revision"] = "Una alternativa válida sigue apareciendo como distractor"
    path.write_text(json.dumps(before), encoding="utf-8")
    budget_before = (tmp_path / "consumo.json").read_bytes()
    database_before = snapshot(settings)

    result = client.portal.call(
        generate_candidates, client.app.state.database, bank, settings, tmp_path, provider, True
    )
    after = json.loads(path.read_text(encoding="utf-8"))
    assert result["completo"] is True  # Estructura completa no implica aprobación pedagógica.
    assert result["bloqueo_revision"] == before["bloqueo_revision"]
    assert after["bloqueo_revision"] == before["bloqueo_revision"]
    assert after["preguntas"] == before["preguntas"]
    assert after["rondas"] == before["rondas"]
    for name in ("tokens_entrada", "tokens_salida", "rondas_consumidas", "preguntas_recibidas"):
        assert after["metricas"][name] == before["metricas"][name]
    assert len(provider.requests) == 3
    assert (tmp_path / "consumo.json").read_bytes() == budget_before
    with pytest.raises(ValueError, match="revisión pedagógica"):
        client.portal.call(publish_candidates, client.app.state.database, settings, tmp_path, code)
    assert snapshot(settings) == database_before


class RepeatedExcludedProvider(ExampleProvider):
    def __init__(self):
        super().__init__()
        self.repeated = copy.deepcopy(EXAMPLES["present-continuous"][0])
        self.repeated["enunciado"] = (
            "  " + self.repeated["enunciado"].upper().replace(" ", "  ") + "  "
        )

    async def generate(self, request):
        response = await super().generate(request)
        if len(self.requests) == 1:
            response.payload["preguntas"][0] = copy.deepcopy(self.repeated)
        return response


@pytest.mark.parametrize("exclude", [False, True])
def test_collector_enforces_review_exclusions_and_keeps_remaining_quotas(eso, exclude):
    client, database, settings = eso
    bank = BankMetadataDocument.model_validate(
        database.Bancos.find_one({"codigo_tema": "present-continuous"})
    )
    provider = RepeatedExcludedProvider()
    excluded = EXAMPLES["present-continuous"][0]["enunciado"]
    before = snapshot(settings)
    collect = partial(
        collect_generation_batch, max_rounds=2, extra_exclusions=[excluded] if exclude else ()
    )
    batch = client.portal.call(collect, client.app.state.database, bank, provider, 5, ObjectId())
    assert batch.complete is True
    assert modality_counts(batch.questions) == modality_distribution(5, "present-continuous", "A1")
    assert (
        sentence_key(excluded) in {sentence_key(q.enunciado) for q in batch.questions}
    ) is not exclude
    assert len(provider.requests) == (2 if exclude else 1)
    assert batch.duplicate_count == (1 if exclude else 0)
    if exclude:
        assert excluded in provider.requests[0].prompt
        assert [r.parameters.cantidad for r in provider.requests] == [5, 1]
        assert provider.requests[1].parameters.distribucion == {
            "afirmativa": 1,
            "negativa": 0,
            "interrogativa": 0,
        }
    assert snapshot(settings) == before


def test_review_exclusions_remove_only_excluded_progress_candidates(eso):
    client, database, _ = eso
    bank = BankMetadataDocument.model_validate(
        database.Bancos.find_one({"codigo_tema": "present-continuous"})
    )
    config = next(t for t in NEW_TOPICS if t["codigo"] == bank.codigo_tema)
    raw = copy.deepcopy(EXAMPLES[bank.codigo_tema][0])
    rejected = validate_generated_question(raw, params(config, 5))
    raw["enunciado"] = raw["enunciado"].replace("Lena", "Ava")
    retained = validate_generated_question(raw, params(config, 5))
    generation_id = ObjectId()
    _, _, trace = client.portal.call(
        prepare_generation_context,
        client.app.state.database,
        bank,
        ExampleProvider.model,
        5,
        generation_id,
    )
    progress = GenerationBatch(
        5, distribution=params(config, 5).distribucion, trace=trace, questions=[rejected, retained]
    )
    provider = RepeatedExcludedProvider()
    collect = partial(
        collect_generation_batch,
        max_rounds=2,
        progress=progress,
        extra_exclusions=(rejected.enunciado,),
    )
    batch = client.portal.call(collect, client.app.state.database, bank, provider, 5, generation_id)
    assert batch.complete is True
    assert batch.questions[0] == retained
    assert all(
        sentence_key(q.enunciado) != sentence_key(rejected.enunciado) for q in batch.questions
    )
    assert [r.parameters.cantidad for r in provider.requests] == [4, 1]
    assert modality_counts(batch.questions) == params(config, 5).distribucion


class UnexpectedCallProvider:
    model = AIModel(proveedor="simulado", modelo="forbidden-call")

    def __init__(self):
        self.requests = []

    async def generate(self, request):
        self.requests.append(request)
        raise AssertionError("El contexto incompatible no debe alcanzar al proveedor")


@pytest.mark.parametrize("code", ["present-continuous", "first-conditional", "reported-speech"])
@pytest.mark.parametrize("version", [1, 2, 3, 4])
def test_new_topics_reject_all_legacy_prompts_before_provider_call(eso, code, version):
    client, database, settings = eso
    client.portal.call(activate, client.app.state.database, version)
    bank = BankMetadataDocument.model_validate(database.Bancos.find_one({"codigo_tema": code}))
    provider = UnexpectedCallProvider()
    before = snapshot(settings)
    with pytest.raises(ValueError, match="contextual v5"):
        client.portal.call(
            collect_generation_batch, client.app.state.database, bank, provider, 5, ObjectId()
        )
    assert provider.requests == []
    assert snapshot(settings) == before


@pytest.mark.parametrize("version", [1, 2, 3, 4])
def test_present_simple_keeps_supported_legacy_prompt_contexts(eso, version):
    client, database, _ = eso
    client.portal.call(activate, client.app.state.database, version)
    bank = BankMetadataDocument.model_validate(
        database.Bancos.find_one({"codigo_tema": "present-simple"})
    )
    parameters, _, trace = client.portal.call(
        prepare_generation_context,
        client.app.state.database,
        bank,
        UnexpectedCallProvider.model,
        5,
        ObjectId(),
    )
    assert trace.prompt_version == version
    if version < 4:
        assert parameters.distribucion is None
    else:
        assert parameters.distribucion == modality_distribution(5, "present-simple", "A1")


@pytest.mark.parametrize("config", ESO_TOPICS, ids=lambda c: c["codigo"])
def test_v5_context_is_compatible_with_all_fifteen_topics(eso, config):
    client, database, _ = eso
    bank = BankMetadataDocument.model_validate(
        database.Bancos.find_one({"codigo_tema": config["codigo"]})
    )
    parameters, text, trace = client.portal.call(
        prepare_generation_context,
        client.app.state.database,
        bank,
        UnexpectedCallProvider.model,
        5,
        ObjectId(),
    )
    assert trace.prompt_version == 5
    assert trace.ficha == bank.ficha
    assert parameters.distribucion == modality_distribution(5, config["codigo"], config["mcer"])
    assert parameters.tema == config["nombre"]
    assert "{idioma_objetivo}" not in text
