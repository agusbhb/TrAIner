"""Entradas y respuestas públicas; los documentos privados no son respuestas API."""

from typing import Annotated, Literal

from pydantic import BeforeValidator, EmailStr, Field

from app.models import MCER, AcademicProfile, DraftAnswer, Model, MongoId, UTCDate


def normalize_email(value: object) -> object:
    return value.strip().lower() if isinstance(value, str) else value


NormalizedEmail = Annotated[EmailStr, BeforeValidator(normalize_email)]
Password = Annotated[str, Field(min_length=12, max_length=128)]


class RegisterRequest(Model):
    email: NormalizedEmail
    password: Password
    nombre: str | None = Field(default=None, min_length=1, max_length=100)
    asignatura_id: MongoId
    nivel_id: MongoId


class LoginRequest(Model):
    email: NormalizedEmail
    password: Password


class UserResponse(Model):
    id: MongoId
    email: EmailStr
    nombre: str | None
    perfil_academico: AcademicProfile
    nivel_mcer: MCER | None
    creado_en: UTCDate
    actualizado_en: UTCDate


class PublicTopic(Model):
    tema_id: MongoId
    nombre: str
    descripcion: str | None = None
    nivel_mcer_objetivo: MCER | None = None


class PublicLevel(Model):
    nivel_id: MongoId
    nombre_curso: str
    temas: list[PublicTopic] = Field(default_factory=list)


class SubjectResponse(Model):
    id: MongoId
    codigo: str
    nombre: str
    niveles: list[PublicLevel]


class TokenResponse(Model):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class CreateTestRequest(Model):
    tema_id: MongoId


class AnswerInput(DraftAnswer):
    pass


class SubmitAnswersRequest(Model):
    respuestas: list[AnswerInput] = Field(min_length=1, max_length=50)


class PublicQuestion(Model):
    pregunta_id: str
    formato: str
    enunciado: str


class QuestionResult(Model):
    pregunta_id: str
    respuesta_dada: str
    es_correcta: bool
    respuestas_aceptadas: list[str]


class PublicTest(Model):
    respuestas_borrador: list[AnswerInput] = Field(default_factory=list)
    id: MongoId
    tema_id: MongoId
    estado: str
    preguntas: list[PublicQuestion]
    resultados: list[QuestionResult] | None = None
    aciertos: int | None = None
    total_preguntas: int
    puntuacion: float | None = None


class PublicErrorLabel(Model):
    codigo: str
    nombre: str
    feedback_teorico: str | None


class PublicAnswerFeedback(Model):
    pregunta_id: str
    feedback: str | None
    etiqueta: PublicErrorLabel | None


class PublicFeedback(Model):
    test_id: MongoId
    estado: Literal["pendiente", "en_curso", "completado", "error", "no_necesario"] | None
    error_codigo: str | None = None
    reintentable: bool = False
    definitivo: bool = False
    reintento_en: UTCDate | None = None
    resultados: list[PublicAnswerFeedback]
