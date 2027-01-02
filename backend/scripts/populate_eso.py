"""Catálogo ESO aditivo y población explícita; nunca arranca workers ni llama al LLM por defecto."""

import argparse
import asyncio
import copy
import json
import os
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic

from bson import ObjectId, json_util

from app.academic_content import DATA_ROOT, ESO_TOPICS
from app.anthropic import AnthropicError, AnthropicProvider
from app.bank_contracts import (
    BankMetadataDocument,
    BankRefillJob,
    ContentKey,
    GeneratedBankQuestion,
    GenerationMetrics,
    GenerationOutput,
    GenerationReference,
    modality_distribution,
)
from app.config import Settings
from app.content import load_educational_sheet
from app.database import create_client
from app.error_labels import initial_error_labels, validate_label_references
from app.generation import GenerationBatch, collect_generation_batch, sentence_key
from app.models import ErrorLabelDocument, SubjectDocument, validate_catalog
from app.replenishment import BankRefiller, accumulate_generation_metrics
from app.seed import initial_generation_prompt

SESSION_MODEL = "claude-haiku-4-5-20251001"
USD_TO_EUR_CEILING = (
    1.25  # Margen sobre cambio verificado, incluido posible IVA; no una cotización.
)
MAX_EUR = 2.0
MAX_CALLS_PER_BANK = 3


def key(text):
    return "".join(c for c in text.casefold() if c.isalnum())


def extra_labels():
    return [
        ErrorLabelDocument.model_validate(item)
        for item in json.loads((DATA_ROOT / "etiquetas_eso.json").read_text(encoding="utf-8"))
    ]


async def require_idle(database):
    if await database.Bancos.count_documents(
        {
            "$or": [
                {"reposicion.estado": {"$in": ["pendiente", "en_curso"]}},
                {"reposicion.estado": "error", "reposicion.reintento_en": {"$type": "date"}},
            ]
        }
    ) or await database.Tests.count_documents(
        {
            "$or": [
                {"feedback_proceso.estado": {"$in": ["pendiente", "en_curso"]}},
                {
                    "feedback_proceso.estado": "error",
                    "feedback_proceso.reintento_en": {"$type": "date"},
                },
            ]
        }
    ):
        raise ValueError("Hay tareas activas o reintentables; no se puede poblar el catálogo")


