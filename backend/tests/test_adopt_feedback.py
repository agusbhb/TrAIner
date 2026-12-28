"""Adopción aditiva y concurrencia de los dos workers, solo en MongoDB de pruebas."""

import asyncio

import pytest
from bson import ObjectId
from demo_refill_app import DemoProvider
from fastapi.testclient import TestClient
from test_feedback_worker import SimulatedFeedback
from test_replenishment import wait_for

from app.bank_contracts import BankQuestionDocument, modality_counts
from app.config import Settings
from app.main import create_app
from app.seed import initial_feedback_prompt
from scripts.activate_generation_prompt import activate
from scripts.adopt_feedback import adopt

pytestmark = pytest.mark.integration


def snapshot(database):
    return {
        name: {
            "documentos": list(database[name].find().sort("_id", 1)),
            "indices": database[name].index_information(),
        }
        for name in sorted(database.list_collection_names())
    }


@pytest.fixture
def previous_schema(api):
    client, db, _ = api
    db.EtiquetasError.drop()
    db.Asignaturas.update_one({}, {"$unset": {"niveles.0.temas.0.etiquetas_error_ids": ""}})
    db.Prompts.delete_one({"_id": initial_feedback_prompt().id})
    return client, db


def test_dry_run_and_repeated_adoption_preserve_existing_data(previous_schema):
    client, db = previous_schema
    before = snapshot(db)
    database = client.app.state.database
    assert client.portal.call(adopt, database)["aplicado"] is False
    assert snapshot(db) == before
    client.portal.call(lambda: adopt(database, apply=True))
    after = snapshot(db)
    client.portal.call(lambda: adopt(database, apply=True))
    assert snapshot(db) == after
    assert db.EtiquetasError.count_documents({}) == 10
    assert len(db.Asignaturas.find_one()["niveles"][0]["temas"][0]["etiquetas_error_ids"]) == 6
    assert db.Prompts.find_one({"_id": initial_feedback_prompt().id})["activo"] is True
    assert db.EtiquetasError.index_information()["codigo_unique"]["unique"] is True
    assert db.Tests.index_information()["feedback_trabajos"]["sparse"] is True
    for name in ("Usuarios", "Bancos", "BancoEjercicios", "Tests", "Progreso"):
        assert after[name]["documentos"] == before[name]["documentos"]
    for name, old in before.items():
        for index, definition in old["indices"].items():
            assert after[name]["indices"][index] == definition


@pytest.mark.parametrize("change", ["label", "prompt", "trial"])
def test_preflight_refuses_pedagogical_changes_or_trial_collections(api, change):
    client, db, _ = api
    if change == "label":
        db.EtiquetasError.update_one({}, {"$set": {"descripcion": "Criterio distinto"}})
    elif change == "prompt":
        db.Prompts.update_one(
            {"_id": initial_feedback_prompt().id}, {"$set": {"contenido_prompt": "Otro texto"}}
        )
    else:
        db.ControlEnsayoFeedback.insert_one({"_id": "no_importar"})
    before = snapshot(db)
    operation = adopt(client.app.state.database, apply=True)
    with pytest.raises(ValueError):
        client.portal.call(lambda: operation)
    assert snapshot(db) == before


def test_activation_changes_only_evaluation_and_keeps_generation(api):
    client, db, _ = api
    before = list(db.Prompts.find({"tipo": "generacion"}))
    db.Prompts.update_many({"tipo": "evaluacion"}, {"$set": {"activo": True}})
    client.portal.call(lambda: adopt(client.app.state.database, apply=True))
    active = list(db.Prompts.find({"tipo": "evaluacion", "activo": True}))
    assert len(active) == 1
    assert active[0]["_id"] == initial_feedback_prompt().id
    assert list(db.Prompts.find({"tipo": "generacion"})) == before


