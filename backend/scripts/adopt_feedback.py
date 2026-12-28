"""Adopción aditiva del feedback: inspección por defecto; --apply exige workers apagados."""

import argparse
import asyncio
import json

from pymongo import ASCENDING
from pymongo.errors import PyMongoError

from app.bank_contracts import BankMetadataDocument, BankProgressDocument, BankQuestionDocument
from app.config import Settings
from app.database import COLLECTIONS, create_client
from app.error_labels import initial_error_labels
from app.feedback_prompts import validate_feedback_template
from app.models import (
    ErrorLabelDocument,
    PromptDocument,
    SubjectDocument,
    TestDocument,
    UserDocument,
    validate_academic_reference,
)
from app.seed import LEVEL_ID, SUBJECT_ID, TOPIC_ID, initial_feedback_prompt

MODELS = {
    "Usuarios": UserDocument,
    "Asignaturas": SubjectDocument,
    "Prompts": PromptDocument,
    "Bancos": BankMetadataDocument,
    "BancoEjercicios": BankQuestionDocument,
    "Tests": TestDocument,
    "Progreso": BankProgressDocument,
    "EtiquetasError": ErrorLabelDocument,
}


async def preflight(database):
    names = set(await database.list_collection_names())
    if names - set(COLLECTIONS) or set(COLLECTIONS) - {"EtiquetasError"} - names:
        raise ValueError("Se requieren las colecciones funcionales previas, sin colecciones ajenas")
    counts = {}
    for name, model in MODELS.items():
        counts[name] = 0
        async for raw in database[name].find():
            model.model_validate(raw)
            counts[name] += 1
    duplicates = await database.Tests.aggregate(
        [
            {"$match": {"estado": "pendiente"}},
            {"$group": {"_id": {"u": "$usuario_id", "t": "$tema_id"}, "n": {"$sum": 1}}},
            {"$match": {"n": {"$gt": 1}}},
            {"$limit": 1},
        ]
    )
    if await duplicates.to_list():
        raise ValueError("Hay pendientes duplicados: no se eliminan automáticamente")
    raw = await database.Asignaturas.find_one({"_id": SUBJECT_ID})
    if raw is None:
        raise ValueError("No existe la asignatura inicial; revisar IDs antes de adoptar")
    subject = SubjectDocument.model_validate(raw)
    validate_academic_reference(subject, LEVEL_ID, TOPIC_ID)
    level = next(level for level in subject.niveles if level.nivel_id == LEVEL_ID)
    topic = next(topic for topic in level.temas if topic.tema_id == TOPIC_ID)
    if topic.nivel_mcer_objetivo != "A1":
        raise ValueError("El tema destino no corresponde a Present Simple A1")
    await validate_existing_labels(database)
    await validate_existing_prompt(database)
    return {"base": database.name, "colecciones": counts, "tests_compatibles": counts["Tests"]}


async def validate_existing_labels(database):
    for label in initial_error_labels():
        existing = await database.EtiquetasError.find_one({"codigo": label.codigo})
        if existing:
            current = ErrorLabelDocument.model_validate(existing)
            if current.model_dump(exclude={"id"}) != label.model_dump(exclude={"id"}):
                raise ValueError("Catálogo existente distinto: no se sobrescribe su pedagogía")
        elif await database.EtiquetasError.find_one({"_id": label.id}):
            raise ValueError("ObjectId de etiqueta ocupado por otro código")


async def validate_existing_prompt(database):
    template = initial_feedback_prompt()
    key = {
        "asignatura_id": SUBJECT_ID,
        "nombre": template.nombre,
        "tipo": "evaluacion",
        "version": 1,
    }
    existing = await database.Prompts.find_one(key)
    if existing:
        current = PromptDocument.model_validate(existing)
        validate_feedback_template(current)
        if current.contenido_prompt != template.contenido_prompt:
            raise ValueError("La v1 persistida tiene otro texto: no se sobrescribe")
    elif await database.Prompts.find_one({"_id": template.id}):
        raise ValueError("ObjectId del prompt ocupado por otra plantilla")


async def adopt(database, *, apply=False):
    summary = await preflight(database)
    if not apply:
        return {**summary, "aplicado": False}
    # No ejecutar initialize_database/seed: no sanear pendientes ni inicializar cursores aquí.
    if "EtiquetasError" not in await database.list_collection_names():
        await database.create_collection("EtiquetasError")
    await database.EtiquetasError.create_index("codigo", unique=True, name="codigo_unique")
    await database.Tests.create_index(
        [
            ("feedback_proceso.estado", ASCENDING),
            ("feedback_proceso.reintento_en", ASCENDING),
            ("feedback_proceso.lease_hasta", ASCENDING),
        ],
        sparse=True,
        name="feedback_trabajos",
    )

    async def transaction(session):
        identifiers = []
        for label in initial_error_labels():
            await database.EtiquetasError.update_one(
                {"codigo": label.codigo},
                {"$setOnInsert": label.model_dump(by_alias=True)},
                upsert=True,
                session=session,
            )
            stored = await database.EtiquetasError.find_one(
                {"codigo": label.codigo}, session=session
            )
            if label.ambito == "especifico":
                identifiers.append(stored["_id"])
        await database.Asignaturas.update_one(
            {"_id": SUBJECT_ID},
            {
                "$addToSet": {
                    "niveles.$[nivel].temas.$[tema].etiquetas_error_ids": {"$each": identifiers}
                }
            },
            array_filters=[{"nivel.nivel_id": LEVEL_ID}, {"tema.tema_id": TOPIC_ID}],
            session=session,
        )
        template = initial_feedback_prompt().model_copy(update={"activo": False})
        key = {
            "asignatura_id": SUBJECT_ID,
            "nombre": template.nombre,
            "tipo": "evaluacion",
            "version": 1,
        }
        await database.Prompts.update_one(
            key, {"$setOnInsert": template.model_dump(by_alias=True)}, upsert=True, session=session
        )
        target = await database.Prompts.find_one(key, session=session)
        await database.Prompts.update_many(
            {
                "asignatura_id": SUBJECT_ID,
                "tipo": "evaluacion",
                "activo": True,
                "_id": {"$ne": target["_id"]},
            },
            {"$set": {"activo": False}},
            session=session,
        )
        await database.Prompts.update_one(
            {"_id": target["_id"]}, {"$set": {"activo": True}}, session=session
        )

    async with database.client.start_session() as session:
        await session.with_transaction(transaction)
    return {**await preflight(database), "aplicado": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply", action="store_true", help="Aplicar tras backup y ensayo en copia"
    )
    args = parser.parse_args()

    async def run():
        settings = Settings()
        if settings.bank_refill_enabled or settings.feedback_enabled:
            raise ValueError("Ambos workers deben estar desactivados")
        client = create_client(settings)
        try:
            return await adopt(client[settings.mongodb_db], apply=args.apply)
        finally:
            await client.close()

    try:
        print(json.dumps(asyncio.run(run()), ensure_ascii=True))
    except (ValueError, PyMongoError):
        raise SystemExit(
            "Adopción detenida: revisar compatibilidad, catálogo, índices y replica set; "
            "no se muestran datos ni credenciales"
        ) from None


if __name__ == "__main__":
    main()