async def catalog_plan(database):
    """No escribe. Conserva IDs y documentos existentes, incluidas propiedades opcionales."""
    raw = await database.Asignaturas.find_one({"codigo": "ingles"})
    if raw is None:
        raise ValueError("Primero debe existir la asignatura de Inglés del seed habitual")
    subject = copy.deepcopy(raw)
    labels = {item["codigo"]: item for item in await database.EtiquetasError.find().to_list()}
    new_labels = []
    for template in [*initial_error_labels(), *extra_labels()]:
        existing = labels.get(template.codigo)
        if existing is None:
            existing = template.model_dump(by_alias=True)
            labels[template.codigo] = existing
            new_labels.append(existing)
        if existing["ambito"] != template.ambito or not existing["activo"]:
            raise ValueError("Una etiqueta requerida está desactivada o tiene otro ámbito")
    banks = await database.Bancos.find().to_list()
    configured = []
    for index, config in enumerate(ESO_TOPICS, 1):
        matches = [b for b in banks if b["codigo_tema"] == config["codigo"]]
        if len(matches) > 1:
            raise ValueError("El MVP requiere un banco por tema, sin duplicados por curso")
        levels = [
            item
            for item in subject["niveles"]
            if key(item["nombre_curso"]) == key(f"{config['curso']} ESO")
        ]
        # Aceptar también el ordinal tipográfico de los niveles ya existentes.
        if not levels:
            levels = [
                item
                for item in subject["niveles"]
                if key(item["nombre_curso"])
                in (key(f"{config['curso']}.º ESO"), key(f"{config['curso']}º ESO"))
            ]
        if len(levels) > 1:
            raise ValueError("Hay cursos con nombres equivalentes duplicados")
        if not levels:
            level = {
                "nivel_id": ObjectId(f"7501000000000000{config['curso']:08x}"),
                "nombre_curso": f"{config['curso']}.º ESO",
                "temas": [],
            }
            subject["niveles"].append(level)
        else:
            level = levels[0]
        candidates = [
            (item, t)
            for item in subject["niveles"]
            for t in item["temas"]
            if key(t["nombre"]) == key(config["nombre"])
            or (matches and t["tema_id"] == matches[0]["tema_id"])
        ]
        if len(candidates) > 1:
            raise ValueError("Tema curricular duplicado en el catálogo")
        if candidates:
            owner, topic = candidates[0]
            if (
                owner["nivel_id"] != level["nivel_id"]
                or topic.get("nivel_mcer_objetivo") != config["mcer"]
            ):
                raise ValueError("El curso o MCER del tema existente no coincide con lo acordado")
        else:
            topic = {
                "tema_id": ObjectId(f"7500000000000000{index:08x}"),
                "nombre": config["nombre"],
                "nivel_mcer_objetivo": config["mcer"],
                "descripcion": (
                    f"{config['nombre']}: alcance pedagógico de la ficha {config['mcer']}."
                ),
                "etiquetas_error_ids": [],
            }
            level["temas"].append(topic)
        references = topic.setdefault("etiquetas_error_ids", [])
        for code in config["etiquetas"]:
            identifier = labels[code]["_id"]
            if identifier not in references:
                references.append(identifier)
        sheet = load_educational_sheet(
            ContentKey(
                codigo_tema=config["codigo"],
                nivel_mcer=config["mcer"],
                version=config["ficha_version"],
            )
        )
        if matches:
            bank = BankMetadataDocument.model_validate(matches[0])
            if bank.tema_id != topic["tema_id"] or bank.nivel_mcer_objetivo != config["mcer"]:
                raise ValueError("Banco incompatible con su tema o dificultad")
            if bank.ficha != sheet.referencia:
                raise ValueError("La ficha existente difiere; requiere revisión explícita")
        else:
            bank = BankMetadataDocument(
                _id=ObjectId(f"7502000000000000{index:08x}"),
                tema_id=topic["tema_id"],
                codigo_tema=config["codigo"],
                nivel_mcer_objetivo=config["mcer"],
                publicado_hasta=0,
                ficha=sheet.referencia,
            )
        configured.append(bank)
    validate_catalog(
        [
            SubjectDocument.model_validate(subject),
            *[
                SubjectDocument.model_validate(s)
                for s in await database.Asignaturas.find({"_id": {"$ne": subject["_id"]}}).to_list()
            ],
        ]
    )
    return raw, subject, new_labels, configured


async def apply_catalog(database):
    await require_idle(database)
    before, subject, labels, banks = await catalog_plan(database)
    template = initial_generation_prompt(5).model_copy(update={"asignatura_id": subject["_id"]})

    async def transaction(session):
        current = await database.Asignaturas.find_one({"_id": before["_id"]}, session=session)
        if current != before:
            raise ValueError("El catálogo cambió durante la preparación")
        for label in labels:
            await database.EtiquetasError.update_one(
                {"codigo": label["codigo"]}, {"$setOnInsert": label}, upsert=True, session=session
            )
        await database.Asignaturas.update_one(
            {"_id": subject["_id"]}, {"$set": {"niveles": subject["niveles"]}}, session=session
        )
        for bank in banks:
            await database.Bancos.update_one(
                {"tema_id": bank.tema_id, "nivel_mcer_objetivo": bank.nivel_mcer_objetivo},
                {"$setOnInsert": bank.model_dump(by_alias=True)},
                upsert=True,
                session=session,
            )
        identity = {
            "asignatura_id": subject["_id"],
            "nombre": template.nombre,
            "tipo": "generacion",
            "version": 5,
        }
        await database.Prompts.update_one(
            identity,
            {"$setOnInsert": template.model_dump(by_alias=True)},
            upsert=True,
            session=session,
        )
        stored = await database.Prompts.find_one(identity, session=session)
        if stored["contenido_prompt"] != template.contenido_prompt:
            raise ValueError("La v5 persistida difiere: no se reescriben prompts históricos")
        await database.Prompts.update_many(
            {
                "asignatura_id": subject["_id"],
                "tipo": "generacion",
                "activo": True,
                "_id": {"$ne": stored["_id"]},
            },
            {"$set": {"activo": False}},
            session=session,
        )
        await database.Prompts.update_one(
            {"_id": stored["_id"]}, {"$set": {"activo": True}}, session=session
        )

    async with database.client.start_session() as session:
        await session.with_transaction(transaction)
    await validate_label_references(database, SubjectDocument.model_validate(subject))
    return banks


