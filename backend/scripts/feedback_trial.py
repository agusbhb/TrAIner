"""Arnés aislado de fase 5. No importado por el backend habitual; cerrado por defecto."""

import argparse
import asyncio
import hashlib
import json
import os
import secrets
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from bson import ObjectId
from pydantic import SecretStr
from pymongo import ReturnDocument
from pymongo.write_concern import WriteConcern

from app import practice
from app.bank_contracts import BankQuestionDocument
from app.config import Settings
from app.database import create_client
from app.error_labels import initial_error_labels
from app.feedback import prepare_feedback_request
from app.feedback_anthropic import AnthropicFeedbackProvider, FeedbackProviderError
from app.main import create_app, register_user
from app.models import AIModel, TestDocument
from app.schemas import AnswerInput, RegisterRequest
from app.seed import BANK_ID, LEVEL_ID, SUBJECT_ID, TOPIC_ID, initial_feedback_prompt, seed_database

DB_NAME = "trainer_feedback_phase5"
CONTROL_ID = "feedback_fase5"
CONTROL = "ControlEnsayoFeedback"
KEY_FILE = Path("/run/secrets/feedback_trial_api_key")
EMAIL = "ensayo.feedback@example.com"


class TrialError(ValueError):
    """Mensaje controlado: no incluir URI, credenciales ni cuerpos de proveedor."""


def scenario():
    source = Path(__file__).resolve().parents[1] / "seed_data/fixtures/feedback_fase5.json"
    return json.loads(source.read_text(encoding="utf-8"))


def fingerprint(value):
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()


def check_isolation(settings):
    uri = urlsplit(settings.mongodb_uri.get_secret_value())
    if (
        os.environ.get("TRAINER_FEEDBACK_TRIAL") != "1"
        or settings.mongodb_db != DB_NAME
        or uri.hostname != "mongodb"
        or uri.username != "feedback_trial_app"
        or parse_qs(uri.query).get("replicaSet") != ["trainer-feedback-trial"]
    ):
        raise TrialError("Ensayo bloqueado: requiere el MongoDB y la base exclusivos de fase 5")
    if (
        settings.bank_refill_enabled
        or not settings.feedback_enabled
        or settings.feedback_max_calls != 1
        or settings.feedback_max_attempts != 1
    ):
        raise TrialError("Ensayo bloqueado: reposición false, feedback true y límites 1/1")


def check_database(database):
    # trainer_test_* es exclusivamente el entorno efímero de integración del repositorio.
    if database.name != DB_NAME and not database.name.startswith("trainer_test_"):
        raise TrialError("La preparación no puede escribir en esta base")


async def prepare_content(database):
    check_database(database)
    control = await database[CONTROL].find_one({"_id": CONTROL_ID})
    if control is not None:
        return control  # No sobrescribir preguntas, respuestas, presupuesto o autorizaciones.
    if any(
        [await database[name].count_documents({}) for name in ("Usuarios", "Tests", "Progreso")]
    ):
        raise TrialError(
            "Base con actividad previa: no se reinicializa ni se adapta silenciosamente"
        )
    await seed_database(database)
    for item in scenario():
        raw = await database.BancoEjercicios.find_one(
            {"banco_id": BANK_ID, "secuencia": item["secuencia"]}
        )
        raw.update(
            enunciado=item["enunciado"],
            respuesta_principal=item["respuestas_aceptadas"][0],
            solucion={
                "respuestas_aceptadas": item["respuestas_aceptadas"],
                "sensible_mayusculas": False,
            },
            modalidad=item["modalidad"],
            distractores=[],
            origen="manual",
            validacion={
                "estructural": "validada",
                "pedagogica": "revisada",
                "apta_multiple_choice": False,
            },
        )
        question = BankQuestionDocument.model_validate(raw)
        await database.BancoEjercicios.replace_one(
            {"_id": question.id}, question.model_dump(by_alias=True)
        )
    await database.Asignaturas.update_one(
        {"_id": SUBJECT_ID},
        {
            "$set": {
                "niveles.0.temas.0.descripcion": (
                    "Present Simple A1: afirmativas y negativas; "
                    "escenario manual revisado de feedback."
                )
            }
        },
    )
    document = {
        "_id": CONTROL_ID,
        "autorizado": False,
        "llamadas_autorizadas": 0,
        "limite_llamadas": 1,
        "worker_habilitado": False,
        "creado_en": datetime.now(UTC),
        "test_id": None,
        "usuario_id": None,
    }
    await database[CONTROL].update_one({"_id": CONTROL_ID}, {"$setOnInsert": document}, upsert=True)
    return await database[CONTROL].find_one({"_id": CONTROL_ID})


