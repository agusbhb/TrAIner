"""Preparación solo lectura desde snapshot y catálogo; sin worker ni escrituras."""

from app.error_labels import EMPTY_ANSWER_CODE, applicable_error_labels
from app.feedback_contracts import FeedbackInput, FeedbackRequest
from app.feedback_prompts import load_feedback_prompt, render_feedback_prompt
from app.models import BlankQuestion, SubjectDocument, validate_academic_reference


def incorrect_nonempty_questions(test):
    if test.estado != "completado":
        raise ValueError("El feedback requiere un test corregido y completado")
    by_id = {q.pregunta_id: q for q in test.preguntas_generadas}
    result = []
    for answer in test.respuestas_alumno:
        if answer.es_correcta or not answer.respuesta_dada.strip():
            continue
        question = by_id[answer.pregunta_id]
        if not isinstance(question, BlankQuestion) or test.presentacion != "frases_independientes":
            raise ValueError("El feedback actual requiere fill_blanks de frases independientes")
        result.append(
            {
                "pregunta_id": question.pregunta_id,
                "enunciado": question.enunciado,
                "respuesta_dada": answer.respuesta_dada,
                "respuestas_aceptadas": list(question.solucion.respuestas_aceptadas),
            }
        )
    return result


async def prepare_feedback_request(database, test, intento=1):
    questions = incorrect_nonempty_questions(test)
    if not questions:
        return None  # No requiere proveedor, catálogo ni prompt.
    raw = await database.Asignaturas.find_one({"_id": test.asignatura_id})
    if raw is None:
        raise ValueError("No existe el contexto curricular del test")
    subject = SubjectDocument.model_validate(raw)
    validate_academic_reference(subject, test.nivel_id, test.tema_id)
    level = next(level for level in subject.niveles if level.nivel_id == test.nivel_id)
    topic = next(topic for topic in level.temas if topic.tema_id == test.tema_id)
    if topic.nivel_mcer_objetivo != test.nivel_mcer:
        raise ValueError("El nivel del snapshot no coincide con el contexto curricular actual")
    labels = [
        label
        for label in await applicable_error_labels(database, subject, test.nivel_id, test.tema_id)
        if label.codigo != EMPTY_ANSWER_CODE
    ]
    data = FeedbackInput(
        contexto={
            "tema": topic.nombre,
            "curso": level.nombre_curso,
            "nivel_mcer": test.nivel_mcer,
            "objetivo": test.objetivo,
        },
        etiquetas=[{"codigo": label.codigo, "descripcion": label.descripcion} for label in labels],
        respuestas=questions,
    )
    prompt = await load_feedback_prompt(database, test.asignatura_id)
    system, message = render_feedback_prompt(prompt, data)
    return FeedbackRequest(
        entrada=data,
        instrucciones=system,
        mensaje=message,
        etiquetas_por_codigo={label.codigo: label.id for label in labels},
        prompt_id=prompt.id,
        prompt_version=prompt.version,
        intento=intento,
    )
