from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Annotated

from bson import ObjectId
from fastapi import Depends, FastAPI, HTTPException, Path, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import InvalidTokenError
from pymongo.errors import DuplicateKeyError, PyMongoError

from app import practice
from app.anthropic import AnthropicProvider
from app.config import Settings
from app.database import create_client, initialize_database
from app.feedback_contracts import FeedbackProvider
from app.feedback_results import public_feedback
from app.feedback_worker import FeedbackWorker
from app.generation import GenerationProvider
from app.models import (
    AcademicProfile,
    SubjectDocument,
    UserDocument,
    validate_academic_reference,
    validate_catalog,
)
from app.replenishment import BankRefiller
from app.reservations import BankExhausted
from app.schemas import (
    AnswerInput,
    CreateTestRequest,
    LoginRequest,
    PublicFeedback,
    PublicTest,
    RegisterRequest,
    SubjectResponse,
    SubmitAnswersRequest,
    TokenResponse,
    UserResponse,
)
from app.security import (
    create_access_token,
    decode_access_token,
    dummy_password_hash,
    hash_password,
    verify_password,
)

bearer = HTTPBearer(auto_error=False)


def unauthorized(detail: str = "Token inválido o ausente") -> HTTPException:
    return HTTPException(status_code=401, detail=detail, headers={"WWW-Authenticate": "Bearer"})


def public_user(document: dict) -> UserResponse:
    user = UserDocument.model_validate(document)
    return UserResponse.model_validate(user.model_dump(exclude={"password_hash"}))


async def current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> UserResponse:
    if credentials is None:
        raise unauthorized()
    try:
        user_id = decode_access_token(credentials.credentials, request.app.state.settings)
    except (InvalidTokenError, TypeError, ValueError):
        raise unauthorized() from None
    user = await request.app.state.database.Usuarios.find_one({"_id": user_id})
    if user is None:
        raise unauthorized()
    return public_user(user)


