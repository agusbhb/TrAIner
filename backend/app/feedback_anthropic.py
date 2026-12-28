"""Una llamada de feedback a Anthropic; sin worker, reintentos o persistencia."""

from time import monotonic

from pydantic import ValidationError

from app.anthropic_client import (
    AnthropicClient,
    AnthropicError,
    AnthropicMessage,
    validation_details,
)
from app.feedback_contracts import (
    FeedbackRequest,
    FeedbackResponse,
    feedback_output_schema,
    validate_feedback_output,
)
from app.models import AIModel

CONTRACT_ERROR = "La respuesta de Anthropic incumple el contrato de feedback"


class FeedbackProviderError(RuntimeError):
    def __init__(self, codigo, temporal, diagnostic):
        super().__init__("No se pudo obtener feedback pedagógico: " + codigo)
        self.codigo = codigo
        self.temporal = temporal
        self.diagnostic = diagnostic


def classify_provider_error(error):
    if error.category in ("timeout", "conexion"):
        return "proveedor_" + error.category, True
    if error.category == "configuracion":
        return "proveedor_no_configurado", False
    if error.category == "http":
        temporary = error.status_code in (408, 429) or 500 <= error.status_code <= 599
        return "proveedor_http_" + str(error.status_code), temporary
    return "contrato_invalido", False


class AnthropicFeedbackProvider:
    def __init__(self, settings, transport=None):
        model = settings.feedback_model or settings.anthropic_model
        self.model = AIModel(proveedor="anthropic", modelo=model)
        try:
            self.client = AnthropicClient(
                settings.anthropic_api_key,
                model,
                timeout_seconds=settings.feedback_timeout_seconds,
                max_tokens=settings.feedback_max_tokens,
                transport=transport,
            )
        except AnthropicError as error:
            code, temporary = classify_provider_error(error)
            raise FeedbackProviderError(code, temporary, {"modelo_solicitado": model}) from None

    async def explain(self, request: FeedbackRequest):
        if not isinstance(request, FeedbackRequest):
            raise ValueError("El proveedor requiere una petición de feedback preparada")
        diagnostic = {
            "intento": request.intento,
            "modelo_solicitado": self.model.modelo,
            "modelo_utilizado": None,
            "id_llamada": None,
            "stop_reason": None,
            "tokens_entrada": None,
            "tokens_salida": None,
            "respuestas_solicitadas": len(request.entrada.respuestas),
            "respuestas_recibidas": None,
        }
        started = monotonic()
        try:
            result = await self._explain(request, diagnostic)
            return result.model_copy(update={"latencia_ms": int((monotonic() - started) * 1000)})
        except AnthropicError as error:
            code, temporary = classify_provider_error(error)
            diagnostic["http_status"] = error.status_code
            raise FeedbackProviderError(code, temporary, diagnostic) from None
        except ValidationError as error:
            diagnostic["errores"] = validation_details(error, self.client.redact)[:20]
            raise FeedbackProviderError("contrato_invalido", False, diagnostic) from None
        except ValueError:
            diagnostic["errores"] = [
                {
                    "campo": "resultados",
                    "regla": "cobertura_y_catalogo",
                    "detalle": "Identificadores o etiquetas incompatibles con la petición",
                }
            ]
            raise FeedbackProviderError("contrato_invalido", False, diagnostic) from None
        finally:
            diagnostic["latencia_ms"] = int((monotonic() - started) * 1000)

    async def _explain(self, request, diagnostic):
        response = await self.client.send(
            request.mensaje,
            feedback_output_schema(request),
            diagnostic,
            system=request.instrucciones,
        )
        parser = AnthropicMessage(self.model.modelo, diagnostic, self.client.redact, CONTRACT_ERROR)
        data = parser.read_envelope(response)
        blocks, texts, payload, json_error = parser.read_text(data)
        if isinstance(payload, dict) and isinstance(payload.get("resultados"), list):
            diagnostic["respuestas_recibidas"] = len(payload["resultados"])
        parser.validate_message(data, blocks, texts, json_error)
        results = validate_feedback_output(payload, request)
        metrics = parser.metrics(data, response)
        return FeedbackResponse(
            resultados=results, stop_reason=diagnostic["stop_reason"], **metrics.model_dump()
        )
