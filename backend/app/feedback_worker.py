"""Consumidor secuencial de tareas privadas embebidas en Tests; sin transacciones HTTP."""

import asyncio
import logging
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from time import monotonic

from bson import ObjectId
from pymongo import ReturnDocument
from pymongo.errors import PyMongoError
from pymongo.write_concern import WriteConcern

from app.feedback import prepare_feedback_request
from app.feedback_anthropic import AnthropicFeedbackProvider, FeedbackProviderError
from app.feedback_contracts import FeedbackResponse, validate_feedback_output
from app.feedback_metrics import aggregate_calls, call_metrics
from app.models import AIModel, FeedbackProcess, TestDocument

STATE = "feedback_proceso.estado"
TOKEN = "feedback_proceso.token"
LEASE = "feedback_proceso.lease_hasta"
RETRY = "feedback_proceso.reintento_en"
ERROR = "feedback_proceso.error_codigo"
METRICS = "feedback_proceso.metricas"
ATTEMPTS = "feedback_proceso.intentos"
CALLS = "feedback_proceso.llamadas_autorizadas"
FINISHED = "feedback_proceso.finalizado_en"
logger = logging.getLogger(__name__)


def now():
    return datetime.now(UTC)


def submission_feedback(answers, instant, settings=None):
    eligible = any(not a.es_correcta and a.respuesta_dada.strip() for a in answers)
    enabled = settings is not None and settings.feedback_enabled
    process = FeedbackProcess(
        creado_en=instant,
        limite_intentos=settings.feedback_max_attempts if settings else 3,
        limite_llamadas=settings.feedback_max_calls if settings else 3,
    )
    if not eligible:
        process.estado = "no_necesario"
        process.finalizado_en = instant
    elif not enabled:
        # Terminal: activar feedback mañana no encola retroactivamente tests de hoy.
        process.estado = "error"
        process.error_codigo = "feedback_desactivado"
        process.finalizado_en = instant
    return process


def resolved_response(response, request):
    raw = response.model_dump() if isinstance(response, FeedbackResponse) else response
    result = FeedbackResponse.model_validate(raw)
    codes = {identifier: code for code, identifier in request.etiquetas_por_codigo.items()}
    payload = []
    for item in result.resultados:
        if item.etiqueta_error_id is not None and item.etiqueta_error_id not in codes:
            raise ValueError("Etiqueta ajena al catálogo capturado")
        payload.append(
            {
                "pregunta_id": item.pregunta_id,
                "feedback": item.feedback,
                "codigo_etiqueta": codes.get(item.etiqueta_error_id),
            }
        )
    validate_feedback_output({"resultados": payload}, request)
    return result