async def register_user(database, payload: RegisterRequest):
    """Validar perfil, proteger contraseña y persistir un usuario sin duplicar email."""
    subject = await database.Asignaturas.find_one({"_id": payload.asignatura_id})
    if subject is None:
        raise HTTPException(status_code=422, detail="La selección académica no es válida")
    try:
        validate_academic_reference(SubjectDocument.model_validate(subject), payload.nivel_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="La selección académica no es válida") from None
    now = datetime.now(UTC)
    # BSON Date conserva milisegundos; registro y perfil devuelven la misma fecha.
    now = now.replace(microsecond=(now.microsecond // 1000) * 1000)
    user = UserDocument(
        email=payload.email,
        nombre=payload.nombre,
        password_hash=await hash_password(payload.password),
        perfil_academico=AcademicProfile(
            asignatura_id=payload.asignatura_id, nivel_id=payload.nivel_id
        ),
        creado_en=now,
        actualizado_en=now,
    )
    document = user.model_dump(by_alias=True)
    try:
        await database.Usuarios.insert_one(document)
    except DuplicateKeyError:
        raise HTTPException(status_code=409, detail="El email ya está registrado") from None
    return public_user(document)


@asynccontextmanager
async def application_lifespan(app: FastAPI):
    settings = app.state.settings
    generation_provider = app.state.generation_provider
    client = create_client(settings)
    app.state.database = client[settings.mongodb_db]
    refiller = None
    feedback_worker = None
    try:
        await client.admin.command("ping")
        await initialize_database(app.state.database)
        app.state.dummy_hash = await dummy_password_hash()
        refiller = BankRefiller(app.state.database, settings, generation_provider)
        app.state.refiller = refiller
        refiller.start()
        feedback_worker = FeedbackWorker(app.state.database, settings, app.state.feedback_provider)
        app.state.feedback_worker = feedback_worker
        feedback_worker.start()
        yield
    except PyMongoError:
        # No incluir el error original: puede contener datos de conexión.
        raise RuntimeError(
            "MongoDB no está disponible; revisa la configuración y el servicio"
        ) from None
    finally:
        if feedback_worker is not None:
            await feedback_worker.stop()
        if refiller is not None:
            await refiller.stop()
        await client.close()


def create_app(
    settings: Settings | None = None,
    generation_provider: GenerationProvider | None = None,
    feedback_provider: FeedbackProvider | None = None,
) -> FastAPI:
    settings = settings or Settings()
    if generation_provider is None and settings.bank_refill_enabled:
        generation_provider = AnthropicProvider(settings)

    app = FastAPI(title="TrAIner", version="0.1.0", lifespan=application_lifespan)
    app.state.settings = settings
    app.state.generation_provider = generation_provider
    app.state.feedback_provider = feedback_provider
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "DELETE", "PATCH"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        # FastAPI incluye input por defecto, que puede contener la contraseña.
        errors = [
            {"loc": error["loc"], "msg": error["msg"], "type": error["type"]}
            for error in exc.errors()
        ]
        return JSONResponse(status_code=422, content={"detail": errors})

    @app.exception_handler(PyMongoError)
    async def database_error(request: Request, exc: PyMongoError):
        return JSONResponse(status_code=503, content={"detail": "MongoDB no está disponible"})

    @app.get("/health", tags=["Estado"])
    async def health(request: Request):
        try:
            await request.app.state.database.command("ping")
        except PyMongoError:
            return JSONResponse(status_code=503, content={"status": "unavailable"})
        return {"status": "ok"}

    @app.get("/asignaturas", response_model=list[SubjectResponse], tags=["Catálogo"])
    async def subjects(request: Request):
        documents = await request.app.state.database.Asignaturas.find().sort("codigo", 1).to_list()
        catalog = [SubjectDocument.model_validate(document) for document in documents]
        validate_catalog(catalog)
        return [
            SubjectResponse.model_validate(
                subject.model_dump(
                    exclude={
                        "niveles": {
                            "__all__": {
                                "etiquetas_error_ids": True,
                                "temas": {"__all__": {"etiquetas_error_ids"}},
                            }
                        }
                    }
                )
            )
            for subject in catalog
        ]

    @app.post(
        "/auth/register", response_model=UserResponse, status_code=201, tags=["Autenticación"]
    )
    async def register(payload: RegisterRequest, request: Request):
        return await register_user(request.app.state.database, payload)

    @app.post("/auth/login", response_model=TokenResponse, tags=["Autenticación"])
    async def login(payload: LoginRequest, request: Request):
        user = await request.app.state.database.Usuarios.find_one({"email": payload.email})
        hashed = user["password_hash"] if user else request.app.state.dummy_hash
        valid = await verify_password(payload.password, hashed)
        if user is None or not valid:
            raise unauthorized("Credenciales inválidas")
        return TokenResponse(
            access_token=create_access_token(user["_id"], settings),
            expires_in=settings.access_token_expire_minutes * 60,
        )

    @app.get("/users/me", response_model=UserResponse, tags=["Usuarios"])
    async def me(user: UserResponse = Depends(current_user)):
        return user

    @app.post("/tests", response_model=PublicTest, status_code=201, tags=["Práctica"])
    async def new_test(
        payload: CreateTestRequest, request: Request, user: UserResponse = Depends(current_user)
    ):
        try:
            test = await practice.create_test(request.app.state.database, user, payload.tema_id)
        except BankExhausted as error:
            code, message = await request.app.state.refiller.exhausted_status(
                error.bank_id, error.cursor
            )
            return JSONResponse(status_code=409, content={"detail": message, "codigo": code})
        await request.app.state.refiller.after_reservation(test)
        return practice.public_test(test)

    @app.get("/tests/pendiente", response_model=PublicTest | None, tags=["Práctica"])
    async def get_pending(
        tema_id: Annotated[str, Query(pattern=r"^[0-9a-fA-F]{24}$")],
        request: Request,
        user: UserResponse = Depends(current_user),
    ):
        test = await practice.pending_test(request.app.state.database, user, ObjectId(tema_id))
        return practice.public_test(test) if test else None

    @app.delete("/tests/{test_id}", tags=["Práctica"])
    async def discard(
        test_id: Annotated[str, Path(pattern=r"^[0-9a-fA-F]{24}$")],
        request: Request,
        user: UserResponse = Depends(current_user),
    ):
        await practice.discard_test(request.app.state.database, user.id, ObjectId(test_id))
        return {"descartado": True}

    @app.patch("/tests/{test_id}/borrador", response_model=AnswerInput, tags=["Práctica"])
    async def patch_draft(
        test_id: Annotated[str, Path(pattern=r"^[0-9a-fA-F]{24}$")],
        payload: AnswerInput,
        request: Request,
        user: UserResponse = Depends(current_user),
    ):
        return await practice.save_draft(
            request.app.state.database, user.id, ObjectId(test_id), payload
        )

    @app.get("/tests/{test_id}", response_model=PublicTest, tags=["Práctica"])
    async def get_test(
        test_id: Annotated[str, Path(pattern=r"^[0-9a-fA-F]{24}$")],
        request: Request,
        user: UserResponse = Depends(current_user),
    ):
        return practice.public_test(
            await practice.own_test(request.app.state.database, user.id, ObjectId(test_id))
        )

    @app.post("/tests/{test_id}/respuestas", response_model=PublicTest, tags=["Práctica"])
    async def submit(
        test_id: Annotated[str, Path(pattern=r"^[0-9a-fA-F]{24}$")],
        payload: SubmitAnswersRequest,
        request: Request,
        user: UserResponse = Depends(current_user),
    ):
        return practice.public_test(
            await practice.submit_test(
                request.app.state.database, user.id, ObjectId(test_id), payload.respuestas, settings
            )
        )

    @app.get("/tests/{test_id}/feedback", response_model=PublicFeedback, tags=["Práctica"])
    async def get_feedback(
        test_id: Annotated[str, Path(pattern=r"^[0-9a-fA-F]{24}$")],
        request: Request,
        user: UserResponse = Depends(current_user),
    ):
        test = await practice.own_test(request.app.state.database, user.id, ObjectId(test_id))
        return await public_feedback(request.app.state.database, test)

    return app
