"""Proyección pública de solo lectura; incluye teoría histórica sin datos del worker."""

from fastapi import HTTPException

from app.models import ErrorLabelDocument
from app.schemas import PublicFeedback


async def public_feedback(database, test):
    if test.estado != "completado":
        raise HTTPException(409, "El test todavía no se ha entregado")
    answers = [answer for answer in test.respuestas_alumno if not answer.es_correcta]
    identifiers = {answer.etiqueta_error_id for answer in answers} - {None}
    labels = {
        raw["_id"]: ErrorLabelDocument.model_validate(raw)
        for raw in await database.EtiquetasError.find({"_id": {"$in": list(identifiers)}}).to_list()
    }
    results = []
    for answer in answers:
        label = labels.get(answer.etiqueta_error_id)
        public_label = None
        if label is not None:
            public_label = label.model_dump(include={"codigo", "nombre", "feedback_teorico"})
            # Compatibilidad de lectura sin migrar etiquetas ya pobladas.
            if label.codigo in ("respuesta_vacia", "respuesta_no_relacionada"):
                public_label["feedback_teorico"] = None
        results.append(
            {
                "pregunta_id": answer.pregunta_id,
                "feedback": answer.feedback,
                "etiqueta": public_label,
            }
        )
    process = test.feedback_proceso
    return PublicFeedback(
        test_id=test.id,
        estado=process.estado if process else None,
        error_codigo=process.error_codigo if process else None,
        reintentable=bool(process and process.estado == "error" and process.reintento_en),
        definitivo=bool(process and process.estado == "error" and process.reintento_en is None),
        reintento_en=process.reintento_en if process else None,
        resultados=results,
    )
