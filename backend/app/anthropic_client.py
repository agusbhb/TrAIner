"""Anthropic Messages: transporte, TLS y sobre JSON comunes, sin reglas educativas."""

import json

import httpx
from pydantic import ValidationError

from app.http_tls import tls_context
from app.llm_contracts import LLMMetrics

ENDPOINT = "https://api.anthropic.com/v1/messages"


class AnthropicError(RuntimeError):
    """Mensajes controlados, sin cuerpos HTTP ni credenciales."""

    def __init__(self, message, diagnostic=None, *, category="contrato", status_code=None):
        super().__init__(message)
        self.diagnostic = diagnostic
        self.category = category
        self.status_code = status_code


def validation_details(error, redact, prefix=""):
    """Conservar rutas/reglas, excluyendo inputs, ctx y URLs de Pydantic."""
    return [
        {
            "campo": prefix + (".".join(redact(str(part)) for part in item["loc"]) or "$"),
            "regla": item["type"],
            "detalle": redact(item["msg"]),
        }
        for item in error.errors(include_input=False, include_context=False, include_url=False)
    ]


def anthropic_schema(schema):
    """Adaptar restricciones no soportadas; el contrato original se valida después.
    https://platform.claude.com/docs/en/build-with-claude/structured-outputs
    No modifica el esquema compartido ni las instrucciones del prompt.
    """
    if isinstance(schema, list):
        return [anthropic_schema(item) for item in schema]
    if not isinstance(schema, dict):
        return schema
    result = {}
    constraints = {}
    for key, value in schema.items():
        if key in {"minLength", "maxLength", "maxItems"} or (
            key == "minItems" and value not in (0, 1)
        ):
            constraints[key] = value
        else:
            result[key] = anthropic_schema(value)
    if constraints:
        result["description"] = (
            result.get("description", "") + " Restricciones: " + json.dumps(constraints)
        ).strip()
    return result


class AnthropicClient:
    def __init__(self, api_key, model, *, timeout_seconds, max_tokens, transport=None):
        if api_key is None:
            raise AnthropicError(
                "Configura ANTHROPIC_API_KEY en el .env local", category="configuracion"
            )
        key = api_key.get_secret_value()
        if len(key) < 20 or any(part in key.lower() for part in ("change_me", "replace_me")):
            raise AnthropicError(
                "ANTHROPIC_API_KEY no contiene una clave válida", category="configuracion"
            )
        self.api_key = api_key
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.max_tokens = max_tokens
        self.transport = transport

    def redact(self, text):
        return text.replace(self.api_key.get_secret_value(), "[REDACTADO]")

    async def send(self, prompt, output_schema, diagnostic, *, system=None):
        try:
            async with httpx.AsyncClient(
                transport=self.transport,
                timeout=self.timeout_seconds,
                follow_redirects=False,
                trust_env=False,
                verify=tls_context(),
            ) as client:
                payload = {
                    "model": self.model,
                    "max_tokens": self.max_tokens,
                    "messages": [{"role": "user", "content": prompt}],
                    "stream": False,
                    "output_config": {
                        "format": {
                            "type": "json_schema",
                            "schema": anthropic_schema(output_schema),
                        }
                    },
                }
                if system is not None:
                    payload["system"] = system
                response = await client.post(
                    ENDPOINT,
                    headers={
                        "x-api-key": self.api_key.get_secret_value(),
                        "anthropic-version": "2023-06-01",
                    },
                    json=payload,
                )
        except httpx.TimeoutException:
            raise AnthropicError(
                "Anthropic agotó el tiempo de espera; no se ha reintentado",
                diagnostic,
                category="timeout",
            ) from None
        except httpx.RequestError:
            raise AnthropicError(
                "No se pudo conectar con Anthropic; revisa red y certificados",
                diagnostic,
                category="conexion",
            ) from None
        return response


