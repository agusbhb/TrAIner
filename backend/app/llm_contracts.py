"""Métricas comunes de llamadas LLM, sin contratos educativos ni transporte."""

from pydantic import BaseModel, ConfigDict, Field


class LLMMetrics(BaseModel):
    """Consumo comunicado; None significa desconocido, nunca cero imputado."""

    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    tokens_entrada: int | None = Field(default=None, ge=0, strict=True)
    tokens_salida: int | None = Field(default=None, ge=0, strict=True)
    coste_estimado_usd: float | None = Field(default=None, ge=0, allow_inf_nan=False, strict=True)
    id_llamada: str | None = Field(default=None, max_length=200, pattern=r"^[A-Za-z0-9._-]+$")
    modelo_utilizado: str | None = Field(default=None, max_length=200)
    proveedor_utilizado: str | None = Field(default=None, max_length=100)