async def prepare_account(database, access_file):
    check_database(database)
    control = await database[CONTROL].find_one({"_id": CONTROL_ID})
    if control["test_id"] is not None:
        return
    try:
        credentials = json.loads(access_file.read_text(encoding="utf-8") or "{}")
    except (OSError, ValueError):
        raise TrialError("No se puede leer el archivo local de acceso al ensayo") from None
    if not credentials:
        credentials = {"email": EMAIL, "password": secrets.token_urlsafe(24)}
        access_file.write_text(json.dumps(credentials), encoding="utf-8")
    if credentials.get("email") != EMAIL or len(credentials.get("password", "")) < 12:
        raise TrialError("El archivo de acceso no corresponde al usuario ficticio del ensayo")
    raw_user = await database.Usuarios.find_one({"email": EMAIL})
    if raw_user is None:
        user = await register_user(
            database,
            RegisterRequest(
                **credentials,
                nombre="Alumno ficticio de ensayo",
                asignatura_id=SUBJECT_ID,
                nivel_id=LEVEL_ID,
            ),
        )
    else:
        from app.main import public_user

        user = public_user(raw_user)
    test = await practice.pending_test(database, user, TOPIC_ID)
    if test is None:
        test = await practice.create_test(database, user, TOPIC_ID)
    await database[CONTROL].update_one(
        {"_id": CONTROL_ID, "test_id": None},
        {"$set": {"usuario_id": user.id, "test_id": test.id}},
    )


def answers_for(test):
    by_sequence = {item["secuencia"]: item for item in scenario()}
    return [
        AnswerInput(
            pregunta_id=origin.pregunta_id,
            respuesta_dada=by_sequence[origin.secuencia]["respuesta_ensayo"],
        )
        for origin in test.origenes_preguntas
    ]


async def inspect_trial(database):
    # La guía se verifica como referencia pedagógica, nunca como requisito de entrega.
    check_database(database)
    control = await database[CONTROL].find_one({"_id": CONTROL_ID})
    if control is None or control["test_id"] is None:
        raise TrialError("Falta preparar el intento del ensayo")
    raw = await database.Tests.find_one(
        {"_id": control["test_id"], "usuario_id": control["usuario_id"]}
    )
    test = TestDocument.model_validate(raw)
    expected = scenario()
    if len(test.preguntas_generadas) != 10 or len(test.origenes_preguntas) != 10:
        raise TrialError("El ensayo requiere diez preguntas y sus snapshots")
    for question, item in zip(test.preguntas_generadas, expected, strict=True):
        if (
            question.enunciado != item["enunciado"]
            or question.solucion.respuestas_aceptadas != item["respuestas_aceptadas"]
        ):
            raise TrialError("El snapshot no corresponde a las preguntas revisadas")
    labels = await database.EtiquetasError.find().to_list()
    if {r["codigo"]: r for r in labels} != {
        label.codigo: label.model_dump(by_alias=True) for label in initial_error_labels()
    }:
        raise TrialError("El catálogo no coincide con las diez etiquetas definitivas activas")
    subject = await database.Asignaturas.find_one({"_id": SUBJECT_ID})
    references = subject["niveles"][0]["temas"][0]["etiquetas_error_ids"]
    if set(references) != {
        label.id for label in initial_error_labels() if label.ambito == "especifico"
    }:
        raise TrialError("Faltan asociaciones específicas de Present Simple A1")
    graded = practice.grade(test.preguntas_generadas, answers_for(test))
    if sum(a.es_correcta for a in graded) != 4:
        raise TrialError("El escenario no produce cuatro aciertos deterministas")
    shadow = test.model_dump(by_alias=True)
    shadow.update(
        estado="completado",
        respuestas_alumno=[a.model_dump() for a in graded],
        respuestas_borrador=[],
        feedback_proceso=None,
        estadisticas={"aciertos": 4, "total_preguntas": 10},
    )
    shadow["fechas"]["resolucion"] = test.fechas.resolucion or datetime.now(UTC)
    prepared = await prepare_feedback_request(database, TestDocument.model_validate(shadow))
    if prepared.prompt_version != 1 or len(prepared.entrada.respuestas) != 5:
        raise TrialError("Se requiere feedback v1 y exactamente cinco errores no vacíos")
    template = await database.Prompts.find_one({"_id": prepared.prompt_id})
    if template["contenido_prompt"] != initial_feedback_prompt().contenido_prompt:
        raise TrialError("La plantilla activa no es feedback_errores v1 revisada")
    if len(prepared.entrada.etiquetas) != 9 or "respuesta_vacia" in prepared.etiquetas_por_codigo:
        raise TrialError("El catálogo enviado al LLM no es el previsto")
    digest = fingerprint(
        {"instrucciones": prepared.instrucciones, "datos": prepared.entrada.model_dump(mode="json")}
    )
    return control, test, prepared, digest