def save(path, data):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json_util.dumps(data, ensure_ascii=True, indent=2), encoding="utf-8")
    temporary.replace(path)


@contextmanager
def session_lock(directory):
    directory.mkdir(parents=True, exist_ok=True)
    lock = directory / "population.lock"
    descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        os.close(descriptor)
        yield
    finally:
        lock.unlink()


class PopulationBudget:
    """Reserva conservadora antes de cada llamada. El ledger no se reinicia al reintentar."""

    def __init__(self, path):
        self.path = path
        self.data = (
            json.loads(path.read_text(encoding="utf-8"))
            if path.exists()
            else {
                "modelo": SESSION_MODEL,
                "max_eur": MAX_EUR,
                "eur_por_usd_conservador": USD_TO_EUR_CEILING,
                "llamadas": [],
                "detenido": False,
            }
        )
        if self.data["modelo"] != SESSION_MODEL or self.data["max_eur"] != MAX_EUR:
            raise ValueError("El ledger no corresponde a esta autorización")

    def reserve(self, bank, request, max_tokens):
        calls = self.data["llamadas"]
        if self.data["detenido"] or sum(c["banco"] == bank for c in calls) >= MAX_CALLS_PER_BANK:
            raise ValueError("Cupo de llamadas agotado o sesión detenida")
        # UTF-8 bytes sobreestima tokens de este contenido; margen para sobre/schema del proveedor.
        input_bound = (
            len(request.prompt.encode()) + len(json.dumps(request.output_schema).encode()) + 8192
        )
        ceiling = (input_bound + 5 * max_tokens) / 1_000_000
        committed = sum(c["coste_contabilizado_usd"] for c in calls)
        if (committed + ceiling) * USD_TO_EUR_CEILING > MAX_EUR:
            raise ValueError("La siguiente llamada podría superar el presupuesto de 2 EUR")
        call = {
            "banco": bank,
            "ronda": request.ronda,
            "inicio": datetime.now(UTC).isoformat(),
            "estado": "reservada",
            "tokens_entrada": None,
            "tokens_salida": None,
            "max_entrada_estimado": input_bound,
            "max_salida": max_tokens,
            "coste_contabilizado_usd": ceiling,
            "coste_estimado_usd": None,
        }
        calls.append(call)
        save(self.path, self.data)
        return call

    def finish(self, call, response=None, error=None):
        diagnostic = getattr(error, "diagnostic", None) or {}
        for name in ("tokens_entrada", "tokens_salida", "id_llamada"):
            call[name] = (
                getattr(response, name, None) if response is not None else diagnostic.get(name)
            )
        call["estado"] = "respuesta" if response is not None else "error"
        call["fin"] = datetime.now(UTC).isoformat()
        call["error_categoria"] = getattr(error, "category", None)
        if all(type(call[n]) is int for n in ("tokens_entrada", "tokens_salida")):
            cost = (call["tokens_entrada"] + 5 * call["tokens_salida"]) / 1_000_000
            call["coste_estimado_usd"] = cost
            call["coste_contabilizado_usd"] = cost
        else:
            # Consumo desconocido conserva la reserva y detiene llamadas, sin inventar tokens.
            self.data["detenido"] = True
        if error is not None and (
            getattr(error, "status_code", None) in (400, 401, 402, 403, 404)
            or getattr(error, "category", None) == "configuracion"
        ):
            self.data["detenido"] = True
        save(self.path, self.data)