class AnthropicMessage:
    """Extraer diagnóstico antes de validar envoltorio, contrato y métricas."""

    def __init__(self, model, diagnostic, redact, contract_error):
        self.requested_model = model
        self.diagnostic = diagnostic
        self.redact = redact
        self.contract_error = contract_error

    def fail(self, field, rule, detail, **extra):
        self.diagnostic["errores"] = [{"campo": field, "regla": rule, "detalle": detail, **extra}]
        raise AnthropicError(self.contract_error, self.diagnostic) from None

    def read_envelope(self, response):
        request_id = response.headers.get("request-id")
        self.diagnostic["id_llamada"] = self.redact(request_id)[:200] if request_id else None
        if response.status_code != 200:
            raise AnthropicError(
                f"Anthropic devolvió HTTP {response.status_code}; no se ha reintentado",
                self.diagnostic,
                category="http",
                status_code=response.status_code,
            )
        if len(response.content) > 1024 * 1024:
            self.fail("respuesta_http", "tamano_maximo", "La respuesta supera 1 MiB")
        try:
            data = response.json()
        except ValueError:
            self.fail("respuesta_http", "json_valido", "El envoltorio HTTP no contiene JSON válido")
        if not isinstance(data, dict):
            self.fail("respuesta_http", "objeto_message", "Se esperaba un objeto Messages")
        self.record_metadata(data)
        return data

    def record_metadata(self, data):
        for source, target in (
            ("model", "modelo_utilizado"),
            ("id", "id_llamada"),
            ("stop_reason", "stop_reason"),
        ):
            value = data.get(source)
            if isinstance(value, str):
                self.diagnostic[target] = self.redact(value)[:200]
        usage = data.get("usage") or {}
        if isinstance(usage, dict):
            for source, target in (
                ("input_tokens", "tokens_entrada"),
                ("output_tokens", "tokens_salida"),
            ):
                value = usage.get(source)
                if type(value) is int and value >= 0:
                    self.diagnostic[target] = value

    def read_text(self, data):
        blocks = data.get("content")
        texts = (
            [
                block["text"]
                for block in blocks
                if isinstance(block, dict)
                and block.get("type") == "text"
                and isinstance(block.get("text"), str)
            ]
            if isinstance(blocks, list)
            else []
        )
        text = "".join(texts) if texts else None
        payload = None
        json_error = None
        if text is not None:
            try:
                payload = json.loads(text)
            except json.JSONDecodeError as error:
                json_error = {"linea": error.lineno, "columna": error.colno}
        return blocks, texts, payload, json_error

    def capture(self, texts, capture_text):
        if texts and capture_text is not None:
            self.diagnostic.update(capture_text(self.redact("".join(texts)), self.diagnostic))

    def validate_message(self, data, blocks, texts, json_error):
        if data.get("type") != "message" or data.get("role") != "assistant" or "error" in data:
            self.fail(
                "respuesta_http", "objeto_message", "Se esperaba type=message y role=assistant"
            )
        if data.get("model") != self.requested_model:
            self.fail(
                "model", "modelo_solicitado", "El modelo devuelto no coincide con el solicitado"
            )
        if data.get("stop_reason") != "end_turn":
            self.fail("stop_reason", "end_turn", "Generación incompleta o rechazada")
        if (
            not isinstance(blocks, list)
            or len(blocks) != 1
            or not texts
            or not isinstance(blocks[0], dict)
            or blocks[0].get("type") != "text"
        ):
            self.fail("content", "un_bloque_texto", "Se requiere exactamente un bloque de texto")
        if json_error is not None:
            self.fail(
                "content.0.text",
                "json_valido",
                "El texto del modelo no contiene JSON válido",
                **json_error,
            )

    def metrics(self, data, response):
        usage = data.get("usage") or {}
        try:
            return LLMMetrics(
                tokens_entrada=usage.get("input_tokens"),
                tokens_salida=usage.get("output_tokens"),
                id_llamada=data.get("id") or response.headers.get("request-id"),
                modelo_utilizado=data["model"],
                proveedor_utilizado="Anthropic",
                # No estimar costes sin una política de precios explícita.
                coste_estimado_usd=None,
            )
        except ValidationError as error:
            self.diagnostic["errores"] = validation_details(error, self.redact, prefix="metadatos.")
            raise AnthropicError(self.contract_error, self.diagnostic) from None
        except (KeyError, IndexError, TypeError, ValueError, AttributeError):
            self.fail("usage", "metadatos_validos", "Los metadatos de la respuesta no son válidos")