def real_provider(settings):
    try:
        key = KEY_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        raise TrialError("Falta el archivo local de clave para el ensayo") from None
    if not key:
        raise TrialError("La clave está vacía: el ensayo real sigue bloqueado")
    return AnthropicFeedbackProvider(
        settings.model_copy(update={"anthropic_api_key": SecretStr(key)})
    )


class BudgetedTrialProvider:
    """Cupo global de una llamada, además del presupuesto por test del worker normal."""

    def __init__(self, settings, database=None, provider=None):
        self.settings = settings
        self.database = database
        self.provider = provider
        self.model = AIModel(
            proveedor="anthropic", modelo=settings.feedback_model or settings.anthropic_model
        )

    async def explain(self, request):
        check_database(self.database)
        if self.provider is None and os.environ.get("FEEDBACK_TRIAL_RUN") != "1":
            raise FeedbackProviderError("ensayo_bloqueado", False, {})
        # Validar configuración sin HTTP; no se consume el cupo con una clave ausente.
        provider = self.provider or real_provider(self.settings)
        collection = self.database[CONTROL].with_options(write_concern=WriteConcern("majority"))
        reserved = await collection.find_one_and_update(
            {
                "_id": CONTROL_ID,
                "autorizado": True,
                "llamadas_autorizadas": 0,
                "limite_llamadas": 1,
            },
            {
                "$inc": {"llamadas_autorizadas": 1},
                "$set": {"llamada_iniciada_en": datetime.now(UTC)},
            },
            return_document=ReturnDocument.AFTER,
        )
        if reserved is None:
            raise FeedbackProviderError("ensayo_bloqueado", False, {})
        return await provider.explain(request)


async def authorize(database, settings, *, authorized=False, validate_key=True):
    if not authorized:
        raise TrialError("No autorizado: falta --autorizar-anthropic; no se ha habilitado nada")
    check_database(database)
    if validate_key:
        real_provider(settings)  # Solo constructor/clave/TLS diferido; no envía HTTP.
    result = await database[CONTROL].update_one(
        {
            "_id": CONTROL_ID,
            "autorizado": False,
            "llamadas_autorizadas": 0,
            "limite_llamadas": 1,
        },
        {
            "$set": {
                "autorizado": True,
                "autorizado_en": datetime.now(UTC),
            }
        },
    )
    if result.modified_count != 1:
        raise TrialError("Autorización ya existente o cupo consumido; no se reinicia")


def create_trial_app():
    settings = Settings(_env_file=None)
    check_isolation(settings)
    provider = BudgetedTrialProvider(settings)
    app = create_app(settings, feedback_provider=provider)
    normal_lifespan = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(application):
        async with normal_lifespan(application):
            worker = application.state.feedback_worker
            await worker.stop()
            database = application.state.database
            provider.database = database
            await prepare_content(database)
            await prepare_account(database, Path(os.environ["FEEDBACK_TRIAL_ACCESS_FILE"]))
            control, _, _, _ = await inspect_trial(database)
            running = (
                os.environ.get("FEEDBACK_TRIAL_RUN") == "1"
                and control["autorizado"]
                and control["llamadas_autorizadas"] == 0
            )
            await database[CONTROL].update_one(
                {"_id": CONTROL_ID}, {"$set": {"worker_habilitado": running}}
            )
            if running:
                worker.start()
            yield

    app.router.lifespan_context = lifespan
    return app


