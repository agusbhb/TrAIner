import copy

import pytest
from bson import ObjectId
from pymongo.errors import DuplicateKeyError

from app.error_labels import applicable_error_labels, initial_error_labels
from app.models import ErrorLabelDocument, SubjectDocument, Topic
from app.seed import seed_database

pytestmark = pytest.mark.integration


def test_catalog_seed_unique_index_and_exact_label_fields(api):
    _, database, _ = api
    labels = list(database.EtiquetasError.find())
    assert len(labels) == 10
    assert sum(label["ambito"] == "general" for label in labels) == 4
    assert sum(label["ambito"] == "especifico" for label in labels) == 6
    for label in labels:
        assert set(label) == {
            "_id",
            "codigo",
            "nombre",
            "ambito",
            "descripcion",
            "feedback_teorico",
            "activo",
        }
        ErrorLabelDocument.model_validate(label)
    index = database.EtiquetasError.index_information()["codigo_unique"]
    assert index["unique"] is True
    assert index["key"] == [("codigo", 1)]
    duplicate = {**labels[0], "_id": ObjectId()}
    with pytest.raises(DuplicateKeyError):
        database.EtiquetasError.insert_one(duplicate)


def test_seed_preserves_edited_inactive_labels_and_attempts(api, registration):
    client, database, _ = api
    response = client.post("/auth/register", json=registration)
    assert response.status_code == 201
    login = client.post(
        "/auth/login",
        json={"email": registration["email"], "password": registration["password"]},
    ).json()
    headers = {"Authorization": "Bearer " + login["access_token"]}
    topic = str(database.Asignaturas.find_one()["niveles"][0]["temas"][0]["tema_id"])
    pending = client.post("/tests", json={"tema_id": topic}, headers=headers).json()
    database.Tests.update_one({}, {"$set": {"feedback_ia": None, "etiquetas_error": []}})
    database.EtiquetasError.update_one(
        {"ambito": "especifico"},
        {"$set": {"activo": False, "feedback_teorico": "Edición conservada"}},
    )
    before = {
        name: list(database[name].find().sort("_id", 1))
        for name in database.list_collection_names()
    }
    client.portal.call(seed_database, client.app.state.database)
    client.portal.call(seed_database, client.app.state.database)
    after = {
        name: list(database[name].find().sort("_id", 1))
        for name in database.list_collection_names()
    }
    assert after == before
    assert client.get(f"/tests/{pending['id']}", headers=headers).status_code == 200
    assert list(database.Tests.find().sort("_id", 1)) == before["Tests"]


def test_seed_keeps_existing_catalog_without_new_references(api):
    client, database, _ = api
    raw = database.Asignaturas.find_one()
    for level in raw["niveles"]:
        level.pop("etiquetas_error_ids", None)
        for topic in level["temas"]:
            topic.pop("etiquetas_error_ids", None)
    database.Asignaturas.replace_one({"_id": raw["_id"]}, raw)
    client.portal.call(seed_database, client.app.state.database)
    assert database.Asignaturas.find_one() == raw
    subject = SubjectDocument.model_validate(raw)
    level = subject.niveles[0]
    labels = client.portal.call(
        applicable_error_labels,
        client.app.state.database,
        subject,
        level.nivel_id,
        level.temas[0].tema_id,
    )
    assert len(labels) == 4
    assert all(label.ambito == "general" for label in labels)


def test_general_labels_automatic_specific_labels_union_and_inactive_excluded(api):
    client, database, _ = api
    subject = SubjectDocument.model_validate(database.Asignaturas.find_one())
    level = subject.niveles[0]
    topic = level.temas[0]
    specific = topic.etiquetas_error_ids[0]
    level.etiquetas_error_ids = [specific]
    other = Topic(tema_id=ObjectId(), nombre="Otro tema")
    level.temas.append(other)
    labels = client.portal.call(
        applicable_error_labels, client.app.state.database, subject, level.nivel_id, topic.tema_id
    )
    assert len(labels) == 10
    assert len({label.id for label in labels}) == 10
    other_labels = client.portal.call(
        applicable_error_labels, client.app.state.database, subject, level.nivel_id, other.tema_id
    )
    assert len(other_labels) == 5
    assert {label.id for label in other_labels if label.ambito == "especifico"} == {specific}
    level.etiquetas_error_ids = []
    generals = client.portal.call(
        applicable_error_labels, client.app.state.database, subject, level.nivel_id, other.tema_id
    )
    assert len(generals) == 4
    assert all(label.ambito == "general" for label in generals)
    database.EtiquetasError.update_one({"_id": specific}, {"$set": {"activo": False}})
    remaining = client.portal.call(
        applicable_error_labels, client.app.state.database, subject, level.nivel_id, topic.tema_id
    )
    assert len(remaining) == 9
    assert specific in topic.etiquetas_error_ids
    assert database.EtiquetasError.find_one({"_id": specific}) is not None
    assert "etiquetas_error_ids" not in client.get("/asignaturas").text


