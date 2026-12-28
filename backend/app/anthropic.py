"""Adaptador de generación; contrato educativo separado del cliente Anthropic."""

from pydantic import ValidationError

from app.anthropic_client import (
    ENDPOINT,
    AnthropicClient,
    AnthropicError,
    AnthropicMessage,
    anthropic_schema,
    validation_details,
)
from app.generation import GenerationResponse
from app.models import AIModel
from app.prompts import validate_generation_envelope, validate_generation_output

__all__ = ["ENDPOINT", "AnthropicError", "AnthropicProvider", "anthropic_schema"]

CONTRACT_ERROR = "La respuesta de Anthropic incumple el contrato de generación"


class AnthropicProvider:
    def __init__(self, settings, transport=None, capture_text=None):
        self.client = AnthropicClient(
            settings.anthropic_api_key,
            settings.anthropic_model,
            timeout_seconds=settings.bank_refill_timeout_seconds,
            max_tokens=settings.anthropic_max_tokens,
            transport=transport,
        )
        self.model = AIModel(proveedor="anthropic", modelo=settings.anthropic_model)
        self.capture_text = capture_text

    async def generate(self, request):
        diagnostic = {
            "ronda": request.ronda,
            "modelo_solicitado": self.model.modelo,
            "modelo_utilizado": None,
            "id_llamada": None,
            "stop_reason": None,
            "tokens_entrada": None,
            "tokens_salida": None,
            "preguntas_recibidas": None,
            "preguntas_solicitadas": request.parameters.cantidad,
        }
        response = await self.client.send(request.prompt, request.output_schema, diagnostic)
        parser = AnthropicMessage(self.model.modelo, diagnostic, self.client.redact, CONTRACT_ERROR)
        data = parser.read_envelope(response)
        blocks, texts, payload, json_error = parser.read_text(data)
        if isinstance(payload, dict) and isinstance(payload.get("preguntas"), list):
            diagnostic["preguntas_recibidas"] = len(payload["preguntas"])
        parser.capture(texts, self.capture_text)
        parser.validate_message(data, blocks, texts, json_error)
        validated_payload = self.validate_payload(payload, request, parser)
        metrics = parser.metrics(data, response)
        return GenerationResponse(payload=validated_payload, **metrics.model_dump())

    def validate_payload(self, payload, request, parser):
        try:
            validated_payload = (
                validate_generation_envelope(payload)
                if request.validacion_parcial
                else validate_generation_output(payload, request.parameters).model_dump()
            )
        except ValidationError as error:
            parser.diagnostic["errores"] = validation_details(error, self.client.redact)
            raise AnthropicError(CONTRACT_ERROR, parser.diagnostic) from None
        except ValueError:
            if request.validacion_parcial:
                parser.fail(
                    "preguntas",
                    "estructura_global",
                    "JSON global no interpretable como lote de preguntas",
                )
            if parser.diagnostic["preguntas_recibidas"] == request.parameters.cantidad:
                parser.fail(
                    "preguntas.modalidad",
                    "distribucion_exacta",
                    "La distribución de modalidades no coincide con la solicitada",
                    esperadas=request.parameters.distribucion,
                )
            parser.fail(
                "preguntas",
                "cantidad_exacta",
                "El lote no contiene la cantidad solicitada",
                esperadas=request.parameters.cantidad,
                recibidas=parser.diagnostic["preguntas_recibidas"],
            )
        return validated_payload