class BudgetedProvider:
    def __init__(self, provider, budget, bank_code, max_tokens):
        self.provider, self.budget, self.bank_code = provider, budget, bank_code
        self.max_tokens, self.model = max_tokens, provider.model
        if self.model.proveedor != "anthropic" or self.model.modelo != SESSION_MODEL:
            raise ValueError("Proveedor/modelo diferente del autorizado para la población")

    async def generate(self, request):
        call = self.budget.reserve(self.bank_code, request, self.max_tokens)
        started = monotonic()
        try:
            response = await self.provider.generate(request)
        except Exception as error:
            call["latencia_ms"] = int((monotonic() - started) * 1000)
            self.budget.finish(call, error=error)
            raise
        call["latencia_ms"] = int((monotonic() - started) * 1000)
        self.budget.finish(call, response=response)
        return response.model_copy(update={"coste_estimado_usd": call["coste_estimado_usd"]})


def read_evidence(path):
    return json_util.loads(
        path.read_text(encoding="utf-8"), json_options=json_util.JSONOptions(tz_aware=True)
    )


def resume_review(path, bank, quantity, rejected_indices):
    evidence = read_evidence(path)
    if evidence["banco"] != bank.model_dump(by_alias=True):
        raise ValueError("El banco cambió; no se reanuda el lote de forma automática")
    indices = set(rejected_indices)
    if any(i < 0 or i >= len(evidence["preguntas"]) for i in indices):
        raise ValueError("Índice de revisión fuera de rango")
    if indices:
        save(
            path.with_suffix(f".revision-{len(evidence.get('rechazos_revision', []))}.json"),
            evidence,
        )
    removed = [q["enunciado"] for i, q in enumerate(evidence["preguntas"]) if i in indices]
    evidence.setdefault("rechazos_revision", []).extend(removed)
    evidence["preguntas"] = [q for i, q in enumerate(evidence["preguntas"]) if i not in indices]
    batch = GenerationBatch(
        quantity,
        distribution=modality_distribution(quantity, bank.codigo_tema, bank.nivel_mcer_objetivo),
    )
    batch.questions = [GeneratedBankQuestion.model_validate(q) for q in evidence["preguntas"]]
    batch.rounds = evidence["rondas"]
    metrics = GenerationMetrics.model_validate(evidence["metricas"])
    batch.trace = GenerationReference.model_validate(
        metrics.model_dump(include=set(GenerationReference.model_fields))
    )
    evidence["completo"] = batch.complete
    save(path, evidence)
    return batch, metrics, evidence["rechazos_revision"], evidence.get("bloqueo_revision")