@pytest.mark.parametrize("kind", ["missing", "general", "wrong_topic"])
def test_invalid_references_or_academic_scope_rejected(api, kind):
    client, database, _ = api
    subject = SubjectDocument.model_validate(database.Asignaturas.find_one())
    level = subject.niveles[0]
    topic = level.temas[0]
    topic_id = topic.tema_id
    if kind == "missing":
        topic.etiquetas_error_ids.append(ObjectId())
    elif kind == "general":
        topic.etiquetas_error_ids.append(
            database.EtiquetasError.find_one({"ambito": "general"})["_id"]
        )
    else:
        topic_id = ObjectId()
    with pytest.raises(ValueError):
        client.portal.call(
            applicable_error_labels, client.app.state.database, subject, level.nivel_id, topic_id
        )


@pytest.mark.parametrize("answer", ["", "   ", "\t\n", "unrelated"])
def test_empty_tag_persisted_without_llm_and_preserved_after_deactivation(
    api, registration, answer, monkeypatch
):
    from app.anthropic_client import AnthropicClient

    async def forbidden(*args, **kwargs):
        pytest.fail("La corrección no debe llamar al LLM")

    monkeypatch.setattr(AnthropicClient, "send", forbidden)
    client, database, _ = api
    client.post("/auth/register", json=registration)
    login = client.post(
        "/auth/login", json={"email": registration["email"], "password": registration["password"]}
    ).json()
    headers = {"Authorization": "Bearer " + login["access_token"]}
    topic = str(database.Asignaturas.find_one()["niveles"][0]["temas"][0]["tema_id"])
    pending = client.post("/tests", json={"tema_id": topic}, headers=headers).json()
    payload = {
        "respuestas": [
            {"pregunta_id": q["pregunta_id"], "respuesta_dada": answer}
            for q in pending["preguntas"]
        ]
    }
    delivered = client.post(f"/tests/{pending['id']}/respuestas", json=payload, headers=headers)
    assert delivered.status_code == 200
    assert delivered.json()["aciertos"] == 0
    stored = database.Tests.find_one()
    label = database.EtiquetasError.find_one({"codigo": "respuesta_vacia"})
    expected = label["_id"] if not answer.strip() else None
    for response in stored["respuestas_alumno"]:
        assert response["etiqueta_error_id"] == expected
        assert response["respuesta_dada"] == answer
        assert response["feedback"] is None
    process = stored["feedback_proceso"]
    assert process["estado"] == ("no_necesario" if not answer.strip() else "error")
    assert process["intentos"] == 0
    assert process["llamadas_autorizadas"] == 0
    assert "feedback_ia" not in stored
    assert "etiquetas_error" not in stored
    before = copy.deepcopy(stored)
    database.EtiquetasError.update_one({"_id": label["_id"]}, {"$set": {"activo": False}})
    assert client.get(f"/tests/{pending['id']}", headers=headers).status_code == 200
    assert database.Tests.find_one() == before
    assert database.EtiquetasError.find_one({"_id": label["_id"]}) is not None


def test_missing_or_inactive_empty_label_does_not_block_grading(api):
    from app.error_labels import label_empty_answers
    from app.models import StudentAnswer

    client, database, _ = api
    database.EtiquetasError.update_many({}, {"$set": {"activo": False}})
    answer = StudentAnswer(pregunta_id="q1", respuesta_dada=" ", es_correcta=False)
    client.portal.call(label_empty_answers, client.app.state.database, [answer])
    assert answer.etiqueta_error_id is None
    database.EtiquetasError.delete_many({})
    client.portal.call(label_empty_answers, client.app.state.database, [answer])
    assert answer.etiqueta_error_id is None
    client.portal.call(
        label_empty_answers,
        client.app.state.database,
        [StudentAnswer(pregunta_id="q2", respuesta_dada="play", es_correcta=True)],
    )


def test_initial_catalog_has_no_residual_category():
    codes = {label.codigo for label in initial_error_labels()}
    assert {
        "respuesta_vacia",
        "respuesta_no_relacionada",
        "error_ortografico",
        "error_vocabulario",
    } <= codes
    assert not {"otro", "otros", "no_clasificable"} & codes