async def report(database, test_id=None):
    control, guide, reference, _ = await inspect_trial(database)
    if test_id is not None:
        if not ObjectId.is_valid(test_id):
            raise TrialError("Identificador de intento no válido")
        raw = await database.Tests.find_one({"_id": ObjectId(test_id)})
        if raw is None:
            raise TrialError("El intento no existe en el ensayo aislado")
    else:
        raw = await database.Tests.find_one(
            {"estado": "completado"}, sort=[("fechas.resolucion", -1)]
        )
    test = TestDocument.model_validate(raw) if raw else guide
    prepared = (
        await prepare_feedback_request(database, test) if test.estado == "completado" else None
    )
    process = test.feedback_proceso
    labels = {raw["_id"]: raw["codigo"] for raw in await database.EtiquetasError.find().to_list()}
    observed = {answer.pregunta_id: answer for answer in test.respuestas_alumno}
    comparison = []
    for index, question in enumerate(test.preguntas_generadas, start=1):
        answer = observed.get(question.pregunta_id)
        comparison.append(
            {
                "numero": index,
                "etiqueta_observada": labels.get(answer.etiqueta_error_id) if answer else None,
            }
        )
    return {
        "base": database.name,
        "test_id": str(test.id),
        "estado_test": test.estado,
        "aciertos_observados": test.estadisticas.aciertos if test.estadisticas else None,
        "respuestas_borrador": len(test.respuestas_borrador),
        "feedback_habilitado_solo_en_ensayo": True,
        "reposicion": False,
        "worker_habilitado": control["worker_habilitado"],
        "autorizado": control["autorizado"],
        "cupo_global_consumido": control["llamadas_autorizadas"],
        "cupo_global_maximo": 1,
        "max_intentos_por_test": 1,
        "max_llamadas_por_test": 1,
        "prompt": "feedback_errores",
        "version": prepared.prompt_version if prepared else reference.prompt_version,
        "etiquetas_llm": [label.codigo for label in (prepared or reference).entrada.etiquetas],
        "preguntas": len(test.preguntas_generadas),
        "guia_orientativa": {"test_id": str(guide.id), "nota": 4},
        "respuestas_a_enviar": len(prepared.entrada.respuestas) if prepared else 0,
        "modelo": "claude-haiku-4-5-20251001",
        "clasificacion": comparison,
        "tiempo_entrega_a_fin_ms": int(
            (process.finalizado_en - process.creado_en).total_seconds() * 1000
        )
        if process and process.finalizado_en
        else None,
        "feedback_estado": test.feedback_proceso.estado if test.feedback_proceso else None,
        "metricas": test.feedback_proceso.metricas.model_dump(mode="json")
        if test.feedback_proceso and test.feedback_proceso.metricas
        else None,
    }


async def command(args):
    settings = Settings(_env_file=None)
    check_isolation(settings)
    client = create_client(settings)
    try:
        database = client[settings.mongodb_db]
        if args.command == "autorizar":
            await authorize(database, settings, authorized=args.autorizar_anthropic)
        print(json.dumps(await report(database, args.test_id), ensure_ascii=False, indent=2))
    finally:
        await client.close()


def main():
    parser = argparse.ArgumentParser(
        description="Ensayo aislado: verificar no realiza llamadas LLM"
    )
    parser.add_argument("command", choices=("verificar", "autorizar", "informe"))
    parser.add_argument("--autorizar-anthropic", action="store_true")
    parser.add_argument("--test-id", help="Intento del informe; por defecto, el último completado")
    args = parser.parse_args()
    try:
        asyncio.run(command(args))
    except TrialError as error:
        raise SystemExit(str(error)) from None
    except Exception:
        raise SystemExit(
            "No se pudo verificar el ensayo; sin mostrar credenciales o errores internos"
        ) from None


if __name__ == "__main__":
    main()