class FeedbackWorker:
    def __init__(self, database, settings, provider=None):
        self.database = database
        self.tests = database.Tests.with_options(write_concern=WriteConcern("majority"))
        self.settings = settings
        self.provider = provider
        self.task = None

    def start(self):
        if self.settings.feedback_enabled and self.task is None:
            self.task = asyncio.create_task(self.run(), name="test-feedback")

    async def stop(self):
        if self.task is not None:
            self.task.cancel()
            with suppress(asyncio.CancelledError):
                await self.task
            self.task = None

    def eligible(self):
        instant = now()
        return {
            "estado": "completado",
            "$or": [
                {STATE: "pendiente"},
                {STATE: "en_curso", LEASE: {"$lte": instant}},
                {STATE: "error", RETRY: {"$type": "date", "$lte": instant}},
            ],
        }

    def limits(self):
        return [
            (ATTEMPTS, "limite_intentos", self.settings.feedback_max_attempts),
            (CALLS, "limite_llamadas", self.settings.feedback_max_calls),
        ]

    def budget(self, operator):
        expressions = [
            {
                operator: [
                    {"$ifNull": ["$" + counter, 0]},
                    {"$min": [{"$ifNull": ["$feedback_proceso." + field, 3]}, maximum]},
                ]
            }
            for counter, field, maximum in self.limits()
        ]
        return {"$and" if operator == "$lt" else "$or": expressions}

    async def claim(self, test_id=None):
        if not self.settings.feedback_enabled:
            return None
        query = self.eligible()
        if test_id is not None:
            query["_id"] = test_id
        # Finalizar tareas cuyo último consumidor cayó tras agotar el presupuesto.
        await self.tests.update_many(
            {**query, "$expr": self.budget("$gte")},
            {"$set": self.finished_fields("error", "presupuesto_agotado")},
        )
        instant = now()
        raw = await self.tests.find_one_and_update(
            {**query, "$expr": self.budget("$lt")},
            {
                "$set": {
                    STATE: "en_curso",
                    TOKEN: ObjectId(),
                    LEASE: instant + timedelta(seconds=self.settings.feedback_lease_seconds),
                    RETRY: None,
                    ERROR: None,
                    "feedback_proceso.iniciado_en": instant,
                    FINISHED: None,
                },
                "$inc": {ATTEMPTS: 1},
            },
            sort=[("feedback_proceso.creado_en", 1), ("_id", 1)],
            return_document=ReturnDocument.AFTER,
        )
        return TestDocument.model_validate(raw) if raw else None

    def owned(self, test):
        return {
            "_id": test.id,
            "usuario_id": test.usuario_id,
            "estado": "completado",
            "feedback_proceso.feedback_id": test.feedback_proceso.feedback_id,
            STATE: "en_curso",
            TOKEN: test.feedback_proceso.token,
            "$expr": {"$gt": ["$" + LEASE, "$$NOW"]},
        }

    @staticmethod
    def finished_fields(state, code=None):
        return {
            STATE: state,
            TOKEN: None,
            LEASE: None,
            RETRY: None,
            ERROR: code,
            FINISHED: now(),
        }

    def redact(self, value):
        key = self.settings.anthropic_api_key
        return value.replace(key.get_secret_value(), "[REDACTADO]") if key else value

    async def reserve_call(self, test, request, model):
        process = test.feedback_proceso
        previous = process.metricas.llamadas if process.metricas else []
        placeholder = call_metrics(request, {})
        metrics = aggregate_calls([*previous, placeholder])
        raw = await self.tests.find_one_and_update(
            {
                **self.owned(test),
                "$expr": {
                    "$and": [
                        self.owned(test)["$expr"],
                        {
                            "$lt": [
                                {"$ifNull": ["$" + CALLS, 0]},
                                min(process.limite_llamadas, self.settings.feedback_max_calls),
                            ]
                        },
                    ]
                },
                METRICS + ".llamadas.intento": {"$ne": process.intentos},
            },
            {
                "$inc": {CALLS: 1},
                "$set": {
                    METRICS: metrics.model_dump(),
                    "prompt_evaluacion_id": request.prompt_id,
                    "prompt_evaluacion_version": request.prompt_version,
                    "modelo_evaluacion": model.model_dump(),
                },
            },
            return_document=ReturnDocument.AFTER,
        )
        return TestDocument.model_validate(raw) if raw else None

    def updated_metrics(self, test, request, diagnostic, code=None):
        calls = list(test.feedback_proceso.metricas.llamadas)
        calls[-1] = call_metrics(request, diagnostic, code, self.redact)
        return aggregate_calls(calls)

    async def publish(self, test, request, response):
        response = resolved_response(response, request)
        diagnostic = response.model_dump(exclude={"resultados"})
        diagnostic["respuestas_recibidas"] = len(response.resultados)
        changes = self.finished_fields("completado")
        changes[METRICS] = self.updated_metrics(test, request, diagnostic).model_dump()
        by_id = {item.pregunta_id: item for item in response.resultados}
        for index, answer in enumerate(test.respuestas_alumno):
            if answer.pregunta_id in by_id:
                item = by_id[answer.pregunta_id]
                changes[f"respuestas_alumno.{index}.feedback"] = item.feedback
                changes[f"respuestas_alumno.{index}.etiqueta_error_id"] = item.etiqueta_error_id
        result = await self.tests.update_one(self.owned(test), {"$set": changes})
        return result.matched_count == 1

    async def fail(self, test, code, retryable, request=None, diagnostic=None):
        process = test.feedback_proceso
        retry = (
            retryable
            and process.intentos < min(process.limite_intentos, self.settings.feedback_max_attempts)
            and process.llamadas_autorizadas
            < min(process.limite_llamadas, self.settings.feedback_max_calls)
        )
        changes = self.finished_fields("error", code)
        if retry:
            changes[RETRY] = now() + timedelta(seconds=self.settings.feedback_retry_seconds)
            changes[FINISHED] = None
        if request is not None and diagnostic is not None:
            changes[METRICS] = self.updated_metrics(test, request, diagnostic, code).model_dump()
        result = await self.tests.update_one(self.owned(test), {"$set": changes})
        return result.matched_count == 1

    async def prepare(self, test):
        request = await prepare_feedback_request(
            self.database, test, intento=test.feedback_proceso.intentos
        )
        if request is None:
            raise ValueError("La tarea no contiene errores evaluables")
        if self.provider is None:
            self.provider = AnthropicFeedbackProvider(self.settings)
        model = AIModel.model_validate(self.provider.model)
        reserved = await self.reserve_call(test, request, model)
        return request, reserved

    async def process(self, test):
        if not self.settings.feedback_enabled:
            return
        try:
            request, reserved = await self.prepare(test)
        except FeedbackProviderError as error:
            await self.fail(test, error.codigo, False)
            return
        except ValueError:
            await self.fail(test, "contexto_feedback_invalido", False)
            return
        if reserved is None:
            return  # Token/lease perdido, o llamada ya autorizada por este intento.
        await self.execute(reserved, request)

    async def execute(self, test, request):
        remaining = (test.feedback_proceso.lease_hasta - now()).total_seconds() - 1
        if remaining <= 0:
            return  # No iniciar HTTP si ya no queda concesión para terminar con seguridad.
        started = monotonic()
        diagnostic = {}
        try:
            # La llamada externa nunca forma parte de una transacción MongoDB.
            async with asyncio.timeout(min(self.settings.feedback_timeout_seconds, remaining)):
                response = await self.provider.explain(request)
            if isinstance(response, FeedbackResponse):
                diagnostic = response.model_dump(exclude={"resultados"})
            await self.publish(test, request, response)
        except FeedbackProviderError as error:
            await self.fail(
                test,
                error.codigo,
                error.temporal or error.codigo == "contrato_invalido",
                request,
                error.diagnostic,
            )
        except TimeoutError:
            diagnostic["latencia_ms"] = int((monotonic() - started) * 1000)
            await self.fail(test, "proveedor_timeout", True, request, diagnostic)
        except ValueError:
            await self.fail(test, "contrato_invalido", True, request, diagnostic)
        except PyMongoError:
            # Una publicación de resultado incierto no se reemplaza por un estado de error.
            # El documento/ledger durable permitirá recuperar tras vencer el lease.
            logger.warning("No se pudo confirmar la persistencia del feedback")
        except Exception:
            await self.fail(test, "feedback_fallido", False, request, diagnostic)

    async def run(self):
        while True:
            try:
                test = await self.claim()
                if test is not None:
                    await self.process(test)
                    continue
            except Exception:
                logger.warning("El worker de feedback no pudo completar su ciclo")
            await asyncio.sleep(self.settings.feedback_poll_seconds)