def test_nonempty_legacy_feedback_is_rejected_without_losing_history(api, registration):
    client, db, _ = api
    assert client.post("/auth/register", json=registration).status_code == 201
    credentials = {k: registration[k] for k in ("email", "password")}
    token = client.post("/auth/login", json=credentials).json()["access_token"]
    topic = db.Bancos.find_one()["tema_id"]
    created = client.post(
        "/tests", json={"tema_id": str(topic)}, headers={"Authorization": "Bearer " + token}
    )
    assert created.status_code == 201
    db.Tests.update_one({}, {"$set": {"feedback_ia": "Contenido histórico que debe conservarse"}})
    before = snapshot(db)
    operation = adopt(client.app.state.database, apply=True)
    with pytest.raises(ValueError):
        client.portal.call(lambda: operation)
    assert snapshot(db) == before


def test_workers_publish_concurrently_without_altering_cursors_or_snapshots(
    api, registration, publish_bank
):
    client, db, initial = api
    publish_bank(30)
    client.portal.call(activate, client.app.state.database, 4)

    class HeldFeedback(SimulatedFeedback):
        started = False

        async def explain(self, request):
            self.started = True
            await self.gate.wait()
            return await super().explain(request)

    generation = DemoProvider()
    generation.gate = asyncio.Event()
    feedback = HeldFeedback()
    feedback.gate = asyncio.Event()
    settings = Settings(
        _env_file=None,
        **{
            **initial.model_dump(),
            "bank_refill_enabled": True,
            "feedback_enabled": True,
            "bank_refill_poll_seconds": 0.01,
            "feedback_poll_seconds": 0.01,
        },
    )
    app = create_app(settings, generation, feedback)
    with TestClient(app) as running:
        bank_task = app.state.refiller.task
        feedback_task = app.state.feedback_worker.task
        assert running.post("/auth/register", json=registration).status_code == 201
        credentials = {k: registration[k] for k in ("email", "password")}
        token = running.post("/auth/login", json=credentials).json()["access_token"]
        headers = {"Authorization": "Bearer " + token}
        result = running.post(
            "/tests", json={"tema_id": str(db.Bancos.find_one()["tema_id"])}, headers=headers
        )
        assert result.status_code == 201
        test_id = ObjectId(result.json()["id"])
        raw = db.Tests.find_one({"_id": test_id})
        progress = list(db.Progreso.find())
        answers = [
            {
                "pregunta_id": question["pregunta_id"],
                "respuesta_dada": "wrong"
                if index == 0
                else question["solucion"]["respuestas_aceptadas"][0],
            }
            for index, question in enumerate(raw["preguntas_generadas"])
        ]
        submitted = running.post(
            f"/tests/{test_id}/respuestas", json={"respuestas": answers}, headers=headers
        )
        assert submitted.status_code == 200
        wait_for(lambda: feedback.started and len(generation.requests) == 1)
        assert db.Bancos.find_one()["reposicion"]["estado"] == "en_curso"
        assert db.Tests.find_one({"_id": test_id})["feedback_proceso"]["estado"] == "en_curso"
        running.portal.call(generation.gate.set)
        running.portal.call(feedback.gate.set)
        wait_for(lambda: db.Bancos.find_one()["reposicion"]["estado"] == "completada")
        wait_for(
            lambda: (
                db.Tests.find_one({"_id": test_id})["feedback_proceso"]["estado"] == "completado"
            )
        )
        assert len(generation.requests) == 1
        assert len(feedback.requests) == 1
        assert db.BancoEjercicios.count_documents({}) == 60
        new = list(db.BancoEjercicios.find({"secuencia": {"$gt": 30}}).sort("secuencia", 1))
        assert [q["secuencia"] for q in new] == list(range(31, 61))
        assert modality_counts([BankQuestionDocument.model_validate(q) for q in new]) == {
            "afirmativa": 21,
            "negativa": 6,
            "interrogativa": 3,
        }
        assert list(db.Progreso.find()) == progress
        completed = db.Tests.find_one({"_id": test_id})
        assert completed["preguntas_generadas"] == raw["preguntas_generadas"]
        assert completed["origenes_preguntas"] == raw["origenes_preguntas"]
        assert completed["estadisticas"]["aciertos"] == 9
        assert "ControlEnsayoFeedback" not in db.list_collection_names()
    assert bank_task.done()
    assert feedback_task.done()
