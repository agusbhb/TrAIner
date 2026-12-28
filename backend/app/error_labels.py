"""Catálogo de etiquetas y referencias curriculares. Sin clasificación mediante LLM."""

import json
from pathlib import Path

from app.models import ErrorLabelDocument, validate_academic_reference

EMPTY_ANSWER_CODE = "respuesta_vacia"


def initial_error_labels():
    path = Path(__file__).resolve().parent.parent / "seed_data/etiquetas_error.json"
    labels = [
        ErrorLabelDocument.model_validate(item)
        for item in json.loads(path.read_text(encoding="utf-8"))
    ]
    if len({label.codigo for label in labels}) != len(labels) or len(
        {label.id for label in labels}
    ) != len(labels):
        raise ValueError("El catálogo inicial debe tener códigos e IDs únicos")
    return labels


async def validate_label_references(database, subject):
    identifiers = set()
    for level in subject.niveles:
        identifiers.update(level.etiquetas_error_ids)
        for topic in level.temas:
            identifiers.update(topic.etiquetas_error_ids)
    if not identifiers:
        return
    labels = [
        ErrorLabelDocument.model_validate(raw)
        for raw in await database.EtiquetasError.find({"_id": {"$in": list(identifiers)}}).to_list()
    ]
    if {label.id for label in labels} != identifiers or any(
        label.ambito != "especifico" for label in labels
    ):
        raise ValueError("Las referencias curriculares requieren etiquetas específicas existentes")
    # Una referencia histórica a una etiqueta inactiva sigue siendo válida.


async def applicable_error_labels(database, subject, level_id, topic_id):
    validate_academic_reference(subject, level_id, topic_id)
    await validate_label_references(database, subject)
    level = next(level for level in subject.niveles if level.nivel_id == level_id)
    topic = next(topic for topic in level.temas if topic.tema_id == topic_id)
    references = list(set(level.etiquetas_error_ids) | set(topic.etiquetas_error_ids))
    raw = (
        await database.EtiquetasError.find(
            {
                "activo": True,
                "$or": [
                    {"ambito": "general"},
                    {"ambito": "especifico", "_id": {"$in": references}},
                ],
            }
        )
        .sort("codigo", 1)
        .to_list()
    )
    return [ErrorLabelDocument.model_validate(label) for label in raw]


async def label_empty_answers(database, answers):
    empty = [
        answer for answer in answers if not answer.es_correcta and not answer.respuesta_dada.strip()
    ]
    if not empty:
        return
    raw = await database.EtiquetasError.find_one(
        {"codigo": EMPTY_ANSWER_CODE, "ambito": "general", "activo": True}
    )
    if raw is None:
        # Un catálogo aún no poblado o desactivado no impide conservar la nota.
        return
    label = ErrorLabelDocument.model_validate(raw)
    for answer in empty:
        answer.etiqueta_error_id = label.id