async def generate_candidates(
    database, bank, settings, directory, provider=None, resume=False, rejected_indices=()
):
    await require_idle(database)
    quantity = max(0, 30 - bank.publicado_hasta)
    if quantity == 0:
        return {"estado": "ya_poblado", "tema": bank.codigo_tema}
    path = directory / f"{bank.codigo_tema}.candidatas.json"
    if path.exists() and not resume:
        raise ValueError(
            "Ya hay candidatas o evidencia de ese banco; revisar antes de otra llamada"
        )
    budget = PopulationBudget(directory / "consumo.json")
    consumed = sum(c["banco"] == bank.codigo_tema for c in budget.data["llamadas"])
    guarded = BudgetedProvider(
        provider or AnthropicProvider(settings),
        budget,
        bank.codigo_tema,
        settings.anthropic_max_tokens,
    )
    job = BankRefillJob(generacion_id=ObjectId(), cantidad=quantity, creado_en=datetime.now(UTC))
    batch = GenerationBatch(quantity)
    rejected = []
    review_block = None
    previous_latency = 0
    if resume:
        batch, old_metrics, rejected, review_block = resume_review(
            path, bank, quantity, rejected_indices
        )
        job = job.model_copy(
            update={"generacion_id": old_metrics.generacion_id, "creado_en": old_metrics.creado_en}
        )
        previous_latency = old_metrics.latencia_ms
    context_bank = bank.model_copy(update={"reposicion": job})
    started = monotonic()
    error_code = None
    try:
        await collect_generation_batch(
            database,
            context_bank,
            guarded,
            quantity,
            job.generacion_id,
            max_rounds=min(settings.bank_generation_max_rounds, MAX_CALLS_PER_BANK - consumed),
            progress=batch,
            extra_exclusions=rejected,
        )
    except Exception as error:
        error_code = getattr(error, "category", "generacion_fallida")
    metrics = None
    if batch.trace is not None:
        base = GenerationMetrics(
            **batch.trace.model_dump(),
            creado_en=job.creado_en,
            latencia_ms=0,
            preguntas_solicitadas=quantity,
            preguntas_recibidas=0,
            preguntas_validas=0,
        )
        metrics = accumulate_generation_metrics(base, batch, None, context_bank, started)
        metrics = metrics.model_copy(update={"latencia_ms": previous_latency + metrics.latencia_ms})
    evidence = {
        "base": database.name,
        "banco": bank.model_dump(by_alias=True),
        "completo": batch.complete and error_code is None,
        "preguntas": [q.model_dump() for q in batch.questions],
        "rondas": batch.rounds,
        "metricas": metrics.model_dump() if metrics else None,
        "error": error_code,
        "rechazos_revision": rejected,
        "bloqueo_revision": review_block,
    }
    save(path, evidence)
    return {
        "estado": "candidatas_sin_publicar",
        "tema": bank.codigo_tema,
        "completo": evidence["completo"],
        "validas": len(batch.questions),
        "error": error_code,
        "bloqueo_revision": review_block,
    }


async def publish_candidates(database, settings, directory, code):
    await require_idle(database)
    evidence = json_util.loads(
        (directory / f"{code}.candidatas.json").read_text(encoding="utf-8"),
        json_options=json_util.JSONOptions(tz_aware=True),
    )
    if evidence.get("bloqueo_revision"):
        raise ValueError("La revisión pedagógica ha bloqueado este lote; no se publica")
    bank = BankMetadataDocument.model_validate(evidence["banco"])
    metrics = GenerationMetrics.model_validate(evidence["metricas"])
    if evidence["base"] != database.name or not evidence["completo"]:
        raise ValueError("Candidatas incompletas o de otra base: no se publican")
    current = await database.Bancos.find_one({"_id": bank.id})
    if (current.get("ultima_generacion") or {}).get("generacion_id") == metrics.generacion_id:
        return {"estado": "ya_publicado", "tema": code}
    if current != evidence["banco"]:
        raise ValueError("El banco ha cambiado después de generar: revisar sin regenerar")
    job = BankRefillJob(
        generacion_id=metrics.generacion_id,
        cantidad=metrics.preguntas_solicitadas,
        creado_en=metrics.creado_en,
        rondas_consumidas=metrics.rondas_consumidas,
    )
    await database.Bancos.update_one(
        {
            "_id": bank.id,
            "publicado_hasta": bank.publicado_hasta,
            "reposicion": current.get("reposicion"),
        },
        {"$set": {"reposicion": job.model_dump()}},
    )
    worker = BankRefiller(database, settings)
    claimed = await worker.claim(bank.id)
    if claimed is None:
        raise ValueError("No se pudo reclamar la publicación; no se ha llamado al proveedor")
    try:
        published = await worker.publish(
            claimed, GenerationOutput.model_validate({"preguntas": evidence["preguntas"]}), metrics
        )
        if not published:
            raise ValueError("No se confirmó la publicación")
    except Exception:
        # Ningún reintento automático de generación tras un fallo de publicación.
        await worker.fail(claimed, "lote_incompleto", metrics)
        raise
    return {
        "estado": "publicado",
        "tema": code,
        "nuevas": metrics.preguntas_solicitadas,
        "publicado_hasta": bank.publicado_hasta + metrics.preguntas_solicitadas,
    }


