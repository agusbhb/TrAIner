"""Contratos privados de feedback; nunca autorizan correcciones del LLM."""

from typing import Protocol

from pydantic import Field, model_validator

from app.llm_contracts import LLMMetrics
from app.models import MCER, AIModel, LabelCode, LocalId, Model, MongoId, Objective

UNRELATED_CODE = "respuesta_no_relacionada"


class FeedbackLabel(Model):
    codigo: LabelCode
    descripcion: str = Field(min_length=1, max_length=1500)


class FeedbackContext(Model):
    tema: str = Field(min_length=1, max_length=200)
    curso: str = Field(min_length=1, max_length=200)
    nivel_mcer: MCER | None
    objetivo: Objective


class FeedbackQuestion(Model):
    pregunta_id: LocalId
    enunciado: str = Field(min_length=1, max_length=10000)
    respuesta_dada: str = Field(min_length=1, max_length=10000)
    respuestas_aceptadas: list[str] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def meaningful_snapshot(self):
        if not self.respuesta_dada.strip() or not self.enunciado.strip():
            raise ValueError("El feedback solo admite respuestas no vacías con enunciado")
        if any(not a.strip() or len(a) > 10000 for a in self.respuestas_aceptadas):
            raise ValueError("Las soluciones del snapshot deben ser significativas y acotadas")
        return self


class FeedbackInput(Model):
    contexto: FeedbackContext
    etiquetas: list[FeedbackLabel] = Field(min_length=1, max_length=100)
    respuestas: list[FeedbackQuestion] = Field(min_length=1, max_length=50)

    @model_validator(mode="after")
    def unique_input(self):
        identifiers = [item.pregunta_id for item in self.respuestas]
        codes = [item.codigo for item in self.etiquetas]
        if len(identifiers) != len(set(identifiers)) or len(codes) != len(set(codes)):
            raise ValueError("Preguntas y códigos de feedback deben ser únicos")
        if "respuesta_vacia" in codes:
            raise ValueError("respuesta_vacia es exclusiva del corrector determinista")
        return self


class FeedbackRequest(Model):
    entrada: FeedbackInput
    instrucciones: str
    mensaje: str
    etiquetas_por_codigo: dict[LabelCode, MongoId]
    prompt_id: MongoId
    prompt_version: int = Field(gt=0, strict=True)
    intento: int = Field(default=1, ge=1, strict=True)

    @model_validator(mode="after")
    def same_catalog(self):
        if set(self.etiquetas_por_codigo) != {label.codigo for label in self.entrada.etiquetas}:
            raise ValueError("El mapa de IDs debe corresponder al catálogo de la petición")
        return self


class FeedbackItem(Model):
    pregunta_id: LocalId
    feedback: str | None = Field(min_length=1, max_length=500)
    codigo_etiqueta: LabelCode | None

    @model_validator(mode="after")
    def coherent_fields(self):
        if self.codigo_etiqueta is None and self.feedback is not None:
            raise ValueError("Un error no clasificable requiere ambos campos null")
        if self.codigo_etiqueta not in (None, UNRELATED_CODE) and self.feedback is None:
            raise ValueError("Una etiqueta clasificable requiere explicación personalizada")
        if self.feedback is not None and not self.feedback.strip():
            raise ValueError("La explicación debe contener texto o ser null")
        return self


class FeedbackOutput(Model):
    resultados: list[FeedbackItem] = Field(min_length=1, max_length=50)


class ResolvedFeedback(Model):
    pregunta_id: LocalId
    feedback: str | None
    etiqueta_error_id: MongoId | None


class FeedbackResponse(LLMMetrics):
    latencia_ms: int = Field(default=0, ge=0, strict=True)
    stop_reason: str | None = Field(default=None, max_length=200)
    resultados: list[ResolvedFeedback] = Field(min_length=1, max_length=50)


class FeedbackProvider(Protocol):
    model: AIModel

    async def explain(self, request: FeedbackRequest) -> FeedbackResponse: ...


def validate_feedback_output(payload, request):
    output = FeedbackOutput.model_validate(payload)
    ids = [item.pregunta_id for item in output.resultados]
    expected = {item.pregunta_id for item in request.entrada.respuestas}
    if len(ids) != len(set(ids)) or set(ids) != expected:
        raise ValueError("Se requiere exactamente una entrada por cada pregunta enviada")
    for item in output.resultados:
        if (
            item.codigo_etiqueta is not None
            and item.codigo_etiqueta not in request.etiquetas_por_codigo
        ):
            raise ValueError("La etiqueta no pertenece al catálogo de esta petición")
    by_id = {item.pregunta_id: item for item in output.resultados}
    return [
        ResolvedFeedback(
            pregunta_id=question.pregunta_id,
            feedback=by_id[question.pregunta_id].feedback,
            etiqueta_error_id=request.etiquetas_por_codigo.get(
                by_id[question.pregunta_id].codigo_etiqueta
            ),
        )
        for question in request.entrada.respuestas
    ]


def feedback_output_schema(request):
    schema = FeedbackOutput.model_json_schema()
    properties = schema["$defs"]["FeedbackItem"]["properties"]
    properties["codigo_etiqueta"]["anyOf"][0]["enum"] = sorted(request.etiquetas_por_codigo)
    properties["pregunta_id"]["enum"] = [q.pregunta_id for q in request.entrada.respuestas]
    return schema
