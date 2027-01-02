"""Configuración académica explícita del MVP; no equivale curso escolar con MCER."""

import json
from pathlib import Path

DATA_ROOT = Path(__file__).resolve().parent.parent / "seed_data"
ESO_TOPICS = json.loads((DATA_ROOT / "catalogo_eso.json").read_text(encoding="utf-8"))
TOPIC_POLICIES = {(t["codigo"], t["mcer"]): t for t in ESO_TOPICS}

if len(TOPIC_POLICIES) != len(ESO_TOPICS):
    raise ValueError("El catálogo académico contiene códigos y niveles duplicados")