async def audit(database):
    _, subject, _, banks = await catalog_plan(database)
    await validate_label_references(database, SubjectDocument.model_validate(subject))
    result = []
    for bank in banks:
        rows = (
            await database.BancoEjercicios.find({"banco_id": bank.id})
            .sort("secuencia", 1)
            .to_list()
        )
        if [q["secuencia"] for q in rows] != list(range(1, bank.publicado_hasta + 1)):
            raise ValueError("Secuencias no consecutivas o frontera incoherente")
        if len({sentence_key(q["enunciado"]) for q in rows}) != len(rows):
            raise ValueError("Hay enunciados duplicados en el mismo banco")
        result.append(
            {
                "tema": bank.codigo_tema,
                "mcer": bank.nivel_mcer_objetivo,
                "preguntas": len(rows),
                "publicado_hasta": bank.publicado_hasta,
            }
        )
    return result


async def main_async(args):
    settings = Settings()
    if settings.bank_refill_enabled or settings.feedback_enabled:
        raise ValueError("Ambos workers deben estar desactivados durante la población")
    if settings.mongodb_db != args.confirmar_base:
        raise ValueError("La base efectiva no coincide con la confirmada")
    if args.entorno == "habitual" and settings.mongodb_db != "trainer":
        raise ValueError("La población habitual solo se ha aprobado para trainer")
    if args.entorno == "aislado" and not settings.mongodb_db.startswith("trainer_test_"):
        raise ValueError("Una prueba requiere base trainer_test_* explícita")
    client = create_client(settings)
    try:
        hello = await client.admin.command("hello")
        expected_replica = "trainer-local" if args.entorno == "habitual" else "trainer-test"
        if hello.get("setName") != expected_replica:
            raise ValueError("El replica set no corresponde al entorno confirmado")
        database = client[settings.mongodb_db]
        await require_idle(database)
        if args.aplicar_catalogo:
            banks = await apply_catalog(database)
            return {"estado": "catalogo_aplicado", "bancos": len(banks)}
        if args.generar or args.publicar:
            if args.generar and (not args.api_real or args.entorno != "habitual"):
                raise ValueError("Una llamada requiere --api-real y entorno habitual confirmado")
            if args.publicar:
                return await publish_candidates(database, settings, args.evidencias, args.tema)
            raw = await database.Bancos.find_one({"codigo_tema": args.tema})
            if raw is None:
                raise ValueError("Primero debe aplicarse el catálogo")
            return await generate_candidates(
                database,
                BankMetadataDocument.model_validate(raw),
                settings,
                args.evidencias,
                resume=args.reanudar,
                rejected_indices=args.rechazar_indices,
            )
        return await audit(database)
    finally:
        await client.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--entorno", choices=("habitual", "aislado"), required=True)
    parser.add_argument("--confirmar-base", required=True)
    parser.add_argument("--evidencias", type=Path, default=Path(".tools/increment5"))
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--aplicar-catalogo", action="store_true")
    group.add_argument("--generar", action="store_true")
    group.add_argument("--publicar", action="store_true")
    parser.add_argument("--api-real", action="store_true")
    parser.add_argument("--reanudar", action="store_true")
    parser.add_argument("--rechazar-indices", type=int, nargs="*", default=[])
    parser.add_argument("--tema", choices=[t["codigo"] for t in ESO_TOPICS])
    args = parser.parse_args()
    if (args.generar or args.publicar) and args.tema is None:
        parser.error("--tema es obligatorio para generar o publicar")
    try:
        with session_lock(args.evidencias):
            print(
                json.dumps(asyncio.run(main_async(args)), ensure_ascii=True, default=str, indent=2)
            )
    except (ValueError, AnthropicError):
        raise SystemExit(
            "Operación detenida; revisar configuración, evidencia y límites. "
            "No se reinicia el consumo."
        ) from None


if __name__ == "__main__":
    main()
