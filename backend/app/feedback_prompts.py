"""Plantilla versionada de feedback; instrucciones y datos separados."""

import json
from string import Formatter

from app.models import PromptDocument, object_id

FEEDBACK_PROMPT_NAME = "feedback_errores"
FEEDBACK_VARIABLES = {"contexto_json", "etiquetas_json", "respuestas_json"}
DATA_MARKER = "\n---DATOS_JSON---\n"
MAX_MESSAGE_BYTES = 64000


def validate_feedback_template(prompt):
    if prompt.tipo != "evaluacion" or prompt.nombre != FEEDBACK_PROMPT_NAME or prompt.version != 1:
        raise ValueError("Familia o versión de feedback no soportada")
    if (
        set(prompt.variables_requeridas) != FEEDBACK_VARIABLES
        or len(prompt.variables_requeridas) != 3
    ):
        raise ValueError("Variables declaradas de feedback incompatibles")
    if prompt.contenido_prompt.count(DATA_MARKER) != 1:
        raise ValueError("La plantilla debe separar instrucciones y datos una sola vez")
    instructions, data = prompt.contenido_prompt.split(DATA_MARKER)
    if any(field is not None for _, field, _, _ in Formatter().parse(instructions)):
        raise ValueError("Las instrucciones de sistema no admiten datos interpolados")
    fields = set()
    for _, field, spec, conversion in Formatter().parse(data):
        if field is None:
            continue
        if field not in FEEDBACK_VARIABLES or spec or conversion:
            raise ValueError("Variable o formato no permitido en feedback")
        fields.add(field)
    if fields != FEEDBACK_VARIABLES:
        raise ValueError("La plantilla debe utilizar todas las variables de feedback")


async def load_feedback_prompt(database, subject_id):
    documents = (
        await database.Prompts.find(
            {
                "asignatura_id": object_id(subject_id),
                "tipo": "evaluacion",
                "activo": True,
            }
        )
        .limit(2)
        .to_list()
    )
    if len(documents) != 1:
        raise ValueError("Debe existir una única plantilla de evaluación activa")
    prompt = PromptDocument.model_validate(documents[0])
    validate_feedback_template(prompt)
    return prompt


def delimited_json(value):
    # Escapar delimitadores además de serializar saltos, comillas y llaves como datos.
    return (
        json.dumps(value, ensure_ascii=False)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )


def render_feedback_prompt(prompt, data):
    validate_feedback_template(prompt)
    if not prompt.activo:
        raise ValueError("La plantilla de feedback no está activa")
    instructions, template = prompt.contenido_prompt.split(DATA_MARKER)
    values = {
        "contexto_json": delimited_json(data.contexto.model_dump(mode="json")),
        "etiquetas_json": delimited_json(
            [label.model_dump(mode="json") for label in data.etiquetas]
        ),
        "respuestas_json": delimited_json(
            [item.model_dump(mode="json") for item in data.respuestas]
        ),
    }
    message = template.format_map(values)
    if len(message.encode("utf-8")) > MAX_MESSAGE_BYTES:
        raise ValueError("El contexto de feedback supera el límite de tamaño")
    return instructions.format_map({}), message
