import asyncio
import json

import httpx
from pydantic import SecretStr

from app.anthropic_client import AnthropicClient, AnthropicMessage


def test_common_client_accepts_non_educational_json_and_unknown_usage():
    calls = []
    payload = {"valor": 42}
    schema = {"type": "object", "properties": {"valor": {"type": "integer"}}}

    def handler(request):
        calls.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "type": "message",
                "role": "assistant",
                "model": "model-test",
                "stop_reason": "end_turn",
                "content": [{"type": "text", "text": json.dumps(payload)}],
            },
            headers={"request-id": "request_test"},
        )

    client = AnthropicClient(
        SecretStr("synthetic-key-for-tests-only"),
        "model-test",
        timeout_seconds=2,
        max_tokens=500,
        transport=httpx.MockTransport(handler),
    )
    diagnostic = {}
    response = asyncio.run(client.send("Datos sintéticos", schema, diagnostic))
    message = AnthropicMessage("model-test", diagnostic, client.redact, "Contrato de prueba")
    data = message.read_envelope(response)
    blocks, texts, received, error = message.read_text(data)
    message.validate_message(data, blocks, texts, error)
    metrics = message.metrics(data, response)
    assert received == payload
    assert len(calls) == 1
    assert calls[0]["output_config"]["format"]["schema"] == schema
    assert calls[0]["max_tokens"] == 500
    assert metrics.id_llamada == "request_test"
    assert metrics.tokens_entrada is None
    assert metrics.tokens_salida is None
    assert metrics.coste_estimado_usd is None
    assert "preguntas_recibidas" not in diagnostic
