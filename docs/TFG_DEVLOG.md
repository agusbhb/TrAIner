# Registro técnico de desarrollo de TrAIner

Este archivo conserva decisiones, justificaciones y resultados útiles para la
memoria del TFG. Las reglas proporcionadas están actualmente en `AGENTS.md`,
en la raíz del repositorio.
El README actual contiene únicamente el título del proyecto; los comandos de
esta revisión se recogen más abajo. Las decisiones arquitectónicas que
necesiten un análisis independiente podrán documentarse en `docs/decisions/`.

## 2026-10-07 — Primera entrega: base de datos y autenticación

Registro retrospectivo de la entrega realizada en esta misma fecha, a partir
de la implementación, las comprobaciones ejecutadas y su documentación.

### Objetivo

Preparar el entorno local, cargar el catálogo académico inicial y permitir
registrar un alumno, iniciar sesión y consultar su perfil. El alcance procede
de `TrAIner_01_BD_autenticacion.md`, proporcionado por el autor del TFG.

### Implementación

- Backend FastAPI con conexión asíncrona a MongoDB durante el lifespan.
- Docker Compose con MongoDB autenticado, backend, volumen persistente y
  mongo-express opcional mediante el perfil `tools`.
- Cinco colecciones: `Usuarios`, `Asignaturas`, `Prompts`, `BancoEjercicios` y
  `Tests`, con modelos Pydantic e índices inicializados de forma repetible.
- Seed explícito de Inglés → 1.º ESO → Present Simple, con diez ejemplos
  manuales de frases con huecos y dos plantillas borrador inactivas.
- Rutas `GET /health`, `GET /asignaturas`, `POST /auth/register`,
  `POST /auth/login` y `GET /users/me`.
- Modelos preparados para ejercicios de frases o texto compartido, elección
  múltiple o huecos, soluciones privadas y resultados de un intento.
- Configuración por variables de entorno y script PowerShell para generar
  secretos aleatorios en `.env`, excluido de Git.
- Pruebas automatizadas y workflow de GitHub para integración con una instancia
  separada de MongoDB. Se conservó la configuración previa de SonarQube.

### Decisiones técnicas y justificación

**Modelo documental.** Se implementó el diseño acordado previamente: cursos
y temas embebidos en cada asignatura porque el catálogo es acotado y se consulta
conjuntamente. Los historiales no se acumulan dentro de usuarios ni asignaturas:
un documento de `Tests` representará un test y un intento, con índice por alumno
y fecha. Esta decisión se apoya en las consultas previstas; no implica que un
modelo SQL sea incapaz de resolver el mismo problema.

**Referencias e integridad.** IDs principales y embebidos usan BSON `ObjectId`.
La aplicación comprueba unicidad global en el catálogo y pertenencia de niveles
y temas. MongoDB no proporciona aquí claves foráneas automáticas. El curso
escolar y el nivel MCER son campos diferentes. Las fechas se guardan en UTC.

**Acceso asíncrono.** Se utilizó `AsyncMongoClient` de PyMongo, conforme a la
especificación, con un cliente compartido durante el lifespan. Hash y
verificación de contraseñas se ejecutan en un hilo para evitar bloquear el
event loop. No fue necesario introducir transacciones multidocumento.

**Autenticación.** Se eligieron `pwdlib[argon2]` y PyJWT: contraseñas mediante
Argon2id y tokens de acceso HS256 de 30 minutos configurables. El servidor
verifica firma, expiración, tipos de claims y existencia del usuario. HTTPBearer
describe correctamente el contrato JSON de login en OpenAPI.

**Validación y privacidad de respuestas.** Los contratos públicos se separan de
los documentos privados. No se devuelve `password_hash`; las entradas rechazan
campos adicionales y los errores 422 excluyen la entrada recibida. Registro y
login normalizan el email de la misma manera. El índice único y la captura de
`DuplicateKeyError` cubren registros concurrentes. CORS usa orígenes explícitos.

**Persistencia y seed.** El volumen con nombre conserva MongoDB al recrear
contenedores. El usuario del backend tiene `readWrite` únicamente en su BD;
la cuenta administrativa se reserva para administración. El seed utiliza IDs
estables y `$setOnInsert` para conservar cambios manuales y evitar duplicados.
No funciona como migración ni crea alumnos con contraseñas públicas.

**Pruebas aisladas.** Se utilizó MongoDB real para comprobar índices,
autenticación y persistencia. Otro proyecto Compose aporta red y almacenamiento
efímero independientes. Cada prueba crea su propia BD `trainer_test_<uuid>`.
Los permisos amplios necesarios para crearlas y eliminarlas se limitan a esa
instancia de pruebas, sin afectar al usuario de aplicación en desarrollo.

**Dependencias.** Se fijaron versiones de FastAPI, Uvicorn, PyMongo, Pydantic,
pydantic-settings, pwdlib, PyJWT y email-validator. Las dependencias de desarrollo
incluyen pytest, pytest-cov, HTTPX y Ruff. Sus versiones están en los archivos
de requisitos; Python y las imágenes externas también tienen versiones fijadas.

### Archivos/componentes principales

- `docker-compose.yml`, `compose.test.yml` y `docker/mongo-init.js`.
- `backend/Dockerfile` y `backend/Dockerfile.test`.
- `backend/app/main.py`, `config.py`, `database.py` y `security.py`.
- `backend/app/models.py`, `schemas.py` y `seed.py`.
- `backend/tests/conftest.py`, `test_auth.py` y `test_models.py`.
- `backend/requirements.txt`, `requirements-dev.txt` y `pyproject.toml`.
- `.env.example`, `.gitignore` y `scripts/setup-env.ps1`.
- `.github/workflows/backend-tests.yml` y `README.md`.

### Problemas encontrados y soluciones

- Docker no estaba instalado. Se instaló Docker Desktop 4.94.0 por usuario,
  con autorización del autor, y se comprobó el motor Linux con WSL. Se añadió
  su directorio de binarios al PATH de las sesiones de comprobación.
- Python dentro del contenedor no reconocía la CA de la conexión a PyPI. Se
  exportó el bundle de CAs de confianza del equipo y se suministró como secreto
  opcional de BuildKit. HTTPS siguió verificándose; el bundle y los overrides
  locales se conservaron fuera de Git y el bundle no se incorporó a la imagen.
- Registro y perfil devolvían fechas con precisiones distintas: Python usa
  microsegundos y BSON Date conserva milisegundos. Se ajustó la fecha al crear
  el usuario para que ambas respuestas coincidan con el dato persistido.
- El usuario inicial de pruebas podía leer/escribir, pero no eliminar BDs.
  Se añadió `dbAdminAnyDatabase` exclusivamente en la instancia efímera de
  pruebas, manteniendo los permisos limitados del backend de desarrollo.
- Algunas formas incorrectas de claims JWT pueden provocar errores de tipo
  en la librería. Se convirtió ese caso en 401 y se probaron claims con valores
  nulos, objetos y arrays, además de tipos y firmas incorrectos.

### Validación ejecutada en la entrega

- Ambos archivos Compose validados con `config --quiet`; imágenes construidas
  y servicios locales arrancados.
- **65 pruebas correctas**: 39 de integración y 26 de modelos/configuración.
  Cobertura del backend: **96 %**.
- Ruff, comprobación de formato y `git diff --check` correctos.
- Seed ejecutado dos veces. Las pruebas comprobaron también que preserva IDs,
  número de documentos y cambios manuales.
- Contenedores de desarrollo recreados sin eliminar el volumen: mismo
  catálogo e IDs, sin volver a ejecutar el seed entre consultas.
- `/health`: 503 con MongoDB detenido y 200 tras arrancarlo.
- mongo-express: 401 sin credenciales y 200 con las configuradas.
- Logs de desarrollo revisados sin encontrar los secretos locales.

Quedó un aviso de deprecación de Starlette sobre HTTPX en TestClient; no se
ocultó. El workflow remoto de GitHub no se ejecutó en esta entrega. La instancia
de pruebas se retiró al terminar y los servicios de desarrollo quedaron activos.
No se hicieron commits, pushes ni despliegues.

### Límites y siguientes entregas

No se incorporaron pantallas de Vue, endpoints de ejercicios, llamadas a IA ni
dashboard. `Tests` permanece vacío y las plantillas están inactivas. El modelo
valida estructura y vínculos de huecos, pero no garantiza calidad pedagógica.
La autenticación local aún no incluye refresh tokens, verificación de email,
recuperación de contraseña, limitación de intentos ni revocación al cerrar sesión.

El siguiente incremento previsto es conectar Vue con registro, login y perfil;
después, resolver y persistir un test fijo antes de añadir generación con IA.

### Impacto en la memoria del TFG

Esta entrega aporta material para diseño del modelo documental, arquitectura
del backend, contratos de API, seguridad, reproducibilidad del entorno y
estrategia de pruebas. Las justificaciones pueden apoyarse en el flujo de
consulta y en las comprobaciones realizadas. No se han medido mejoras de
rendimiento ni evaluado la eficacia pedagógica del material inicial.

## 2026-10-07 — Reglas de trabajo y trazabilidad del TFG

### Objetivo e implementación

A petición del autor, se guardaron en `AGENTS.md` las trece secciones de reglas
proporcionadas: Git solo para consulta, commits y pushes manuales, desarrollo
incremental, seguridad, comprobaciones y registro técnico. Se creó este devlog
con la entrega anterior y se reservó `docs/decisions/` para futuros ADR cuando
una decisión significativa necesite documentación independiente.

### Justificación e impacto en la memoria

Separar instrucciones estables y registro técnico evita que `AGENTS.md` crezca
como un diario y conserva información útil para redactar la memoria. Los ADR
son opcionales para decisiones importantes; no se creó ninguno en esta tarea.

### Comprobaciones

Se revisó la correspondencia de `AGENTS.md` con el bloque proporcionado y se
comprobó el formato de los cambios con `git diff --check`. Esta tarea solo
añade documentación; no modifica el backend ni vuelve a ejecutar sus pruebas.

## 2026-10-07 — Revisión de cierre de la primera entrega

### Objetivo y alcance

Contrastar código, configuración, MongoDB y pruebas antes de iniciar Vue.
No se hicieron cambios funcionales, no se modificó el README ni `.gitignore`,
no se crearon ADR y no se ejecutaron operaciones de Git que alteren el índice,
el historial o el remoto. Se amplió exclusivamente este registro entre los
archivos del proyecto; los informes auxiliares quedaron en `.tools/`, ignorado.

### Estructura y contratos revisados

- `backend/app/main.py`: factory de FastAPI, lifespan, cinco rutas, dependencia
  de usuario autenticado y manejo de errores. Sigue siendo un módulo pequeño;
  separar routers se puede valorar cuando crezcan las funcionalidades.
- `config.py`: variables de entorno, secretos protegidos en representaciones
  y errores de configuración, duración del JWT y orígenes CORS explícitos.
- `database.py`: un cliente PyMongo asíncrono por lifespan y creación repetible
  de las cinco colecciones e índices.
- `models.py`: documentos privados, BSON ObjectId, fechas UTC y validaciones de
  catálogo, actividades y consistencia de tests. `schemas.py`: entradas y
  respuestas públicas separadas. `security.py`: Argon2id, hilos y JWT HS256.
- `seed.py`: datos iniciales y upserts conservadores; `backend/tests/`: fixtures
  y pruebas; `docker/`: inicialización de usuarios de MongoDB; `scripts/`:
  generación de `.env`; `.github/workflows/`: tests nuevos y SonarQube existente.

Registro valida primero el JSON y la selección académica, genera el hash,
inserta el alumno y responde 201 con el perfil. Un email duplicado responde 409
mediante el índice único, incluida la concurrencia. Login normaliza el email,
verifica la contraseña y responde con token, tipo Bearer y 1800 segundos por
defecto. Un usuario desconocido verifica contra un hash ficticio para evitar
una diferencia trivial de coste; las credenciales incorrectas responden 401.
Las entradas que no cumplen el contrato, también en login, responden 422.

El JWT contiene solo `sub` (ID del alumno), `iat` y `exp`. Está firmado, no
cifrado. `/users/me` verifica firma, algoritmo, claims, tiempos y existencia del
usuario, y devuelve exclusivamente su perfil público. No hay roles editables
por el alumno, refresh tokens ni revocación implementada.

### Diseño y estado real de MongoDB

Se inspeccionaron las colecciones e índices sin modificar datos de desarrollo.
En el momento de la revisión: `Usuarios` 0 documentos, `Asignaturas` 1,
`Prompts` 2, `BancoEjercicios` 1 y `Tests` 0.

- `Usuarios`: email, nombre opcional, hash, referencias académicas, MCER
  opcional y fechas. Índice único `email_unique`.
- `Asignaturas`: código estable, nombre y niveles con sus temas embebidos.
  Índice único `codigo_unique`.
- `Prompts`: referencia a asignatura, nombre, tipo, versión entera, variables,
  contenido, estado activo y fecha. Índice único `prompt_version_unique` en
  `(asignatura_id, nombre, tipo, version)`.
- `BancoEjercicios`: referencias a asignatura, nivel y tema; array de ejemplos
  completos. Índice único `tema_unique` en `tema_id`.
- `Tests`: referencias a alumno y catálogo; objetivo, presentación, texto,
  prompts y sus versiones, modelos de IA, preguntas privadas, respuestas,
  feedback, etiquetas, estadísticas, estado y fechas. Índice no único
  `historial_usuario` en `(usuario_id asc, fechas.generacion desc)`.

Todas tienen además el índice automático de `_id`. Niveles y temas son
subdocumentos, no colecciones independientes. La validación de pertenencia se
invoca en registro y seed; la unicidad global del catálogo se comprueba en seed
y lectura del catálogo. Los modelos de futuros tests no consultan por sí solos
la BD para resolver sus referencias.

**Límite importante:** no se configuraron validadores de esquema en MongoDB.
Los índices únicos sí se aplican en el servidor, pero las comprobaciones de
Pydantic pueden saltarse mediante escrituras directas. La inmutabilidad del
contenido de un prompt utilizado es una regla de diseño y del seed, no una
restricción impuesta por MongoDB. No existe todavía API de edición de prompts.

### Representación del seed y ampliación

El banco contiene **diez ejemplos, cada uno con una pregunta**; no es un test
de diez preguntas ya creado. Todos usan `objetivo=gramatica`,
`presentacion=frases_independientes`, `texto_base=null` y `formato=fill_blanks`.
Cada pregunta conserva un ID, enunciado con verbo de pista y solución con lista
de respuestas aceptadas y `sensible_mayusculas=false`. Los IDs de ejemplos son
ObjectId estables. El seed actual se centra en afirmativas de Present Simple.

El modelo admite también elección múltiple (2–8 opciones con solución que
referencia una opción) y texto compartido manual o generado. Los marcadores
`[h1]`, `[h2]` se vinculan con preguntas mediante `hueco_id`; comprensión
lectora puede usar preguntas sin huecos. El banco admite hasta 50 ejemplos y
cada actividad hasta 50 preguntas. La corrección, normalización de respuestas,
propiedad del test y transiciones persistidas aún deben implementarse en las
entregas de ejercicios. No se deben atribuir esas funciones al modelo actual.

Nuevos cursos y temas requieren IDs nuevos y referencias coherentes; nuevos
bancos se identifican por tema. El seed actual carga un catálogo concreto:
añadir contenido en su definición no actualiza un documento ya existente,
porque `$setOnInsert` conserva el original. La ampliación de catálogos existentes
necesitará una actualización explícita o migración.

### Docker y secretos

Desarrollo define `mongodb`, `backend` y `mongo-express` opcional (`tools`).
El volumen `mongodb_data` se monta en `/data/db`; el script de inicialización
se monta en solo lectura y se ejecuta únicamente al inicializar un volumen
vacío. Backend depende del healthcheck de MongoDB. Los puertos publicados
están limitados a 127.0.0.1:8000 y 127.0.0.1:8081. MongoDB no publica puerto
en el host. Compose de pruebas define `mongodb-test` y `tests`, con otra red y
`tmpfs` en `/data/db`, sin compartir el volumen de desarrollo.

Configuración: `MONGO_ROOT_USER`, `MONGO_ROOT_PASSWORD`, `MONGO_APP_USER`,
`MONGO_APP_PASSWORD`, `MONGODB_DB`, `JWT_SECRET`,
`ACCESS_TOKEN_EXPIRE_MINUTES`, `ALLOWED_ORIGINS` y, para la herramienta opcional,
`MONGO_EXPRESS_USER` y `MONGO_EXPRESS_PASSWORD`. `MONGODB_URI` es obligatoria para
Python; Compose la construye con el usuario de aplicación, ignorando el valor
local de esa variable en `.env`. La instancia interna no es accesible desde
Python en el host sin una configuración adicional de conexión.

Se comprobó que `.env`, `.env.*` (excepto `.env.example`) y `.tools/` están
excluidos de Git. Las credenciales fijas de `compose.test.yml` pertenecen solo
a pruebas efímeras. No son las de desarrollo y no deben reutilizarse.

Comandos de arranque y seed, desde la raíz del repositorio:

```powershell
# Si Docker se acaba de instalar, actualizar PATH en esta sesión.
$env:PATH = "$env:LOCALAPPDATA\Programs\DockerDesktop\resources\bin;$env:PATH"
# Solo si .env todavía no existe:
.\scripts\setup-env.ps1
# Construcción en este equipo, usando su bundle local de CAs:
docker compose -f docker-compose.yml -f .tools/compose.ca.yml up -d --build --wait
docker compose exec backend python -m app.seed
# Arranque posterior con la imagen ya construida:
docker compose up -d --wait
# Herramienta opcional:
docker compose --profile tools up -d mongo-express
```

`docker compose down` conserva el volumen. La opción `-v` elimina sus datos y
no forma parte del flujo ordinario. Los overrides de CA son locales y no se
versionan; otro equipo puede construir directamente si su red no los requiere.

### Pruebas reejecutadas y cobertura exacta

Las **65 pruebas volvieron a pasar**, con el mismo aviso de Starlette/HTTPX.
Los casos parametrizados cuentan por separado; no son 65 funciones distintas.

| Grupo | Casos |
| --- | ---: |
| Registro, hash, perfil, duplicados, concurrencia, selección académica y límites | 16 |
| Credenciales inválidas de usuario existente/desconocido | 1 |
| Tokens ausentes, malformados, inválidos y usuario eliminado | 18 |
| Catálogo, OpenAPI, CORS y healthcheck | 2 |
| Seed repetido y colisiones globales de IDs | 2 |
| Catálogo inicial, tipos BSON e integridad académica en modelos | 2 |
| Estructura de actividades, lectura, opciones, huecos y ejemplos duplicados | 14 |
| Consistencia de test y fechas conscientes de zona horaria | 2 |
| Secretos y configuración CORS | 8 |
| **Total** | **65** |

Los primeros cinco grupos corresponden a 39 casos de integración y los últimos
cuatro a 26 casos de modelos/configuración. Integración usa MongoDB real,
aunque el caso de healthcheck no disponible simula el error mediante monkeypatch.
La parada real de MongoDB ya se verificó manualmente en la entrega inicial;
no se volvió a detener desarrollo en esta revisión.

Se ejecutó la suite con `--cov=app`, sin cobertura de ramas. El informe cuenta
**458 de 479 líneas ejecutables cubiertas: 95,615866 %, mostrado como 96 %**.
Quedan 21 líneas sin ejecutar:

| Módulo | Cubiertas / ejecutables | Pendiente de la suite |
| --- | ---: | --- |
| `config.py` | 31 / 32 | URI MongoDB inválida |
| `database.py` | 18 / 20 | Excepción al crear una colección concurrentemente |
| `main.py` | 96 / 99 | Fallo de MongoDB en lifespan y handler general 503 |
| `models.py` | 219 / 224 | Cinco rechazos: hueco sin ID, aciertos sobre total, respuestas incoherentes, estadísticas prematuras y resolución anterior a generación |
| `schemas.py` | 33 / 33 | Sin líneas pendientes; no implica probar todas las combinaciones |
| `security.py` | 24 / 24 | Sin líneas pendientes; no es una auditoría exhaustiva de seguridad |
| `seed.py` | 37 / 47 | Catálogo preexistente con otros IDs y entrada CLI con sus errores/cierre |

El rechazo de un hueco sin ID se prueba en un caso que falla antes por
incoherencia de marcadores; su validación específica no se alcanza. El seed CLI
sí se ejecutó manualmente, pero no dentro de la medición de pytest.

Esta cobertura mide ejecución de código Python de `app`, no porcentaje de
requisitos, ramas, Docker, scripts PowerShell/JavaScript, frontend, calidad
pedagógica, seguridad total ni rendimiento. La preservación de tests durante
el seed se comprueba con `Tests` vacío; no se prueba un intento histórico
completado no vacío. No hay type checker configurado. Ruff y su comprobación
de formato volvieron a pasar; ambos Compose son válidos y `/health` responde 200.
El workflow de GitHub/SonarQube no se ejecutó desde esta revisión.

El informe JSON queda localmente en `.tools/coverage-review.json`. La ejecución
utilizó los overrides locales de CA y de informe de cobertura. La instancia de
pruebas se retiró al terminar y no se modificaron los datos de desarrollo.

### Deuda técnica y puntos para cerrar antes de Vue

1. **Documentación y reglas:** el `AGENTS.md` de la raíz ya no está presente;
   existe `docs/AGENTS.md`, con una regla adicional de no modificar README.
   Para que las instrucciones cubran automáticamente todo el repositorio debe
   resolverse su ubicación antes de futuros trabajos. No se movió en esta revisión.
2. **Versionado del registro:** `.gitignore` excluye actualmente `docs/`, por lo
   que este devlog y `docs/AGENTS.md` no aparecerán en el commit ordinario.
   También excluye README, aunque README ya está versionado: una regla de ignore
   no deja de seguir un archivo existente. Se conservó esa configuración del autor.
3. **Guía de uso:** el README actual solo contiene el título. Los comandos
   relevantes quedan en este devlog sin modificar el archivo protegido.
4. **Reproducibilidad:** las dependencias directas están fijadas, pero no existe
   lock completo de dependencias transitivas ni imágenes externas por digest.
5. **Autenticación:** ausencia de limitación de intentos, renovación, revocación,
   recuperación y verificación de email; no impide el prototipo local, pero
   limita un despliegue público. Las respuestas 409 permiten conocer que un email
   está registrado. No se añadió rehash automático de contraseñas al hacer login.
6. **Datos y evolución:** referencias e inmutabilidad de prompts dependen de
   lógica de aplicación; deben reforzarse cuando haya nuevas escrituras.
   No hay migraciones ni motor de corrección/transiciones de tests.
7. **Testing:** caminos de error enumerados pendientes, cobertura de ramas no
   medida, warning de TestClient y CI remoto aún sin comprobar.
8. **Integración Vue:** confirmar el contrato de errores 422 (lista estructurada
   o mensaje simple para selección académica), email duplicado 409 y token 401.
   El primer cliente previsto guardará el token en memoria: recargar requerirá
   login. Debe manejar la expiración, consultar `/users/me` y usar IDs reales
   de `/asignaturas`; los orígenes deben coincidir con `ALLOWED_ORIGINS`.

### Decisión que justificaría un ADR

**Modelo documental del catálogo y de los intentos de test.** Afecta consultas,
límites de arrays, integridad referencial, preservación del historial y futuras
migraciones. Un ADR útil compararía la jerarquía embebida con colecciones
separadas y una alternativa relacional, y explicaría por qué se eligió un
catálogo acotado más documentos independientes por intento. La estrategia
definitiva de sesión podría justificar otro ADR cuando se decida persistencia
o cookies. No se creó un ADR para cada librería ni para decisiones menores.

### Impacto en la memoria

La revisión distingue funcionalidades implementadas, modelos previstos y
restricciones realmente impuestas por MongoDB. Aporta el desglose reproducible
de pruebas y una interpretación precisa de la cobertura, evitando equipararla
con cumplimiento de requisitos o validación pedagógica. Identifica también los
límites de seguridad y las condiciones necesarias para ampliar el sistema.

## 2026-10-08 — Diagnóstico y propuesta de ramas e integración continua

### Objetivo y alcance

El autor define dos ramas permanentes: `main` para código estable y `develop`
para desarrollo habitual. Representan estados del código; el TFG mantiene una
única entrega académica final. Esta revisión documenta una propuesta pendiente
de aprobación, sin crear ramas ni modificar workflows, configuración de Sonar,
código funcional, índice de Git, historial o repositorio remoto.

### Estado verificado

- La rama local activa y la rama predeterminada de GitHub son `main`.
  `origin` apunta a `https://github.com/agusbhb/tfg-english-app.git`.
  Solo existe `main` localmente y en el remoto consultado, en `fcca6c2`.
- El backend y `.github/workflows/backend-tests.yml` siguen sin estar
  versionados. El workflow de pruebas local ejecuta Docker/MongoDB aislado
  en pushes a `main` y en PR sin filtro de rama destino.
- El workflow remoto `sonarcloud.yml` ejecuta únicamente el scanner en pushes
  a `main` y en PR sin filtro de destino. No repite la suite de pytest.
- La API pública del proyecto Sonar confirma `sonar.autoscan.enabled=false`:
  el análisis automático está desactivado. El último análisis por CI de `main`,
  de 2026-09-25, corresponde al commit anterior y tiene Quality Gate OK;
  todavía no valida el nuevo backend.
- `sonar-project.properties` solo configura proyecto y organización.
  El contenedor de pruebas genera cobertura en consola, sin XML exportado
  para el scanner. No hay dependencia ni intercambio de informes entre workflows.
- Las consultas públicas no permiten confirmar el plan de la organización
  ni las reglas efectivas de protección de `main`; deberán revisarse en las
  interfaces correspondientes. `.gitignore` continúa excluyendo `docs/`:
  este registro se actualiza localmente y no entrará en un commit ordinario.

### Propuesta técnica pendiente de implementar

1. Mantener `main` como rama predeterminada de GitHub y como rama principal
   de Sonar. Trabajar habitualmente en `develop` e integrar cambios estables
   mediante PR `develop` -> `main`, conservando ambas ramas.
2. Consolidar la CI en un workflow con dos trabajos: pruebas y análisis Sonar.
   Ejecutar pruebas en pushes a `develop`/`main` y PR con destino `main`.
   El análisis dependerá de las pruebas y solo se ejecutará en pushes a `main`
   o PR internas dirigidas a `main`. Retirar el workflow independiente del
   scanner al consolidarlo para evitar análisis redundantes.
3. Ejecutar pytest una vez por evento, producir `coverage.xml` en formato
   Cobertura, extraerlo antes de retirar los contenedores y publicarlo como
   artefacto del mismo workflow. Sonar descargará ese informe y analizará el
   mismo checkout; no reutilizará cobertura de otro push ni repetirá las pruebas.
   Un push a `develop` con PR abierta puede provocar dos ejecuciones, porque
   el evento de PR valida también la integración propuesta con `main`.
4. Hacer portables las rutas de cobertura: conservar `backend/app` dentro de
   la imagen de pruebas y ejecutar desde su directorio padre, con
   `relative_files=true` y `source=["backend/app"]` en la configuración de
   Coverage.py. Usar `--cov` sin valor y `--cov-config` explícito para respetar
   esa configuración. Verificar la resolución de los archivos del XML frente
   al checkout del scanner, evitando rutas propias del contenedor `/app/app`.
5. Definir inicialmente `sonar.sources=backend/app`, `sonar.tests=backend/tests`
   y `sonar.python.coverage.reportPaths=coverage.xml`, con Python 3.12 y UTF-8.
   El alcance será el backend actual; deberá ampliarse cuando se incorpore Vue.
   Mantener la medición actual de líneas, sin introducir cobertura de ramas
   ni equiparar la cobertura de código nuevo en Sonar con el 96 % global de pytest.
6. Mantener análisis basado en CI y activar `sonar.qualitygate.wait=true`
   para que un Quality Gate fallido haga fallar el trabajo de análisis.
   Conservar acciones fijadas por SHA y limitar permisos a lectura del código.
   El token de Sonar solo se proporcionará al trabajo de análisis; las pruebas
   seguirán utilizando credenciales efímeras de la instancia MongoDB aislada.
7. Proteger `main` mediante PR y comprobaciones de pruebas/calidad, sin exigir
   aprobaciones de terceros en un proyecto con un único autor. Proteger ambas
   ramas contra eliminación y force push, permitiendo el desarrollo ordinario
   en `develop`. Preferir merge commits para conservar la ascendencia entre
   ramas permanentes; sincronizar posteriormente `develop` con `main` cuando
   proceda. Todas las operaciones Git y ajustes externos los realizará el autor.

### Justificación y límites

La configuración base no exige análisis independiente de `develop`. La
documentación actual de SonarQube Cloud limita el plan Free al análisis de la
rama principal y PR hacia ella; OSS, Team y Enterprise permiten analizar otras
ramas. Que el repositorio sea público no demuestra por sí solo el plan activo.
Si se confirma un plan compatible, analizar `develop` podrá añadirse después.
No se enviará el código de `develop` como si fuera `main`.

Dos trabajos dentro del mismo workflow permiten compartir el informe mediante
un artefacto y `needs`, manteniendo separadas las comprobaciones y el acceso al
token. Se evita la complejidad de descargar informes entre workflows distintos.
Las PR desde forks pueden ejecutar pruebas sin secretos, pero quedan fuera del
análisis con token de esta propuesta; no se introduce `pull_request_target`.

Antes de exigir los checks en GitHub, deberán ejecutarse y comprobarse sus
nombres reales. En Sonar habrá que confirmar el plan, el vínculo con GitHub,
la rama principal y el token `SONAR_TOKEN`. El éxito del scanner anterior no
demuestra que la cobertura se haya importado: la futura validación comprobará
la lectura del XML, ausencia de archivos sin resolver y métricas del backend.

Referencias oficiales consultadas: [planes de SonarQube Cloud](https://docs.sonarsource.com/sonarqube-cloud/administering-sonarcloud/managing-subscription/subscription-plans),
[cobertura Python](https://docs.sonarsource.com/sonarqube-cloud/analyzing-source-code/test-coverage/python-test-coverage),
[integración con GitHub Actions](https://docs.sonarsource.com/sonarqube-cloud/analyzing-source-code/ci-based-analysis/github-actions-for-sonarcloud),
[artefactos entre trabajos](https://docs.github.com/en/actions/tutorials/store-and-share-data).

### Impacto en la memoria del TFG

Permite justificar separación entre desarrollo y código estable, validación
automática antes de integración, trazabilidad de cobertura por revisión y
adaptación de las herramientas de calidad al plan disponible. No representa
nuevas entregas académicas ni un despliegue automático a producción.

## 2026-10-08 — Implementación de CI unificada y cobertura portable

### Objetivo

Implementar la propuesta aprobada de validación para `develop` y `main`,
manteniendo SonarQube Cloud compatible con Free y análisis basado en CI.
La organización del TFG sigue correspondiendo a una única entrega final.

### Decisiones implementadas

- `.github/workflows/backend-tests.yml` es el único workflow, denominado
  `Backend CI`. Ejecuta `Backend tests` en pushes a `develop` y `main`, y PR
  hacia `main`. Se retiró `sonarcloud.yml` para evitar scanners independientes.
- El trabajo `SonarQube` depende de las pruebas y se ejecuta únicamente en
  pushes a `main` o PR hacia `main` originadas en el mismo repositorio.
  No analiza `develop` como rama independiente. Las PR desde forks ejecutan
  pruebas sin exponer `SONAR_TOKEN`; su análisis con secretos queda fuera
  del flujo actual.
- Las pruebas se ejecutan una vez por evento con MongoDB aislado, conservando
  `REQUIRE_MONGODB_TESTS=1` y la propagación del código de salida de pytest.
  La limpieza se ejecuta también cuando falla un paso del trabajo.
- Pytest-cov genera `coverage.xml`, que se extrae del contenedor antes de
  eliminarlo y se publica como artefacto `backend-coverage`, retenido siete
  días. El trabajo de Sonar descarga ese artefacto de la misma ejecución,
  sin volver a ejecutar pytest ni recuperar informes de otros commits.
- La imagen de pruebas conserva `backend/` bajo `/workspace` y ejecuta pytest
  desde `/workspace`. Coverage.py usa `relative_files=true` y
  `source=["backend/app"]`; `--cov` sin valor respeta esa configuración.
  No se cambió la medición de líneas a cobertura de ramas.
- `scripts/check_coverage.py` comprueba que el XML tenga archivos y líneas,
  que la fuente sea `backend/app` y que cada archivo exista dentro de esa
  carpeta. Rechaza rutas externas y archivos inexistentes. Se ejecuta en los
  dos trabajos, antes de publicar cobertura y antes de analizarla.
- Sonar conserva proyecto `agusbhb_tfg-english-app`, organización `agusbhb`
  y la acción existente. Se delimita el código a `backend/app` y los tests a
  `backend/tests`, con Python 3.12, UTF-8 e importación de `coverage.xml`.
  `sonar.qualitygate.wait=true` hace que un Quality Gate fallido provoque
  un fallo del trabajo de análisis. El alcance deberá ampliarse al añadir Vue.
- Los dos trabajos tienen permisos de lectura del código, checkout sin
  persistir credenciales y tiempos máximos de ejecución. Sonar conserva
  `fetch-depth: 0`. Las acciones se fijan por SHA; `SONAR_TOKEN` solo se pasa
  al paso del scanner. No se añadieron secretos de aplicación al workflow.
- `.gitignore` ahora excluye `docs/*` con excepción de `docs/TFG_DEVLOG.md`.
  El registro puede versionarse; otros documentos locales siguen excluidos.
  `AGENTS.md` permanece en la raíz, sin cambios y excluido de Git, al igual
  que `.env`, `.tools/`, caches e informes de cobertura. `.env.example`
  se mantiene como plantilla versionable sin credenciales reales.

### Comprobaciones locales realizadas

| Comprobación | Resultado |
| --- | --- |
| Workflow: sintaxis y expresiones | Actionlint 1.7.12, sin errores |
| Configuración Compose de pruebas y override local de CA | Válida |
| Construcción de imagen de pruebas y suite con MongoDB real aislado | 65 casos aprobados, cero omitidos |
| Cobertura de líneas del backend | 458/479, 95,615866 %, 96 % redondeado |
| Informe XML exportado del contenedor | Generado en la raíz como `coverage.xml` |
| Resolución del informe | Ocho archivos bajo la fuente relativa `backend/app`, comprobados también en el repositorio Windows |
| Validador frente a informes inválidos | Rechaza fuente absoluta, ruta fuera del backend, archivo inexistente e informe vacío |
| Ruff del backend y del validador | Sin errores |
| Formato | 11 archivos Python del backend y un validador ya formateados |
| Archivos candidatos a versionado | Sin coincidencias con las contraseñas/JWT locales ni los patrones de tokens o claves privadas comprobados |
| Git | Rama activa `main`, sin operaciones sobre índice, ramas, historial o remoto |

El XML contiene `<source>backend/app</source>` y nombres como `main.py`;
su combinación resuelve `backend/app/main.py` desde la raíz del checkout.
No contiene rutas absolutas propias del contenedor. La comprobación demuestra
compatibilidad local de rutas; no demuestra aún importación remota por Sonar.

Ruff del backend se ejecuta desde su directorio, donde resuelve correctamente
sus reglas por archivo y sus imports locales. El validador se revisa aparte
con la misma configuración. El primer intento desde la raíz con `--config`
explícito produjo avisos por cambiar ese contexto; se corrigió la invocación
sin modificar el código de aplicación ni los tests.

La suite conserva el aviso conocido de Starlette/TestClient sobre HTTPX.
La construcción local utilizó el secreto opcional de certificados y el
override de `.tools/compose.test.ca.yml`; no se incorporan a Git ni al workflow
remoto. Actionlint se descargó en `.tools/` y se verificó su checksum oficial.
La instancia y red del proyecto temporal `trainer-ci-check` se retiraron al
terminar; no se utilizaron ni modificaron las bases de datos de desarrollo.

### Validación remota pendiente

No se publicó código ni se ejecutó este workflow en GitHub Actions. Permanecen
pendientes la transferencia real del artefacto entre trabajos, importación del
XML por el scanner, actualización de métricas, resultado del Quality Gate y
decoración de una PR hacia `main`. El último análisis remoto anterior sigue
sin certificar esta implementación.

El autor deberá publicar la implementación en `main`, comprobar `Backend CI`
y Sonar, y crear/publicar `develop` manualmente. En `develop` comprobará que
las pruebas se ejecutan y Sonar se omite; en una PR hacia `main`, que ambos
trabajos se ejecutan. Solo después configurará protecciones obligatorias de
`main`, usando los nombres reales de las comprobaciones y el Quality Gate.
Deberá confirmar `SONAR_TOKEN`, análisis automático desactivado, rama principal
`main` y vínculo del proyecto con GitHub. No se cambiaron ajustes externos.

### Archivos principales e impacto en la memoria

`backend-tests.yml`, retirada de `sonarcloud.yml`, `sonar-project.properties`,
`backend/Dockerfile.test`, `backend/pyproject.toml`, `scripts/check_coverage.py`
y `.gitignore`. No se modificó el README ni se creó un ADR.

La implementación justifica validación previa a integración, separación de
pruebas y análisis, trazabilidad de cobertura por ejecución y compatibilidad
con las restricciones del plan disponible. Distingue resultados reproducidos
localmente de garantías que todavía requieren una ejecución remota real.

## 2026-10-09 — Primer frontend funcional: registro y sesión

### Objetivo y alcance

Completar Register -> Login -> Bienvenida -> Logout con Vue 3, Vite y Vue
Router, usando el contrato existente de FastAPI y MongoDB. No se implementan
dashboard, ejercicios, recuperación de contraseña ni nuevas rutas de backend.
No se modifican README, AGENTS, ramas, índice, historial ni ajustes remotos;
no se crea ADR.

### Arquitectura y decisiones

Se utiliza JavaScript con módulos y Composition API: el incremento tiene tres
vistas y un estado de sesión pequeño; no existe un frontend TypeScript previo
ni modelos compartidos que justifiquen añadir esa capa ahora. El contrato se
centraliza y se comprueba mediante pruebas. Vue Router 4 es compatible con Vue
3 sin introducir Pinia; la sesión usa reactividad nativa y estado de solo lectura
expuesto a las vistas. No se incorporan bibliotecas de componentes ni fuentes
remotas. Las dependencias npm se fijan y se conserva `package-lock.json` para
`npm ci`; Node 24 se utiliza en construcción local y CI.

| Carpeta/módulo | Responsabilidad |
| --- | --- |
| `frontend/src/main.js`, `App.vue` | Arranque, marco de página y reacción al cierre/expiración de sesión |
| `frontend/src/router.js`, `sessionGuard.js` | Rutas públicas, bienvenida privada y protección de navegación |
| `frontend/src/api.js` | Fetch, JSON, Authorization, timeout de 15 segundos y traducción central de errores |
| `frontend/src/auth.js` | JWT en memoria, perfil, expiración, logout y confirmación de registro |
| `frontend/src/views/` | Formularios de registro/login y bienvenida con consulta de perfil |
| `frontend/src/styles.css` | Presentación responsive, estados y foco visible |
| `frontend/tests/` | Contrato HTTP, sesión, navegación y comportamiento de las vistas |
| `frontend/scripts/prepare-coverage.js` | Comprobación y preparación portable de las rutas LCOV |
| `frontend/Dockerfile`, `nginx.conf` | Construcción Vite, servicio estático, rutas SPA y proxy de API |

### Contrato de autenticación

- Registro consulta `/asignaturas`, usa `id` y `niveles[].nivel_id` recibidos
  del servidor y limpia la selección de curso al cambiar de asignatura.
  Envía únicamente `nombre`, `email`, `password`, `asignatura_id` y `nivel_id`
  a `/auth/register`. Conserva los espacios de la contraseña, exige los límites
  de 12-128 caracteres y valida nombre, email y selección académica.
- Registro correcto redirige a login con confirmación. Catálogo vacío,
  fallo de conexión, validaciones 422 y email duplicado 409 tienen mensajes
  comprensibles. Se puede reintentar cargar el catálogo.
- Login envía email/contraseña por JSON a `/auth/login`. El token solo se
  conserva en una variable privada del módulo, sin localStorage, sessionStorage
  ni cookies. La contraseña del formulario se borra al finalizar el intento.
- Bienvenida consulta `/users/me` con Bearer y muestra nombre/email devueltos
  por el servidor. Permite reintentar fallos temporales y cerrar sesión.
- Guards y estado reactivo bloquean contenido privado sin sesión; un 401 de
  perfil o la expiración según `expires_in` borran token/perfil y vuelven al
  login. La API sigue siendo la autoridad sobre validez del JWT. Las respuestas
  tardías de login/perfil no pueden restaurar una sesión que ya se ha cerrado.
- Recargar o cerrar la página pierde la sesión. Logout borra el estado local;
  no revoca un JWT que se hubiera copiado fuera del navegador antes del cierre.

### Docker y CORS

Compose incorpora `frontend`, servido por Nginx en `127.0.0.1:5173`, después
de que el backend esté saludable. `/api/` se envía al servicio interno
`backend:8000`; el navegador no utiliza nombres de contenedores ni credenciales
de MongoDB. Las rutas Vue usan fallback a `index.html`, también al recargar.
Vite en desarrollo local utiliza el mismo prefijo con proxy a puerto 8000.

Se revisó CORS: backend, Compose y `.env` local ya permiten únicamente
`http://localhost:5173` y `http://127.0.0.1:5173`; se conservó esa configuración
sin ampliar orígenes. Se verificó preflight permitido y origen externo denegado.
MongoDB conserva `mongodb_data`, puerto interno y autenticación. Se comprobó
que backend y mongo-express siguen arrancando. Las pruebas usan proyectos,
redes e instancias MongoDB temporales aisladas, sin volumen de desarrollo.

La imagen frontend copia solo el resultado de Vite a Nginx. `.dockerignore`
excluye `.env*`, dependencias locales, build e informes; `.gitignore` excluye
`node_modules`, `frontend/dist` y `frontend/coverage`. La red de este equipo
requiere certificados locales: se extendió el override ignorado
`.tools/compose.ca.yml` con el secreto opcional `npm_ca_bundle`, sin desactivar
TLS ni versionar certificados. Otros equipos pueden construir sin ese override.

### CI y Sonar: configuración local implementada

El workflow se denomina `TrAIner CI`, conservando `backend-tests.yml`. Mantiene
los eventos de pushes a main/develop y PR hacia main. Añade `Frontend checks`
con Node 24, `npm ci`, ESLint, Prettier, 31 pruebas con cobertura y build.
El trabajo backend conserva sus 65 pruebas y XML independiente.

Sonar depende de ambos trabajos, descarga sus artefactos de la misma ejecución
y analiza `backend/app,frontend/src`, con tests en carpetas separadas. Mantiene
la organización, proyecto, token, scanner, análisis basado en CI y condición
compatible con Free: main y PR internas hacia main. No repite suites ni analiza
develop independientemente.

Python sigue importando `coverage.xml`. JavaScript/Vue importa
`frontend/coverage/lcov.info`. El script LCOV transforma exclusivamente los
nombres `SF:src/...` a `SF:frontend/src/...` y comprueba su existencia; no altera
líneas, aciertos ni contadores. Se incluyen todos los JS y Vue de `src`, incluido
el arranque no cubierto; no se excluyen archivos para elevar porcentajes. Se
comprobaron los nueve archivos LCOV y los ocho XML contra el checkout local.
Los porcentajes globales y de código nuevo que muestre Sonar deberán verificarse
en remoto y no se equiparan automáticamente a los informes de pytest/Vitest.

### Comprobaciones locales realizadas

| Comprobación | Resultado |
| --- | --- |
| Backend con MongoDB real aislado | 65 casos aprobados, ninguno omitido |
| Ruff y formato del backend | Correctos: 11 archivos Python |
| Cobertura Python, sin ramas | 458/479 líneas, 95,615866 %, 96 % redondeado |
| Frontend: API / sesión / vistas | 11 + 12 + 8 = 31 pruebas aprobadas |
| ESLint y Prettier del frontend | Correctos |
| Cobertura de líneas de todo `frontend/src` | 162/165 = 98,18 % |
| Cobertura de ramas del frontend | 171/174 = 98,27 % |
| Build Vite y build Docker | Correctos; JS 101,79 kB, 38,95 kB gzip |
| Workflow y configuración Compose | Actionlint sin errores; Compose válido |
| Auditoría de candidatos y exclusiones | Sin secretos locales detectados; archivos locales excluidos |

Las pruebas de API del frontend comprueban payloads, ausencia de cookies,
Bearer en perfil, catálogo dinámico, 401/409/422/503, red y respuesta inesperada.
Las de sesión comprueban login/logout, recarga, timer de expiración, 401,
reintento, login incompleto/fallido, respuestas tardías y guards. Las de vistas,
con Vue Test Utils y happy-dom, prueban el flujo completo, cambio de asignatura,
catálogo vacío/no disponible, registro duplicado, credenciales incorrectas,
perfil inválido/no disponible y redirección al caducar. Se conserva el aviso
conocido de Starlette/TestClient sobre HTTPX en la suite backend.

Además se ejecutó un navegador Edge real sin interfaz contra otra instancia
temporal de FastAPI y MongoDB, con el frontend construido servido por Nginx.
Se verificaron registro, login incorrecto/correcto, perfil, logout, recarga,
duplicado, token alterado rechazado por FastAPI, ausencia de almacenamiento
persistente y CORS. Se inspeccionaron capturas de escritorio y móvil de 390 px:
sin desbordamiento horizontal ni errores JavaScript. El usuario de prueba
existió solo en MongoDB temporal en memoria; los proyectos temporales se
retiraron. Esta comprobación de navegador no está incorporada a la CI.

### Resumen de las 65 pruebas existentes del backend

Los casos parametrizados cuentan por separado; no son 65 funciones. El archivo
`tests/conftest.py` proporciona fixtures de MongoDB autenticado, base aleatoria
por prueba, seed y TestClient, pero no contiene casos adicionales.

| Archivo | Funcionalidad | Casos |
| --- | --- | ---: |
| `backend/tests/test_auth.py` | Registro persistente, normalización, Argon2, duplicados, concurrencia, entradas inválidas sin reflejar contraseña, pertenencia del nivel y límites de contraseña | 16 |
| `backend/tests/test_auth.py` | Igualdad del rechazo de credenciales para usuario conocido/desconocido | 1 |
| `backend/tests/test_auth.py` | Token ausente/malformado, 16 variantes firmadas inválidas y token de usuario eliminado | 18 |
| `backend/tests/test_auth.py` | Catálogo, cinco colecciones, OpenAPI, CORS y health disponible/no disponible | 2 |
| `backend/tests/test_auth.py` | Seed idempotente, conservación de datos y detección de colisiones antes de escribir | 2 |
| **Subtotal integración** | **MongoDB real aislado; health no disponible simulado por monkeypatch** | **39** |
| `backend/tests/test_models.py` | Catálogo y banco inicial, BSON, IDs globales y pertenencia académica | 2 |
| `backend/tests/test_models.py` | Doce formas inconsistentes de actividad, lectura/cloze, opciones y ejemplos duplicados | 14 |
| `backend/tests/test_models.py` | Ciclo del test, estadísticas, pareja prompt/versión y fechas con zona horaria | 2 |
| `backend/tests/test_models.py` | Secretos cortos/marcadores/ausentes y cuatro orígenes CORS inválidos | 8 |
| **Subtotal modelos/configuración** | **Sin necesidad de MongoDB** | **26** |
| **Total** | | **65** |

Quedan 21 líneas Python contables sin ejecutar: URI Mongo inválida, error de
creación concurrente de colección, errores de Mongo durante startup/handler,
cinco rechazos específicos de modelos y caminos alternativos/CLI del seed.
La comprobación de conservación de `Tests` usa una colección vacía, no un
intento histórico completado. Los modelos de ejercicios se validan, pero todavía
no hay motor de tests ni funcionalidades de ejercicios. No se mide cobertura
de ramas Python, carga, rendimiento, calidad pedagógica, Docker o seguridad
exhaustiva. En frontend quedan sin cubrir el montaje de `main.js` y la validación
preventiva de nombre/selección académica en el submit; el resto de límites se
completa con validación nativa y del backend. Los porcentajes no equivalen a
porcentaje de requisitos ni demuestran ausencia de defectos.

### Arranque y prueba manual en Windows

En este equipo, con Docker Desktop instalado, desde PowerShell:

```powershell
Set-Location 'E:\ehu\OneDrive - UPV EHU\TFG\tfg-english-app'
$env:PATH = "$env:LOCALAPPDATA\Programs\DockerDesktop\resources\bin;$env:PATH"
docker desktop start
if (-not (Test-Path -LiteralPath .env)) { .\scripts\setup-env.ps1 }
docker compose -f docker-compose.yml -f .tools/compose.ca.yml --profile tools up -d --build --wait
docker compose exec -T backend python -m app.seed
```

El seed puede repetirse sin borrar datos existentes. En una red sin necesidad
de la CA local, usar `docker compose --profile tools up -d --build --wait`.
El override de CA es propio del equipo y no estará en un clon nuevo.

- Frontend: `http://localhost:5173`.
- API/OpenAPI: `http://localhost:8000/docs`.
- Mongo-express opcional: `http://localhost:8081`, con sus credenciales de `.env`.

Crear una cuenta con email nuevo y contraseña de 12-128 caracteres; seleccionar
Inglés y el curso recibido del catálogo; verificar la confirmación en login;
iniciar sesión y comprobar el nombre; cerrar sesión e intentar acceder a
`/bienvenida`. Recargar bienvenida también debe devolver al login. Un email
duplicado o contraseña incorrecta deben mostrar errores comprensibles.

`docker compose down` conserva MongoDB. No usar `down -v` para el cierre normal.
Al modificar código servido por Docker, reconstruir el frontend; `npm run dev`
permite desarrollo con Vite si se instala Node 24 y dependencias para ese sistema.

### Límites y comprobaciones remotas pendientes

La aplicación completa se dejó arrancada localmente con backend, frontend,
MongoDB y mongo-express. No se publicó código ni se modificaron configuraciones
externas. Permanecen pendientes una ejecución real de `TrAIner CI`, transferencia
de ambos artefactos, importación de XML/LCOV, Quality Gate y decoración de PR.
Solo después deberán configurarse checks obligatorios, incluyendo el nuevo
`Frontend checks`. El plan de Sonar debe confirmarlo el autor.

No hay refresh token, revocación, recuperación de contraseña ni limitación de
intentos; la sesión en memoria es deliberada para este incremento. JavaScript
no aporta comprobación estática de tipos. La prueba de navegador se hizo en Edge,
sin auditar todos los navegadores o accesibilidad completa. Node/Nginx usan tags
de imagen mantenidos, todavía sin fijación por digest; no es un despliegue público
ni una configuración de HTTPS. Estas limitaciones no se resuelven añadiendo
funcionalidades fuera del alcance acordado.

### Impacto en la memoria

Permite justificar consumo del contrato REST, carga dinámica del catálogo,
separación de HTTP/sesión/vistas, autenticación y navegación privada, aislamiento
de pruebas, proxy local, cobertura por lenguaje y validación incremental tanto
de lógica como de interacción real con FastAPI/MongoDB.

## 2026-10-14 — Cierre del primer frontend: contraseña y responsive

### Objetivo y cambios

Cerrar la revisión de Register, Login, Bienvenida y Logout sin incorporar nuevas
funcionalidades. Al iniciar, Git seguía en `main`, con el backend/frontend sin
versionar y los cambios locales de CI anteriores pendientes; se conservaron.

- Register deja de mostrar permanentemente los requisitos de contraseña.
  El aviso aparece al abandonar el campo con un valor inválido o intentar
  enviar, tanto por el evento HTML `invalid` como por el handler `submit`.
  Desaparece al corregir la contraseña; si vuelve a quedar inválida mientras
  se edita, espera otra salida del campo o intento de envío.
- Se mantienen `required`, `minlength=12` y `maxlength=128`, más comprobación
  explícita en submit para impedir peticiones inválidas aunque se eluda HTML.
  Se cuentan caracteres Unicode sin recortar espacios. No se altera el contrato
  ni la validación de FastAPI. El borrado de la contraseña tras una petición
  restablece el estado de interacción, evitando un aviso vacío involuntario.
- El error inline tiene `role=alert`, asociación condicional mediante
  `aria-describedby`, `aria-invalid` y borde de error. Al corregirlo se retiran
  esas asociaciones, sin dejar referencias a un elemento inexistente.
- En la revisión inicial no había desbordamientos con textos habituales, pero
  a 768 px la columna de introducción quedaba en 292 px. Hasta 900 px se usa
  ahora una columna centrada de hasta 430 px; se oculta la tarjeta decorativa.
  En escritorio se mantienen las dos columnas y el formulario de 430 px.
- Se limita la anchura del formulario, se permite contraer las columnas de
  selects y se envuelven nombres/emails largos en Bienvenida. Se conservan
  colores, tipografía y espaciado de la estética existente, sin ocultar
  desbordamientos mediante recortes de la página.

### Comprobaciones locales

Se añadieron siete casos de vistas: aviso diferido al blur, corrección y nueva
edición, invalid nativo, bloqueo de tres contraseñas inválidas (vacía, corta y
129 caracteres), y aceptación de los límites 12/128 conservando espacios.

| Comprobación | Resultado |
| --- | --- |
| Frontend: API / sesión / vistas | 11 + 12 + 15 = 38 pruebas aprobadas |
| Cobertura de líneas JS/Vue | 175/178 = 98,31 % |
| Cobertura de ramas JS/Vue | 186/189 = 98,41 % |
| ESLint / Prettier | Sin errores |
| Build Vite | Correcto; JS 102,19 kB, 39,08 kB gzip |
| Backend con MongoDB real aislado | 65 pruebas aprobadas, ninguna omitida |
| Cobertura backend, sin ramas | 458/479 = 95,615866 %, mostrado como 96 % |
| Ruff y formato del backend | Correctos: 11 archivos Python |

Se ejecutaron comprobaciones automatizadas en Edge real a las tres anchuras
solicitadas, con catálogo y sesión simulados para revisar interfaz sin crear
usuarios en la BD de desarrollo. Se inspeccionaron capturas de las vistas.

| Ventana | Formulario Register/Login | Distribución | Desbordamiento horizontal |
| --- | ---: | --- | --- |
| 375 px | 335 px | Una columna | Ninguno |
| 768 px | 430 px | Una columna centrada | Ninguno |
| 1440 px | 430 px | Dos columnas | Ninguno |

Las comprobaciones incluyen ausencia inicial del aviso, blur inválido, envío
con Enter/clic bloqueado por HTML, desaparición al corregir, Login, Bienvenida,
Logout y nombres/emails largos. No hubo controles fuera del viewport ni errores
JavaScript. Los casos de navegador y capturas quedan en `.tools/`, excluidos
de Git; los siete tests de vistas sí se incluyen en la suite habitual de CI.

El servidor de revisión temporal se reinició para evitar resultados de CSS
obsoleto: los cambios del host Windows no siempre disparan HMR en el contenedor.
Se verificó explícitamente que a 768 px formulario e introducción estén alineados
y midan 430 px. La instancia MongoDB aislada se retiró al terminar. Se reconstruyó
el frontend servido por Compose para que los cambios sean visibles en puerto 5173.

### Archivos y límites

Archivos de este ajuste: `frontend/src/views/RegisterView.vue`,
`frontend/src/styles.css`, `frontend/tests/views.test.js` y este registro.
No se cambiaron backend, dependencias, workflows, README ni reglas AGENTS.
No se crearon ADR, ramas, commits ni configuraciones remotas.

Se mantiene el aviso conocido de Starlette/TestClient. La cobertura no implica
validación visual de todos los navegadores: la revisión responsive se hizo en
Edge, y los tests DOM no miden geometría CSS. La integración real de estos cambios
en GitHub Actions y Sonar sigue pendiente de una publicación y ejecución remota
por parte del autor. Permanecen sin cubrir el montaje de `main.js` y parte de
la validación preventiva de nombre/selección académica en Register.

## 2026-11-03 — Segundo incremento: práctica y corrección determinista

### Objetivo e implementación

El alumno autenticado puede elegir un tema de su curso, preparar hasta diez
preguntas fill_blanks, revisarlas en un modal, entregar incluso respuestas
vacías y consultar el resultado persistido. No se incorporan LLM, nuevas
colecciones, dependencias, prompts, historial ni servicios cloud.

Se añaden tres rutas con `current_user`: POST `/tests`, GET `/tests/{test_id}`
y POST `/tests/{test_id}/respuestas`. Crear un test deriva asignatura y nivel
del perfil autenticado, valida la pertenencia del tema y consulta el banco con
las tres referencias. GET y entrega filtran por `_id` y `usuario_id`; un test
ajeno devuelve el mismo 404 que uno inexistente. Un ID mal formado devuelve 422.
Los identificadores de ruta se validan como strings hexadecimales y se convierten
a ObjectId dentro del endpoint: FastAPI no admite directamente el tipo BSON
arbitrario como parámetro de ruta, aunque los modelos privados sí lo admiten.

### Banco, copia y trazabilidad

`SolvedExample.uso_practica` vale false por defecto: no se asume que un futuro
ejemplo few-shot sea un ejercicio para alumnos. Los diez ejemplos originales
del seed se marcan true. Para bancos antiguos, el seed habilita únicamente
ejemplos con los IDs originales, sin marca previa y preguntas idénticas al
contenido inicial. No sobrescribe contenido editado ni una exclusión explícita.
No modifica documentos de Tests; se comprobó con un intento completado no vacío.

Se eligen, en orden del banco, hasta diez preguntas fill_blanks de ejemplos
habilitados y frases independientes. Se mantiene un único objetivo por intento:
el del primer ejemplo elegible. No hay aleatorización ni textos compartidos.
Sin ejercicios elegibles se devuelve 404 con un mensaje específico.

Cada pregunta y solución se copia profundamente a `preguntas_generadas` de Tests.
Los IDs se reasignan q1...qN para evitar colisiones entre ejemplos. Se guardan
`origen=banco` y `origenes_preguntas`: ID nuevo, banco, ejemplo e ID original.
Los nuevos campos tienen defaults compatibles con documentos previos. La copia
permite corregir aunque se edite o elimine el banco; esto se prueba expresamente.
La configuración de MongoDB sigue dependiendo de variables de entorno.

### Corrector y privacidad

`practice.grade` es una función sin acceso a MongoDB ni LLM: acepta preguntas
y respuestas, elimina espacios exteriores en ambos lados y utiliza casefold
solo si `sensible_mayusculas=false`. Compara con todas las alternativas aceptadas;
no altera espacios interiores, puntuación ni realiza corrección aproximada.
Vacío o solo espacios cuenta como incorrecto. Se exige exactamente una respuesta
por pregunta; omisiones, duplicados, desconocidos y campos como es_correcta
aportados por el cliente se rechazan con 422.

La persistencia valida el documento completado y realiza un reemplazo atómico
filtrado por propietario y `estado=pendiente`. Solo una entrega concurrente
puede completarlo; las demás reciben 409. No necesita transacciones ni un estado
intermedio en_evaluacion. Se almacenan respuestas originales, aciertos, total
y fecha de resolución; la puntuación pública es 10 * aciertos / total.

Los esquemas públicos enumeran campos permitidos; no serializan directamente
los documentos privados. Mientras esté pendiente se devuelven enunciados e IDs,
sin soluciones; tras completar, se incluyen alternativas aceptadas, respuestas
y corrección. El corrector no depende del origen, por lo que podrá recibir
preguntas fill_blanks generadas por IA con el mismo esquema, sin implementar
esa generación en este incremento.

### Frontend

Bienvenida incorpora Practicar inglés; `/practicar` filtra los temas del catálogo
por el perfil del alumno. `/tests/:id` carga el intento desde la API, muestra los
inputs sin required y permite revisar antes de entregar. El diálogo nativo
muestra recuento, preguntas, respuestas y pendientes; permite volver conservando
lo escrito o confirmar. No envía nada al abrirlo. Las acciones se deshabilitan
mientras se entrega. Un fallo de red conserva respuestas y permite reintentar;
un 409 vuelve a consultar el estado persistido.

El resultado muestra puntuación, aciertos, errores y soluciones por pregunta.
`auth.authenticated` facilita las nuevas peticiones sin exponer el token en el
estado ni persistirlo; gestiona 401 y descarta respuestas de sesiones cerradas.
Los mensajes de práctica distinguen 404/409/422 de errores de registro/login.
Se mantienen guards y expiración; recargar sigue perdiendo la sesión. No hay
autoguardado de borradores ni listado histórico. Dentro de una sesión, volver
desde la selección al test mediante Atrás recupera el resultado con GET.

### Archivos principales

- Backend: main.py, models.py, schemas.py, seed.py y nuevo app/practice.py.
- Frontend: api.js, auth.js, router.js, styles.css, WelcomeView.vue y nuevas
  vistas PracticeView.vue y TestView.vue.
- Pruebas: nuevo backend/tests/test_practice.py, nuevo
  frontend/tests/practice.test.js y ampliación de frontend/tests/api.test.js.

### Resultados locales reales

| Comprobación | Resultado |
| --- | --- |
| Backend | 82 pruebas aprobadas: 65 anteriores y 17 nuevas |
| Cobertura backend de líneas, sin ramas | 579/605 = 95,70 %, mostrado como 96 % |
| Ruff y formato | Correctos, 13 archivos Python |
| Frontend | 48 pruebas aprobadas: 38 anteriores y 10 nuevas |
| Cobertura frontend de líneas | 98,17 % |
| Cobertura frontend de ramas | 96,04 % |
| ESLint, Prettier, build Vite y build Docker | Correctos |
| Workflow | Actionlint correcto; no se modificó la configuración de CI |

Los nuevos casos cubren privacidad, autenticación, propietario, respuestas
inválidas/vacías, corrección sensible/insensible a mayúsculas, alternativas,
persistencia tras eliminar el banco, doble entrega concurrente, opt-in,
colisiones de IDs y seed repetido con un test completado. Vue prueba selección
del curso, confirmación/cancelación, respuestas vacías, resultados guardados,
ausencia de ejercicios, reintento y 401; el cliente HTTP comprueba URL, JSON,
Bearer y mensajes de práctica.

Se verificó además con Edge real, Nginx, FastAPI y MongoDB temporal aislado:
selección, modal, cancelación conservando respuesta, entrega de una respuesta
correcta y nueve vacías, puntuación 1/10 y recuperación del resultado al volver.
No hubo errores JavaScript ni desbordamiento de resultados a 375, 768 y 1440 px.
El primer intento de comprobación recargaba la aplicación al abrir la URL del
test y perdía el JWT en memoria; se corrigió el procedimiento a navegación SPA,
manteniendo la política de sesión acordada. No se interpreta esto como un fallo
de persistencia: la prueba de API también verifica el documento en MongoDB.

Los proyectos temporales trainer-increment-tests y trainer-increment-ui se
retiraron; las cuentas de navegador existieron solo en MongoDB temporal. Las
capturas/scripts auxiliares permanecen en .tools, excluidos de Git. Se reconstruyó
la aplicación normal y se ejecutó el seed, preservando datos existentes.
Compose avisó de contenedores de pruebas antiguos del proyecto principal:
no se eliminaron contenedores preexistentes ajenos a esta validación.

### Límites, ejecución y revisión manual

Con Docker Desktop activo, en este equipo:

```powershell
docker compose -f docker-compose.yml -f .tools/compose.ca.yml --profile tools up -d --build --wait
docker compose exec -T backend python -m app.seed
```

Sin la CA local, usar Compose sin el segundo archivo. Entrar en localhost:5173,
iniciar sesión, pulsar Practicar inglés, elegir Present Simple y Empezar test.
Completar alguna pregunta, abrir Revisar y entregar, comprobar el resumen y
volver para editar. Confirmar con huecos vacíos, revisar puntuación/soluciones,
volver a temas y pulsar Atrás para consultar el resultado guardado.

Quedan el aviso conocido de Starlette/TestClient y caminos de error de base
de datos, startup y CLI sin cubrir. No se ha hecho auditoría completa de
accesibilidad ni de todos los navegadores. La validación de CI, importación
XML/LCOV y Quality Gate en Sonar siguen pendientes de publicación y ejecución
remota. La selección no adapta dificultad ni excluye ejercicios ya realizados.

No se modificaron dependencias, README, configuración Git ni remotos. La rama
activa encontrada era develop y se mantuvo. No se crearon commits ni se hizo
staging. La estructura existente de CI y Sonar incluye automáticamente los
nuevos módulos y pruebas; no se realizaron cambios externos.

## 2026-11-03 — Un test pendiente por usuario y tema

### Regla y diseño

Se permite como máximo un documento con estado pendiente para cada pareja
usuario_id/tema_id. Otros temas y usuarios son independientes y pueden tener
sus propios pendientes. Los completados quedan fuera de esta restricción.
No se añade autoguardado, historial ni integración LLM.

`pending_user_topic_unique` es un índice único compuesto en esos dos campos,
con `partialFilterExpression={estado: pendiente}`. La comprobación previa en
POST /tests mejora el mensaje, pero la garantía concurrente depende del índice:
DuplicateKeyError se traduce a 409 y no genera otro documento.

Antes de crear el índice, la inicialización agrupa pendientes por usuario y
tema, conserva el más antiguo por fechas.generacion y _id y elimina únicamente
los duplicados que sigan pendientes. El filtro de eliminación también exige
estado pendiente para proteger un intento completado durante la migración.
La operación es idempotente y no cambia ni sobrescribe completados. Si otro
proceso antiguo crea duplicados durante la instalación del índice, su creación
fallará y el backend no arrancará sin la restricción; en la primera actualización
deben detenerse los escritores antiguos. Compose recrea el backend local.

### API y concurrencia

- GET `/tests/pendiente?tema_id=...`: autenticado, valida que el tema pertenece
  al curso del alumno y devuelve su pendiente usando el DTO público sin
  soluciones, o null si no existe. Se registra antes de la ruta dinámica por ID.
- POST `/tests`: devuelve 409 si ya hay pendiente, incluida la carrera entre
  peticiones que habían superado simultáneamente la comprobación previa.
- DELETE `/tests/{test_id}`: autenticado y limitado al propietario. El borrado
  es una única operación condicional por ID, usuario y estado pendiente.
  Devuelve 200 con descartado=true, 404 para inexistente/ajeno y 409 si el estado
  ya no permite descartar. Nunca borra por tema de forma indiscriminada.
- GET `/tests/{test_id}` continúa recuperando la misma copia de preguntas,
  sin crear documentos ni devolver respuestas parciales de un pendiente.

La entrega existente también utiliza una condición estado=pendiente. Si compite
con el descarte, o bien se elimina el pendiente, o bien queda completado y el
descarte falla; un resultado completado no se elimina. CORS incorpora DELETE,
manteniendo los mismos orígenes locales explícitos.

### Vue

Al cambiar el tema se consulta el pendiente. Mientras no haya respuesta válida,
se bloquea crear. Si existe se ofrecen Continuar test y Descartar y empezar otro.
Continuar navega a su ID y la vista existente consulta las mismas preguntas con
campos vacíos. No se restauran borradores.

Descartar abre un diálogo de confirmación. Cancelar no envía DELETE; confirmar
elimina el ID concreto y solo después solicita crear otro. Se bloquean acciones
mientras se procesa. Si otra pestaña crea un pendiente y POST devuelve 409, se
consulta de nuevo y se ofrece continuar. Los errores al consultar/eliminar se
muestran y permiten reintentar sin crear a ciegas. Las consultas tardías de un
tema anterior se ignoran mediante una versión local de selección.

El borrado y la creación son dos peticiones, no una transacción: si se descarta
correctamente pero falla preparar el nuevo test (red o banco sin ejercicios),
puede quedar sin pendiente. El usuario puede reintentar crear; el índice sigue
evitando duplicados. Nunca se sustituye otro pendiente sin nueva confirmación.

### Pruebas y comprobaciones locales

| Comprobación | Resultado |
| --- | --- |
| Backend | 87 pruebas aprobadas, cinco nuevas sobre las 82 previas |
| Cobertura backend, líneas sin ramas | 610/636 = 95,91 %, mostrado como 96 % |
| Frontend | 55 pruebas aprobadas, siete nuevas sobre las 48 previas |
| Cobertura frontend de líneas | 97,52 % |
| Cobertura frontend de ramas | 95,06 % |
| Ruff y formato Python | Correctos, 13 archivos |
| ESLint y Prettier | Correctos |
| Build Vite y Docker | Correctos |
| Workflow y diff | Actionlint y git diff --check sin errores |

Backend comprueba continuar con el mismo ID sin crear, descarte, protección de
completados, pendientes en temas distintos, separación por alumno, autenticación,
IDs inválidos, limpieza de duplicados anteriores e índice parcial. La prueba
concurrente fuerza cuatro peticiones a llegar a insert_one antes de liberar
ninguna: una crea y tres reciben 409 por el índice real. Otra prueba enfrenta
entrega con descarte y comprueba que un completado nunca desaparece. Se adaptó
el caso anterior de selección de banco para descartar su pendiente entre nuevas
creaciones, respetando la nueva regla.

Vue comprueba continuar desde cero, cancelación y confirmación del descarte,
orden DELETE antes de POST, fallos de descarte/consulta, conflicto de otra pestaña,
cambio rápido de tema y métodos HTTP autenticados. Edge real contra Nginx,
FastAPI y MongoDB temporal confirmó mismo ID/preguntas, borrador no restaurado,
cancelación sin borrado, nuevo ID tras descarte y entrega posterior. No hubo
desbordamiento a 375 px en esa comprobación. Los proyectos temporales de pruebas
y navegador se retiraron sin tocar la BD de desarrollo.

### Archivos, operación y límites

Backend: app/database.py, app/practice.py, app/main.py y tests/test_practice.py.
Frontend: src/api.js, src/views/PracticeView.vue, tests/api.test.js y
tests/practice.test.js. Se actualiza este devlog. No se cambian dependencias,
colecciones, modelos, README ni configuración remota.

La aplicación normal se reconstruyó para instalar la restricción y servir la
nueva interfaz. Para probar: iniciar un test, volver a elegir tema, seleccionar
el mismo y continuar; después volver al tema, cancelar un descarte y finalmente
confirmarlo. La nueva URL debe tener otro ID. Tras completar el test, seleccionar
el tema permite crear otro y DELETE del completado debe responder 409.

Continúan pendientes la ejecución remota de CI/Sonar y el aviso conocido de
Starlette/TestClient. No se promete recuperar respuestas parciales. Se conservó
develop como rama activa; no se realizaron staging, commits ni operaciones sobre
historial, ramas o remoto. Los cambios del incremento anterior siguen pendientes
de versionado y se han preservado.

## 2026-11-04 — Borrador de respuestas guardado únicamente por blur

### Objetivo y modelo

Guardar una respuesta al abandonar su campo y recuperarla al continuar el mismo
test pendiente. Se reutiliza el documento Tests y su _id, sin nuevas colecciones
ni creación de intentos durante el guardado. No hay debounce, throttle, intervalos,
guardado periódico, listeners de salida ni espera forzada al cerrar/navegar.

Se añade `respuestas_borrador`, una lista de DraftAnswer con pregunta_id y
respuesta_dada, independiente de respuestas_alumno y de su corrección. Su default
es una lista vacía para leer documentos anteriores sin migración. La validación
privada comprueba preguntas existentes, IDs no duplicados y ausencia de borrador
en completados. AnswerInput reutiliza DraftAnswer sin permitir es_correcta ni
campos adicionales; mantiene el límite de 10 000 caracteres y acepta vacío.

### Endpoint y actualización atómica

PATCH `/tests/{test_id}/borrador` usa current_user, comprueba propietario,
estado pendiente y pertenencia de pregunta_id. IDs inválidos o respuestas
inválidas devuelven 422; ajenos/inexistentes, 404; completados, 409. CORS añade
PATCH sin ampliar los orígenes locales.

La actualización utiliza un pipeline atómico de MongoDB: sobre el array actual,
filtra únicamente la respuesta del ID indicado y añade su valor nuevo. No
sustituye el documento ni las demás respuestas y no usa upsert. Los valores se
envuelven en $literal y los IDs no se interpolan como rutas de campos MongoDB.
Así se admiten textos que comiencen por '$' y se evitan colisiones con sintaxis
de operadores. matched_count permite repetir el mismo valor sin devolver un
error falso por falta de cambios. El endpoint devuelve solo la respuesta guardada.

La condición de escritura repite _id, usuario_id y estado pendiente: un guardado
que haya leído antes de la entrega no puede recrear el borrador después. GET
por ID y GET pendiente devuelven el borrador sin soluciones. Al entregar se
utilizan exclusivamente las respuestas recibidas en la entrega y se elimina
el campo del documento persistido mediante el reemplazo condicional existente.
El DTO público de un completado devuelve una lista de borrador vacía.

### Vue y eventos

TestView inicializa campos y referencia de último valor guardado desde el DTO.
Solo @blur solicita guardar: cargar, escribir, abrir el resumen o navegar por
código no inicia una petición de guardado. Un clic que abandone el input sí
puede provocar su blur normal. No hay lógica especial de salida de página.

Cada blur captura el valor exacto, conservando espacios. Las operaciones de la
misma pregunta se encadenan en una cola de promesas, sin temporizadores; al
ejecutarse se comparan con el último valor confirmado. Repetir un blur sin
cambios no envía otra petición. La cola evita invertir el orden de cambios
rápidos y permite volver al valor anterior mientras había otro guardado en curso.
Las preguntas distintas pueden guardarse independientemente.

La respuesta del servidor solo actualiza la referencia guardada: nunca reemplaza
lo que el alumno sigue escribiendo. Un fallo muestra un aviso discreto por
pregunta, sin deshabilitar el formulario; otro blur puede reintentar. No hay
reintentos automáticos. Se mantienen las protecciones de sesión y los 401 siguen
cerrando una sesión inválida. Se ignoran resultados de cargas de otro ID.

La entrega no espera las colas ni combina valores con el borrador: toma siempre
el contenido actual del formulario. Los trabajos que no han empezado se omiten
si el test está enviándose o ya no está pendiente; los que estaban en vuelo
quedan sujetos a la condición de estado en MongoDB. Sus respuestas tardías no
restauran inputs ni avisos tras mostrar el resultado.

La selección de temas ahora informa de que Continuar recupera las respuestas
guardadas. Continuar, descartar y completar conservan los endpoints y restricciones
de pendientes únicos del incremento anterior.

### Pruebas locales realizadas

| Comprobación | Resultado |
| --- | --- |
| Backend | 98 casos aprobados: 87 anteriores + 11 nuevos |
| Cobertura backend de líneas, sin ramas | 631/659 = 95,75 %, mostrado como 96 % |
| Frontend | 62 casos aprobados: 55 anteriores + 7 nuevos |
| Cobertura frontend de líneas | 97,47 % |
| Cobertura frontend de ramas | 92,79 % |
| Ruff / formato Python | Correctos, 13 archivos |
| ESLint / Prettier | Correctos |
| Build Vite / Docker | Correctos |
| Workflow / diff | Actionlint y git diff --check correctos |

Backend prueba guardar, modificar, vaciar, repetir, leer un documento antiguo,
recuperar el mismo ID, no crear documentos, conservar otras respuestas concurrentes,
textos con '$', aislamiento, autenticación, preguntas inválidas y completados.
La entrega se prueba con respuestas diferentes del borrador y confirma que el
campo desaparece. Una carrera aleatoria y otra forzada retrasan PATCH hasta
después de completar el test: el tardío recibe 409 y no modifica el resultado.

Vue comprueba ausencia de guardado por carga/escritura/navegación sin blur,
repetición de blur sin cambios, guardado de vacío, avisos y reintento, orden por
pregunta y entrega actual sin esperar un PATCH pendiente. El cliente HTTP
comprueba PATCH, URL, Bearer y payload de una sola pregunta.

Se ejecutó Edge real sobre Nginx, FastAPI y MongoDB temporal aislado: escribir
no genera PATCH, abandonar el campo sí; continuar recupera dos respuestas del
mismo test; un fallo simulado de guardado avisa pero permite entregar un valor
actual diferente del borrador. Se verifican la corrección de ese valor, borrador
público vacío tras completar, PATCH posterior rechazado con 409 y ausencia de
desbordamiento a 375 px. Los proyectos temporales se retiraron sin modificar
datos de desarrollo; scripts auxiliares quedan en .tools, excluidos de Git.

### Archivos y límites

Backend: app/models.py, app/schemas.py, app/practice.py, app/main.py y
tests/test_practice.py. Frontend: src/api.js, src/views/TestView.vue,
src/views/PracticeView.vue, tests/api.test.js y tests/practice.test.js.
Se actualiza este registro y se reconstruye la aplicación local en puerto 5173.
No se cambia el seed, la generación de preguntas, dependencias ni README.

Se acepta perder un cambio si se cierra antes de terminar su petición. No hay
indicador de durabilidad antes de la confirmación HTTP ni bloqueo al salir.
Si distintas pestañas modifican la misma pregunta, gana la última escritura
procesada por el servidor; no se introduce edición colaborativa ni versionado.
La sesión sigue en memoria: recargar requiere login, aunque el borrador permanezca
en MongoDB. Continúan el aviso conocido de Starlette/TestClient y la validación
remota pendiente de CI/Sonar. No se hicieron operaciones de staging, historial,
ramas o configuración Git; se mantuvo develop y el trabajo previo sin versionar.

## 2026-11-04 — Corrección P2: conservar blurs en cola si falla la entrega

Se corrige únicamente la pérdida silenciosa identificada en la mini auditoría.
TestView sustituye el descarte de trabajos por `sending=true` por una promesa
que se resuelve al terminar el intento de entrega. La cola de cada pregunta
espera ese resultado: si el test sigue pendiente, continúa en su orden original;
si se completó, omite los trabajos restantes. La entrega sigue usando el formulario
actual y nunca espera las peticiones de borrador.

Los fallos de guardados que estaban en vuelo también esperan el resultado de
entrega antes de decidir si muestran el aviso existente. Así, si ambas operaciones
fallan, el aviso no desaparece silenciosamente; si la entrega termina bien, no
aparece un aviso de borrador sobre un test ya completado. Se mantienen el origen
exclusivo en blur, la comparación con el último valor confirmado y la secuencia
por pregunta. No se añaden temporizadores, reintentos automáticos ni guardados
al navegar. Backend, modelo de datos y protecciones de completados no cambian.

Se añaden cuatro regresiones: entrega fallida con varias versiones en cola
(la última queda confirmada), entrega exitosa sin nuevos PATCH de la cola y
dos combinaciones de fallo de autoguardado, en vuelo o en cola, con aviso y
formulario editable. Las 66 pruebas frontend pasan; ESLint, Prettier, build Vite
y git diff --check son correctos. Cobertura de líneas frontend: 97,78 %;
de ramas: 93,03 %. No se repite la suite backend porque no se modifica su código;
sus 98 pruebas aprobadas corresponden a la ejecución del incremento anterior.

Archivos de esta corrección: frontend/src/views/TestView.vue,
frontend/tests/practice.test.js y este registro. No se modifica README,
dependencias, configuración remota ni Git. CI/Sonar remotos siguen pendientes.

## 2026-11-05 — Incremento 3, fase 1: contratos, ficha educativa y prompt de banco

### Objetivo y límites

Preparar contratos para preguntas compartidas, metadatos de banco, progreso,
trazabilidad y métricas de generación sin conectar esos contratos al motor del
segundo incremento. No se crean colecciones nuevas, migraciones, índices,
reservas, estados preparados, tests mixtos, servicios worker ni llamadas LLM.
No se cambia Docker, dependencias, endpoints, registro, perfil o vistas Vue.

### Reutilización de Prompts

Se conserva PromptDocument, la colección Prompts y su índice compuesto de
asignatura/nombre/tipo/versión. El seed mantiene los dos borradores inactivos y
añade generacion_banco, tipo generacion, versión 1, como única plantilla
operativa en una instalación limpia. Su texto completo está en
backend/seed_data/prompts/generacion_banco.v1.txt, exclusivamente como recurso
de instalación del seed. No es un segundo almacén consultado por la lógica
de generación: app/prompts.py recupera el documento de MongoDB y no dispone
de una plantilla alternativa ni fallback al archivo.

Se usa $setOnInsert: las ediciones y desactivaciones previas se conservan.
Si ya hay otra plantilla activa de generación, la nueva se inserta inactiva;
no se desactiva automáticamente una elección previa. La lectura exige una
única plantilla de generación activa por asignatura y que corresponda a la
familia esperada. Ausencia, ambigüedad, familia distinta o variables inválidas
producen error; no se elige arbitrariamente la versión de mayor número.

La activación no llama al LLM y ninguna ruta actual consume el nuevo prompt.
No se ejecutó el seed contra la base de desarrollo: se probó exclusivamente
en MongoDB temporal. El documento se incorporará al ejecutar posteriormente
el seed actualizado en el entorno que corresponda.

El prompt exige una cantidad exacta de preguntas base, un hueco ___, respuesta
principal incluida en las aceptadas, dos distractores incorrectos, diversidad,
adecuación pedagógica y contenido apropiado para menores. Define JSON estricto,
límites de campos y prohibición de inventar IDs, secuencias, propietarios,
validación, métricas u otros metadatos que asignará el backend. El ejemplo JSON
incluido también se valida contra el contrato real en las pruebas.

La composición utiliza cuatro variables declaradas: tema, nivel_mcer, cantidad
y ficha_educativa. Se rechazan atributos, índices, conversiones y formatos en
placeholders. Solo se interpola una vez, sin reinterpretar llaves contenidas
en la ficha. La asignatura de consulta se valida como ObjectId.

### Contenido y contratos

Se añade la ficha content/ingles/present-simple/A1/v1.md dentro del backend:
afirmativa de verbos léxicos, hábitos/rutinas, concordancia, -s/-es/-ies y have/has;
objetivos, ejemplos, errores frecuentes, exclusiones y criterios de distractores.
A1 representa dificultad objetivo, no una equivalencia con 1.º ESO ni un nivel
diagnosticado del alumno. La selección de curso al registrarse se conserva.

app/content.py carga únicamente fichas de un registro explícito del servidor.
No acepta rutas proporcionadas por clientes ni sustituye niveles/versiones
desconocidos por otros. Incluye referencia de versión y SHA-256, validado contra
el texto. read_text normaliza finales de línea para obtener el mismo hash en
Windows y Linux. Las fichas están separadas de la plantilla de generación.

app/bank_contracts.py reutiliza Model/Document, ObjectId BSON, MCER, fechas UTC,
BlankSolution, Question y AIModel. Define:

- Banco y edición, ficha correspondiente y último registro de generación.
- Asignación curricular explícita de asignatura/curso/tema a banco, sin activarla.
- Pregunta base individual, respuesta principal, alternativas y distractores.
- Salida LLM acotada que rechaza campos adicionales y enunciados repetidos.
- Validación estructural separada de revisión pedagógica. Marcar una pregunta
  apta para opción múltiple exige dos distractores y revisión pedagógica.
- Procedencia manual/LLM; el origen LLM requiere modelo, prompt/version,
  referencia de ficha y ID de generación asignado por el backend.
- Cursor independiente por usuario/banco, con versión y contador no negativo.
- Snapshot privado con ID original, banco, secuencia y versión de pregunta.
  Se admiten contratos de ambas modalidades, sin activar su creación o corrección.
- Métricas por intento: modelo, prompt/version, ficha, latencia, tokens de entrada
  y salida, coste estimado USD, preguntas solicitadas/recibidas/válidas y errores
  estructurados. Datos desconocidos son null; no se presentan como coste cero.

Los contadores son enteros estrictos; se rechazan costes negativos/no finitos.
Un intento puede registrar más preguntas recibidas que solicitadas, ya que esa
respuesta incorrecta también debe poder medirse; válidas no supera recibidas.
Los metadatos se serializan a BSON y las respuestas generadas no los controlan.
No se calcula ni estima automáticamente el coste sin proveedor/tarifas definidos.

### Pruebas y comprobaciones locales

| Comprobación | Resultado |
| --- | --- |
| Suite backend completa con MongoDB aislado | 163 aprobadas: 98 previas + 65 nuevas |
| Nuevas pruebas de contratos | 35 casos |
| Nuevas pruebas de ficha/plantilla | 25 unitarias + 5 de integración |
| Cobertura backend de líneas, sin ramas | 848/876 = 96,80 %, mostrado como 97 % |
| Nuevos módulos bank_contracts/content/prompts | 100 % de líneas, no prueba de corrección pedagógica |
| Ruff / formato | Correctos, 19 archivos Python |

Se comprueban preguntas malformadas, límites, normalización de alternativas,
distractores repetidos o aceptados, metadatos LLM prohibidos, procedencia,
snapshots de ambas modalidades, cursores, métricas, hashes, rutas, composición
y cantidad de salida. MongoDB real prueba lectura del texto editado en BD,
ausencia de fallback, conservación de ediciones/desactivaciones, conflictos de
activación y seed concurrente de la misma versión. La suite previa conserva
las comprobaciones de autorización, privacidad, autoguardado y corrección.

Se utilizó el proyecto temporal trainer-phase1-tests y el override local de CA,
sin cambios en archivos Docker ni datos reales. No se repiten tests/lint/build
frontend porque no se modificó frontend. Sigue el aviso conocido de
Starlette/TestClient sobre httpx. CI/Sonar de estos cambios requieren una nueva
ejecución remota; no se ha publicado ni cambiado configuración externa.

### Riesgos y decisiones para la fase 2

Los contratos no validan relaciones contra MongoDB ni crean índices; esas
garantías requieren servicios, migración y pruebas de integración posteriores.
No existe aún asignación operativa curso/tema/banco ni equivalencia MCER global.
La validación estructural no demuestra corrección gramatical o de distractores:
la política de revisión y publicación continúa pendiente.

Sin modificar índices ni introducir transacciones, no se garantiza una única
activación frente a escrituras administrativas o seeds de versiones diferentes
que compitan. Se conserva la seguridad de lectura: cualquier ambigüedad bloquea
su utilización. El seed concurrente de la misma versión sí utiliza el índice
compuesto existente. La estrategia futura de activación debe decidirse antes
de habilitar generación real. También quedan pendientes proveedor, presupuestos,
leases, persistencia histórica de métricas y replica set/reservas atómicas.

### Archivos e impacto en la memoria

Nuevos: app/bank_contracts.py, app/content.py, app/prompts.py, ficha Markdown,
recurso del seed y tests/test_bank_contracts.py y tests/test_prompts.py.
Modificados: app/seed.py, tests/test_models.py, tests/test_auth.py y este registro.
Los tests existentes solo ajustan la expectativa de dos a tres prompts.
No se modifica README ni se realizan operaciones Git de escritura. La edición
previa de .gitignore se conserva sin cambios. Esta fase permite explicar la
separación contenido/plantilla, contratos independientes del proveedor,
trazabilidad reproducible y evolución compatible del motor determinista.

## 2026-11-14 — Fase 1: idioma objetivo en generacion_banco v2

Se añade idioma_objetivo al contrato interno GenerationParameters con valor
predeterminado y único admitido Inglés, reutilizando la etiqueta de la asignatura
del seed. El campo queda disponible para una resolución futura desde asignatura
o banco. Los contratos públicos y las vistas conservan su comportamiento.

La nueva plantilla generacion_banco.v2.txt utiliza la variable para enunciados,
respuesta principal, alternativas y distractores. Conserva las restricciones y
el esquema JSON de v1. La plantilla v1 y sus metadatos originales se mantienen.
El renderizador valida las cuatro variables de v1 y las cinco de v2 según la
versión; rechaza combinaciones incompatibles y versiones todavía no soportadas.

El seed prepara v2 por defecto con ID y fecha propios. $setOnInsert conserva
texto, variables y estado de cualquier documento existente. Si v1 está activa,
v2 se inserta inactiva; si v1 está inactiva y no hay otra generación activa,
v2 puede insertarse activa. Una instalación limpia recibe v2 y los dos borradores.

Para activar v2 en una base con v1 activa, validar primero el documento v2 y
realizar mantenimiento con lectores/escritores de generación detenidos.
Desactivar las plantillas de generación activas de la asignatura, activar
únicamente generacion_banco versión 2 y comprobar que el total activo sea uno
y que load_generation_prompt recupere v2. Durante el intervalo sin plantilla
activa, el cargador rechaza la lectura. Repetir el seed mantiene la elección.
Este procedimiento requiere exclusión de otros administradores; la unicidad
de activación sigue siendo una validación de lectura, sin un nuevo índice.

Validación local: 172 pruebas backend aprobadas, nueve adicionales a las 163
anteriores. Incluyen idioma inglés, sustitución del marcador, v1/v2, variables
por versión, exclusión del idioma de CreateTestRequest, seed repetido con v1
activa/inactiva y activación controlada de v2. Cobertura de líneas sin ramas
857/885 = 96,84 %. Ruff y formato correctos en 19 archivos. Continúa el aviso
conocido de Starlette/TestClient. MongoDB fue efímero en trainer-language-tests;
no se ejecutó el seed ni la activación en desarrollo y no hubo llamadas LLM.

Archivos del ajuste: app/prompts.py, app/seed.py, recurso generacion_banco.v2.txt,
tests/test_prompts.py, tests/test_models.py y los dos documentos de seguimiento.
La fase 2 continúa pendiente. El ajuste documenta la separación entre idioma
objetivo resuelto por backend y variables versionadas de la plantilla.

## 2026-11-16 — Fase 2B: persistencia nueva y ensayo de restauración

### Alcance autorizado y decisiones

El desarrollador confirma que la base anterior solo contiene datos de prueba
y autoriza omitir su migración. Se implementa en bases aisladas un banco por
tema curricular y dificultad MCER, sin ediciones del banco. ADR-009 y ADR-010
registran el alcance aplicado y sustituyen para el MVP las propuestas ADR-002
y ADR-008, conservando su historial. Replica set y reserva secuencial siguen
pendientes; se mantiene la topología standalone existente.

### Modelo y flujo implementados

Bancos se añade a las cinco colecciones anteriores. Su clave única es
(tema_id, nivel_mcer_objetivo). El contrato conserva código de contenido,
referencia de ficha/version/hash, publicado_hasta y última métrica opcional.
BancoEjercicios contiene diez documentos individuales del seed, con banco_id,
secuencia única por banco, versión de pregunta, enunciado, principal, solución,
procedencia manual y validación. Las preguntas iniciales no reciben distractores
inventados; aún no se presentan como opción múltiple.

El tema Present Simple declara A1 como dificultad objetivo explícita de ese
contenido. El backend valida el tema contra asignatura y curso del perfil y
selecciona exclusivamente su banco MCER configurado. No se introduce una
equivalencia global curso/MCER ni se evalúa el nivel individual del alumno.
La práctica usa las primeras hasta diez preguntas revisadas y publicadas,
ordenadas por secuencia. No hay consumo ni cursor operativo; puede haber
repetición entre intentos, como antes de la fase 3.

Cada intento copia enunciados y soluciones con ID global de pregunta; su
procedencia conserva banco, ID original, secuencia y versión. QuestionOrigin
anterior y BankQuestionOrigin nuevo conviven en el lector de Tests. Se prueba
recuperar un snapshot anterior con borrador y completarlo tras retirar el banco.
Se conservan autorización por propietario, privacidad y transiciones atómicas
de pendientes, entregas y descartes. La API mantiene el flujo actual de Vue.

El seed inserta preguntas con IDs estables y $setOnInsert antes de publicar el
banco. Repetirlo conserva documentos editados e índices y permite recuperar una
instalación inicial parcial. Una base nueva persiste generacion_banco v2 activa,
las cinco variables y el texto completo; el test consulta el documento real.
Se mantiene la conservación de v1 activa si ya existe. Una base con el array
antiguo o su índice tema_unique se rechaza antes de escribir. No se ejecuta
un borrado, una migración implícita ni un drop de índices contra esa base.

### Copia y restauración ejecutadas

scripts/Test-BackupRestore.ps1 crea un proyecto Compose con nombre único, red y
tmpfs propios usando compose.test.yml. backend/scripts/backup_restore_check.py
prepara mediante FastAPI un usuario aleatorio de ensayo, un test completado y
otro pendiente con borrador. Los nombres de base y el entorno se validan como
exclusivos de prueba. No se consulta MONGODB_URI de desarrollo.

Se ejecutaron mongodump con archive/gzip y mongorestore con remapeo de namespace
a una segunda base vacía. Resultado real: 18 documentos restaurados de seis
colecciones y cero fallos. Antes del lifespan de destino se compararon todos
los documentos e índices con el origen, para no confundir restauración con
recreación posterior de índices por la aplicación. Después se validaron login,
perfil, consulta de ambos tests y entrega del pendiente en la base restaurada.
El origen se volvió a comparar y permaneció idéntico.

Los artefactos privados se conservan en .tools/backup-2bceb32df6fc40d590059907475e60b3,
fuera de Git, con archivo comprimido y estado de verificación. El SHA-256 se
calculó durante el ensayo. Los contenedores/red de ese ensayo se retiraron.
La base de desarrollo quedó intacta; no se arrancó el nuevo backend contra ella.
COPIA_RESTAURACION.md contiene el procedimiento, comandos, límites del dump
lógico y cómo ensayar futuras migraciones y rollback sobre clones.

### Comprobaciones locales efectivas

| Comprobación | Resultado |
| --- | --- |
| Backend completo, MongoDB aislado | 178 casos aprobados |
| Cobertura de backend/app, sin ramas | 865/892 = 96,97 % |
| Ruff y formato Python | Correctos, 21 archivos, incluido el verificador de restauración |
| Frontend | 66 casos aprobados |
| Cobertura frontend | 97,78 % de líneas, 93,03 % de ramas |
| ESLint, Prettier y build Vite | Correctos |
| Backup y restauración reales | Documentos e índices idénticos; flujo FastAPI operativo |

Se adaptaron pruebas del antiguo array al formato individual. Se conserva el
test del modelo legacy para compatibilidad de lectura; la antigua migración
automática de uso_practica se retira al quedar fuera del alcance autorizado.
La suite incluye índices únicos, seed nuevo/repetido/parcial, dificultad exacta,
rechazo sin escrituras de una base vieja con datos o solo con índice antiguo,
privacidad, respuestas y concurrencia. Los siete casos de test_persistence.py
complementan las suites previas. El script de backup se ejecuta como ensayo
separado y no entra en el porcentaje de backend/app.

### Archivos y límites

Backend: bank_contracts.py, models.py, database.py, seed.py y practice.py.
Pruebas: test_models.py, test_auth.py, test_bank_contracts.py, test_practice.py
y nuevo test_persistence.py. Nuevos scripts de ensayo Python y PowerShell.
Documentación: este registro, seguimiento, ADR y COPIA_RESTAURACION.md, con su
excepción en .gitignore. Se mantiene el README y las configuraciones Docker/CI.

La adopción en desarrollo requiere posteriormente una base/instancia nueva con
sus permisos, o una migración aprobada, antes de arrancar el código nuevo. Cambiar
solo MONGODB_DB sobre un volumen existente no provisiona permisos automáticamente.
Los servicios actuales solo crean índices y colecciones al arrancar; el contenido
inicial se carga mediante el comando explícito de seed descrito en el procedimiento.
Continúa el aviso conocido de Starlette/TestClient. No se ha ejecutado CI/Sonar
en remoto ni se han realizado operaciones Git de escritura.

## 2026-11-17 — Fase 3: reserva secuencial y cursor transaccional

### Objetivo y alcance

Reservar hasta diez preguntas publicadas por alumno y banco sin perder preguntas
si falla la creación del intento. Se conservan los contratos públicos, snapshots,
propiedad, borradores y corrector del incremento anterior. No hay preparados,
LLM, reposición automática ni cambios en el contenido inicial de diez preguntas.

### Implementación y decisiones

- Nueva colección Progreso con el contrato BankProgressDocument ya disponible.
  Índice único usuario_id/banco_id; ultima_secuencia_reservada es asignación,
  no número de respuestas correctas ni de preguntas entregadas. version sigue
  siendo la versión contractual, no un contador usado como lock.
- reservations.py concentra la creación del snapshot y la reserva. practice.py
  conserva validación académica y el resto del ciclo. No se acepta usuario_id,
  banco_id, cursor, puntuación o estado desde el JSON público de creación.
- El contador cero se provisiona con $setOnInsert antes de la transacción para
  evitar competir por un upsert dentro de ella. Su existencia no consume preguntas.
  El avance y la inserción del intento se confirman juntos en with_transaction.
- Se lee la publicación y cursor dentro de la misma sesión y se selecciona el
  intervalo [cursor+1, min(cursor+10, publicado_hasta)]. El bloque final puede
  tener menos de diez preguntas, conforme al nuevo alcance aprobado. Un hueco
  o pregunta publicada sin revisar devuelve 503 sin saltarla ni avanzar.
- Retomar, guardar borrador y entregar no cambian Progreso. Descartar elimina
  únicamente el pendiente propio; su cursor permanece consumido, incluso al
  reiniciar el backend. El índice parcial de un pendiente por alumno/tema sigue
  siendo la restricción global, además del cursor independiente por banco.
- Agotamiento: POST /tests devuelve 409 y «Has agotado las preguntas publicadas
  de este banco», conservando el progreso. Se ajusta PracticeView.vue porque
  su comprobación posterior de pendientes limpiaba ese mensaje. Se conserva el
  conflicto de otra pestaña que sí encuentra un pendiente que continuar.

### Consistencia y compatibilidad con 2B

ADR-003 y ADR-007 pasan a implementados localmente para reserva. Se selecciona
replica set de un nodo y transacción corta con snapshot/majority/primario, usando
el PyMongo asíncrono 4.18.2 existente. El callback no tiene llamadas externas.
Se permite que el driver reintente conflictos transitorios y commit de resultado
incierto. Presupuesto CSOT de diez segundos para la fase transaccional y cinco
segundos de max_commit_time_ms. No se implementa compensación del cursor.

Al arrancar, initialize_progress agrega los orígenes de los snapshots 2B por
usuario/banco e inserta solamente claves ausentes con la mayor secuencia. Se hace
antes del saneamiento de pendientes antiguos y de aceptar tráfico. Los intentos
conservan sus documentos completos. Varios intentos 2B que repetían 1–10 inicializan
10, no suman diez por intento. Un pendiente 2B sigue pudiendo retomarse o entregarse.
Los cursores existentes no se resetean al arrancar o repetir el seed.

Límites: los descartes físicos anteriores a fase 3 no se reconstruyen; sin
snapshots identificables se comienza en cero. Las referencias legacy sin secuencia
siguen legibles, pero no permiten inferir el progreso. Revisar la frontera si se
editó contenido 2B con huecos: el máximo considera consumido el prefijo anterior.
La adopción requiere detener escritores antiguos; no se hace en esta tarea.

### Entorno aislado y operación

compose.test.yml usa ahora MongoDB 8.0.15 como replica set autenticado, red
propia, tmpfs y sin puertos publicados. El arranque genera una clave interna
aleatoria fuera del repositorio; el healthcheck autenticado inicia solo un set
no configurado y espera primario. .gitattributes fija LF para el script Bash
montado desde Windows. No se añaden dependencias ni se modifica docker-compose.yml.

compose.replica.yml permite una adopción manual sobre una copia del entorno.
La sintaxis de ambos Compose se validó. El volumen de desarrollo no se abrió,
convirtió ni arrancó. Un standalone no permite nuevas reservas y devuelve 503;
no se incorpora un camino alternativo de dos escrituras no atómicas. La guía
COPIA_RESTAURACION.md explica instalación vacía, restauración de una base 2B en
otro proyecto y precauciones para inicializar los cursores. El overlay en la
instalación de desarrollo continúa pendiente de validación manual.

### Pruebas efectivamente ejecutadas

| Comprobación | Resultado local |
| --- | --- |
| Backend completo, MongoDB replica set aislado | 195 aprobadas, 36,83 s en la ejecución final |
| Cobertura backend/app, sin ramas | 906/938 = 96,59 % de líneas |
| Ruff y formato | Correctos, 23 archivos Python |
| Frontend completo | 67 aprobadas |
| Cobertura frontend | 97,79 % líneas; 93,07 % ramas; 96,19 % sentencias; 98,94 % funciones |
| ESLint, Prettier y build Vite | Correctos |
| Compose de pruebas y overlay replica | Sintaxis válida |
| Backup/restauración real en replica set | 29 documentos, siete colecciones, cero fallos |

Se añaden 17 casos en test_reservations.py y se adaptan pruebas anteriores que
asumían reutilizar las primeras preguntas. El banco sintético de pruebas tiene
20 preguntas, con variantes de 23 y 40 para bloques parciales y regresión.
Se verifican 1–10/11–20, independencia de alumnos/bancos, índice único de Progreso,
reanudación, borrador, entrega, descarte, agotamiento y contenido publicado inválido.
Se prueban reinicios con pendientes/completados 2B y reserva posterior desde 11.

Hay fallos controlados antes del cursor, tras modificarlo y después de insertar
el snapshot, tanto en el primer bloque como tras otro completado: la transacción
real se aborta, conserva el cursor anterior y permite reintentar el mismo bloque.
Otro caso inyecta TransientTransactionError después de insertar; otro pierde la
respuesta de un commit real e inyecta UnknownTransactionCommitResult. El driver
reintenta sin duplicar el intento ni consumir dos bloques. Son inyecciones en el
driver, no un corte real de red ni pruebas de failover o caída del nodo.

Cuatro peticiones sincronizadas leen el mismo cursor; solo una crea el pendiente,
las otras reciben 409 y se comprueba que el driver repitió callbacks tras los
conflictos reales de escritura. Otra prueba usa dos instancias de FastAPI contra
la misma base. Las suites anteriores mantienen autorización y privacidad.
Frontend incorpora una regresión para mostrar el agotamiento sin cerrar sesión.

El script Test-BackupRestore.ps1 se repite con contenido sintético ampliado en
su base efímera. Se copian y restauran veinte preguntas, un usuario, dos intentos,
un catálogo, un banco, tres prompts y un Progreso. Antes del lifespan de destino
coinciden todos los documentos e índices, incluido usuario_banco_unique. Después
funcionan login, perfil, resultados, borrador y entrega. El origen sigue idéntico.
Artefactos privados en .tools/backup-cc5a0b02499d4f15b234a68b4210974f, excluidos de
Git; contenedores y red del ensayo retirados. Se conserva la evidencia histórica
de dieciocho documentos de 2B, que corresponde al esquema de aquel momento.

La primera regresión backend detectó cinco expectativas del formato/selección
anterior (colecciones y reutilización de bloques); se adaptaron antes de la suite
final. La nueva prueba Vue tuvo una aserción incorrecta sobre un token que no es
público en auth.state; se corrigió para comprobar la sesión autenticada. La
ejecución final de frontend pasa completa. Persiste la advertencia conocida de
Starlette/TestClient; no se cambian dependencias por ella.

### Archivos, seguimiento y límites pendientes

Backend: database.py, practice.py, nuevo reservations.py. Pruebas: conftest.py,
test_auth.py, test_practice.py, nuevo test_reservations.py. Infraestructura local:
compose.test.yml, nuevo compose.replica.yml y scripts mongo-replica de docker/;
LF específico en .gitattributes. Frontend: PracticeView.vue y practice.test.js.
El verificador Python de backup se adapta a dos bloques. Se actualizan ADR,
esta guía técnica, SEGUIMIENTO_CONTROL_TFG.md y COPIA_RESTAURACION.md.

El seed real sigue ofreciendo diez preguntas: tras reservarlas, incluso si se
descarta el intento, ese alumno agotará el banco hasta una publicación posterior.
La reposición automática, estados preparados, mixtos, LLM y coordinación de lotes
permanecen fuera del alcance. Un único nodo no proporciona alta disponibilidad.
No se ha validado CI/Sonar remoto ni realizado operaciones Git de escritura.
El README y el volumen de desarrollo se mantienen intactos.

Comprobación final: coverage.xml resuelve sus trece archivos de backend/app
desde la raíz del repositorio. Sintaxis Bash, JavaScript del healthcheck y
PowerShell correctas; git diff --check correcto. No se encontraron coincidencias
con los secretos locales en los diecinueve archivos revisados; los artefactos
privados siguen excluidos. Los ADR y SEGUIMIENTO se actualizaron localmente,
pero siguen ignorados por la configuración .gitignore actual del desarrollador,
que no se modifica en esta fase. No hay archivos en staging.

Reproducción de backend desde PowerShell, con Docker Desktop activo:

```powershell
docker compose -p trainer-reservations-tests -f compose.test.yml up --build --abort-on-container-exit --exit-code-from tests --attach tests
docker compose -p trainer-reservations-tests -f compose.test.yml down --remove-orphans
```

En este equipo la construcción usó además `-f .tools/compose.test.ca.yml`, la
configuración local de CA ya existente y excluida. La limpieza retira únicamente
el proyecto de pruebas indicado. Los servicios de desarrollo no se detuvieron.

## 2026-11-17 — Reposición del banco en segundo plano con proveedor inyectable

### Objetivo y decisión de alcance

Continuar desde fase 3 solicitando un lote compartido cuando, tras confirmar una
reserva, quedan veinte o menos preguntas por delante del cursor. Se empieza por
lotes de treinta, con ambos parámetros configurables. El desarrollador indica
expresamente mantener proveedor/modelo pendientes en los ADR, usar la simulación
solo en pruebas y no anunciar una preparación ficticia en el entorno habitual.
No se conecta un servicio externo, no hay consumo de saldo y no se implementan
feedback ni tests preparados. La fase se registra como F4A, no como integración
LLM real terminada.

### Implementación y arquitectura

- generation.py define el puerto GenerationProvider y los contratos internos de
  petición/respuesta. Se inyecta al crear FastAPI. No hay proveedor de respaldo
  ni simulación en app; el único SimulatedProvider está en tests.
- replenishment.py implementa un worker asíncrono del lifespan con cola durable
  embebida en Bancos.reposicion, sin nuevas colecciones ni dependencias. El worker
  procesa un lote a la vez por instancia; distintas instancias se coordinan en
  MongoDB. La petición HTTP solo confirma la reserva y solicita la tarea.
- La condición de encolado compara publicado_hasta con la última secuencia del
  snapshot confirmado. Una actualización condicionada impide reemplazar una tarea
  pendiente/en curso/error por otra solicitud concurrente del mismo banco.
- El job conserva generacion_id, cantidad, intentos y estados pendiente/en_curso/
  error/completada. Un claim atómico asigna token y lease. Por defecto, timeout de
  proveedor de 60 s, lease de 90 s, tres intentos y cinco segundos entre reintentos.
  El lease se valida contra el timeout. El sondeo interno es de un segundo.
- La llamada al proveedor está fuera de las transacciones. Antes de publicar se
  verifica token/estado/vencimiento y referencia educativa; una transacción corta
  guarda nuevas preguntas y extremo publicado. Un worker tardío no puede publicar
  con un token sustituido. No se modifica Progreso ni Tests durante la reposición.
- Si falla el encolado tras el commit, el intento sigue devolviéndose correctamente.
  La solicitud sobre un banco agotado puede recuperar esa solicitud de reposición.
  No se afirma atomicidad entre commit de reserva y encolado posterior.

### Contenido y trazabilidad

Se reutilizan la plantilla activa versionada de Prompts, GenerationParameters y
la ficha cuyo hash/tema/MCER/version figuran en Bancos. El backend resuelve Inglés
como en fase 1. No se escribe una plantilla alternativa en negocio. En las pruebas
se comprueba v2 realmente recuperada y renderizada, no solo una cadena prefijada.

El lote completo pasa el contrato existente: cantidad exacta, un hueco, principal
entre aceptadas, dos distractores diferentes de las soluciones, ausencia de campos
internos y enunciados duplicados. Un lote inválido se rechaza íntegro. Se excluyen
enunciados ya existentes en el banco normalizando espacios y mayúsculas, y las
aceptadas se insertan con secuencias contiguas después de publicado_hasta. Si todas
son repetidas, la tarea falla sin publicar. No se deduplican equivalencias semánticas.

Cada pregunta nueva conserva origen llm y generación/modelo/prompt/ficha; la
versión inicial de pregunta es 1. Se introduce pedagogica=automatica para no
atribuir una revisión humana que no existe. Esta validación NO acredita corrección
gramatical ni calidad pedagógica. No se habilita apta_multiple_choice. La revisión
de aceptación educativa se mantiene pendiente al elegir proveedor y modelo.

ultima_generacion registra métricas del último intento con contexto válido, con
errores seguros. Latencia también para fallos; tokens/coste desconocidos son None.
Se corrigieron advertencias iniciales de serialización construyendo GenerationError
tipado al actualizar las métricas. No se guarda texto de excepciones del proveedor
ni se añade un histórico completo de intentos/costes.

### API, Vue y ausencia de proveedor

Los éxitos de POST /tests mantienen su DTO. Agotamiento devuelve 409 con detail y
codigo: banco_reponiendo, reposicion_fallida, proveedor_no_configurado, banco_agotado
o preguntas_disponibles si una publicación concurrente ya dejó contenido nuevo.
No se añaden parámetros públicos ni endpoints de administración de generaciones.
Autorización, borradores y corrección determinista continúan funcionando.

Sin proveedor no hay worker ni encolado, y una tarea antigua no provoca la respuesta
banco_reponiendo. Vue muestra preparación solo ante ese código. Distingue fallo y
falta de configuración, permite comprobar disponibilidad sin polling y ofrece otro
tema únicamente si existe en el catálogo del alumno. La navegación sigue usando
Vue Router y el token en memoria.

### Comprobaciones ejecutadas

| Comprobación | Resultado local |
| --- | --- |
| Backend completo con MongoDB replica set aislado | 221 aprobadas, 49,51 s en la ejecución final |
| Cobertura backend/app, sin ramas | 1110/1151 = 96,44 % de líneas |
| Ruff y formato | Correctos, 26 archivos Python |
| Frontend completo | 72 aprobadas |
| Cobertura frontend | 98,40 % líneas; 93,42 % ramas; 96,81 % sentencias; 98,96 % funciones |
| ESLint, Prettier, build Vite | Correctos |
| Informe XML | Quince archivos backend/app resueltos desde la raíz |
| Compose habitual más overlay replica | Configuración válida; no se arrancó desarrollo |

test_replenishment.py añade 26 casos: umbral por defecto y configurable; frontera
de veinte frente a veintiuna preguntas; lote configurable; petición que devuelve
el intento mientras el proveedor sigue bloqueado; dos alumnos/dos workers; fallo
y timeout; reintento con identidad estable; proveedor ausente y tarea antigua;
lotes inválidos y duplicadas; rollback tras insertar; worker con lease vencido;
recuperación tras reinicio; commit incierto; fallo al encolar; autorización y
contexto sin prompt activo. Se conserva toda la regresión anterior de fase 3.

Los fallos de publicación y respuesta de commit se inyectan en el driver sobre
escrituras/commit reales en MongoDB. No se simula una caída física o partición real
de red ni se prueba un proveedor comercial. La simulación y todas las preguntas
generadas en estas pruebas permanecen en bases aleatorias efímeras.

Frontend añade cinco casos para interpretar el código HTTP, estado preparando,
alternativas de tema, ausencia de proveedor y fallo. Pasan también las pruebas
previas de autenticación, confirmación de entrega y autosave exclusivamente blur.
La advertencia conocida de Starlette/TestClient persiste; no se cambian dependencias.

### Archivos y operación

Nuevos: backend/app/generation.py, replenishment.py y tests/test_replenishment.py.
Modificados: bank_contracts.py, config.py, main.py, reservations.py; frontend/src/api.js,
views/PracticeView.vue y pruebas api/practice. docker-compose.yml y .env.example
exponen solamente BANK_REFILL_THRESHOLD y BANK_REFILL_BATCH_SIZE (20/30).
Los controles internos del worker se configuran mediante Settings/entorno del
proceso. Se actualizan ADR-005/006/007, seguimiento y nota de recuperación.
Los ADR y seguimiento siguen siendo locales/ignorados por las reglas del autor.
No se cambia README, configuración Git ni requisitos/dependencias.

Para repetir la suite desde PowerShell con Docker Desktop:

```powershell
docker compose -p trainer-refill-tests -f compose.test.yml up --build --abort-on-container-exit --exit-code-from tests --attach tests
docker compose -p trainer-refill-tests -f compose.test.yml down --remove-orphans
```

En este equipo se añadió el override local .tools/compose.test.ca.yml para la CA
de construcción. Se retiraron únicamente contenedores y red de trainer-refill-tests.
El volumen y los servicios de desarrollo quedaron intactos. No se ejecutó CI/Sonar
remoto ni se realizaron operaciones Git de escritura.

### Límites y decisiones pendientes

Elegir proveedor/modelo y adaptador real; evaluar contenido, costes y latencias;
definir histórico completo de métricas y operación tras error terminal. Un lote
puede requerir otra llamada tras una caída anterior a la publicación: se garantiza
no duplicar publicaciones, no facturación externa exactamente una vez. El payload
pendiente no se persiste. La deduplicación recorre enunciados del banco al publicar;
se revisará una estrategia de huellas/índice cuando el volumen lo justifique.
Los tests preparados, mixtos y feedback siguen pendientes de sus fases.

## 2026-11-18 — OpenRouter/Anthropic BYOK y adopción de .env sin cambiar datos

### Objetivo y alcance

Integrar OpenRouter reutilizando GenerationProvider, restringirlo a Anthropic,
preparar una llamada manual de cinco preguntas Present Simple A1 sin publicación
y adoptar el entorno de fase 3 mediante .env normal. El desarrollador ejecutará
la llamada real, el arranque con datos y las operaciones Git. Solo se han probado
respuestas simuladas y bases de pruebas aisladas.

### Adaptador y validación

OpenRouterProvider usa Chat Completions en un endpoint HTTPS fijo. Se mantiene
HTTPX 0.28.1, ya existente en desarrollo, promovido a requirements de runtime;
no se instala SDK ni se cambia esa versión. El modelo es configurable por
OPENROUTER_MODEL, restringido a identificadores anthropic/. Haiku 4.5 se deja
como ejemplo inicial configurable, sin afirmar superioridad medida.

La solicitud incluye only=[anthropic], allow_fallbacks=false, require_parameters=true
y JSON Schema estricto. No hay redirects, reintentos HTTP, modelos alternativos
ni llamadas adicionales para reparar la salida. Se conserva el prompt completo
versionado y el contrato GenerationOutput. La preparación de ficha/plantilla
se comparte entre el worker y el comando manual mediante generation.py.

Se comprueban proveedor Anthropic, modelo y confirmación BYOK de la respuesta;
se rechaza una confirmación ausente, falsa o contradictoria. BYOK requiere además
bloquear capacidad compartida en el workspace; el filtro de proveedor no sustituye
ese ajuste. La comprobación posterior no revierte una factura ya producida.
No se accede a la cuenta ni se configura el workspace desde el backend.

GenerationResponse añade metadata opcional de llamada/modelo/proveedor/BYOK y
mantiene compatibilidad con los simulados anteriores. Los tokens se conservan si
se conocen; no se confunde usage.cost=0 con el coste total Anthropic BYOK.
Los errores omiten cuerpos HTTP y credenciales. La clave Anthropic permanece
en el workspace; solo OPENROUTER_API_KEY entra al entorno privado del backend.

### Ensayo manual y reposición desactivada

BANK_REFILL_ENABLED=false por defecto. Configurar una clave no arranca el worker.
Se conserva la inyección explícita de proveedores de prueba. Si falta clave, la
API mantiene proveedor_no_configurado; si existe pero la reposición está apagada,
devuelve reposicion_desactivada y Vue muestra ese modo sin preparación ficticia.

scripts.preview_openrouter lee el banco Present Simple A1, su ficha y la plantilla
activa, pide exactamente cinco preguntas por defecto y devuelve JSON para revisión.
Muestra modelo, tokens e id de llamada si existe, sin secretos. No arranca FastAPI
ni ejecuta inicialización, seed, tareas o escrituras MongoDB; no hay opción de
publicación. Rechaza ejecutarse con la reposición activada. Las pruebas verifican
una sola llamada y la igualdad de documentos/índices antes y después en base aislada.
La revisión lingüística de las preguntas sigue siendo necesaria.

### Entorno observado y procedimiento de adopción

Docker Desktop estaba detenido al comenzar y se inició para las comprobaciones
aisladas. Solo se inspeccionaron metadatos del entorno existente: proyecto
trainer-schema3, volumen trainer-schema3_mongodb_data, base trainer, réplica
declarada trainer-local y host mongodb:27017. Se comprobó la coincidencia de
credenciales y JWT con .env.schema3 sin imprimir valores. No se abrió MongoDB de
desarrollo ni se ejecutó el procedimiento de adopción.

docker-compose.yml incorpora ahora la réplica que antes añadía el overlay.
compose.replica.yml se conserva como compatibilidad. El arranque normal toma
.env y un volumen nombrado explícito; su ausencia de configuración bloquea el
arranque. La adopción lo declara externo para evitar crear silenciosamente otro
vacío. .env.example queda reservado para una instalación nueva y volumen propio.

Use-Phase3Environment.ps1 inspecciona contenedores, contrasta configuración y
prepara .env desde schema3 conservando proyecto, volumen, base, contraseñas y JWT.
Guarda el destino anterior en .tools, conserva una clave OpenRouter ya introducida
en el destino y mantiene la reposición apagada. No ejecuta comandos Docker de
escritura, seed, migraciones ni consultas MongoDB. No modifica schema2/schema3.
No se ha ejecutado contra el .env real; los tres archivos privados se conservan.

data_snapshot hace inventario de solo lectura con base, replica set, recuentos y
hashes de documentos e índices de todas las colecciones, sin imprimir contenido
privado. El procedimiento pausa escritores, arranca solo MongoDB en el mismo
volumen, toma una referencia antes de arrancar el backend nuevo y compara después.
No se deben crear/entregar tests ni editar borradores entre comparaciones.

### Comprobaciones efectivamente ejecutadas

| Comprobación | Resultado local |
| --- | --- |
| Backend completo, MongoDB replica set aislado | 252 aprobadas, 52,43 s en la ejecución final |
| Cobertura backend/app, sin ramas | 1186/1228 = 96,58 % de líneas |
| Ruff y formato | Correctos, 30 archivos Python |
| Frontend completo | 73 aprobadas |
| Cobertura frontend | 98,40 % líneas; 93,42 % ramas |
| ESLint, Prettier, build Vite | Correctos |
| Imagen backend de runtime | Construcción correcta con HTTPX instalado |
| CLI de preview en imagen sin red | --help correcto, sin llamar al proveedor |
| Adopción PowerShell | Simulada con credenciales y Docker ficticios; origen preservado y rechazo sin volumen |
| Compose | Configuración simulada preserva proyecto/volumen externo, réplica y flag apagado |

Se añaden 31 casos en test_openrouter.py: solicitud única, proveedor/modelo,
BYOK, parámetros, JSON Schema, errores HTTP/timeout/red/redirect sin reintentos,
salida truncada, rechazo del modelo, JSON y campos manipulados, cantidad y tokens,
metadata opcional y modelo configurable. La integración del preview comprueba
la plantilla realmente leída desde MongoDB y ausencia de publicaciones. Otra prueba
comprueba que una clave no activa el worker y que Vue recibe el estado desactivado.
La factoría habilitada explícitamente se prueba con transporte simulado.

Los errores iniciales de longitud de línea se resolvieron antes de los resultados
finales. Se corrigió también el lector PowerShell para conservar nombres de
variables al procesar valores entrecomillados; el ensayo incluye ese caso.
Solo persiste la advertencia conocida de Starlette/TestClient.
El XML de cobertura resuelve dieciséis módulos de backend/app; no incluye los
scripts de administración en su denominador.

### Archivos y documentación

Nuevos: app/openrouter.py; backend/scripts/preview_openrouter.py y data_snapshot.py;
tests/test_openrouter.py; scripts/Use-Phase3Environment.ps1 y Test-Phase3Environment.ps1.
Modificados: config.py, generation.py, main.py y preparación del worker; flag de
estado en PracticeView.vue y su prueba; requirements; Compose y .env.example.
Se amplía COPIA_RESTAURACION.md con comandos exactos. Se registran ADR-011,
seguimiento y este devlog. Los ADR y seguimiento siguen ignorados por las reglas
actuales del autor. No se modifica README ni configuración/historial Git.
Se conservan los cambios no confirmados de la reposición del día anterior.

### Pendientes y límites

El autor debe introducir su clave OpenRouter en .env, configurar BYOK sin
capacidad compartida, adoptar el entorno, comparar inventarios y verificar
login/intentos. Después ejecutará una única llamada real y revisará las preguntas.
La conectividad, soporte de parámetros del endpoint real, consumo y calidad
lingüística no quedan demostrados por simulación. No se han publicado preguntas
ni consumido saldo. Mantener BANK_REFILL_ENABLED=false durante esta revisión.
No se implementan feedback, tests preparados ni publicación del lote revisado.
No se han realizado operaciones Git de escritura ni validaciones remotas de CI.

## 2026-11-18 — CA de confianza en ejecución para OpenRouter

### Causa y ajuste acotado

La petición pública a /api/v1/models fallaba dentro del backend con
CERTIFICATE_VERIFY_FAILED. El Dockerfile solo montaba pip_ca_bundle durante el
RUN de pip: ese secreto de construcción no estaba disponible en ejecución.
Además, HTTPX con trust_env=False no adopta SSL_CERT_FILE automáticamente.

Se conserva el Dockerfile y se amplía el overlay local .tools/compose.ca.yml:
montaje de solo lectura del mismo bundle en /run/secrets/pip_ca_bundle y variable
SSL_CERT_FILE. openrouter.py pasa explícitamente ssl.create_default_context() a
HTTPX, conservando trust_env=False, CERT_REQUIRED y verificación del hostname.
No se incorpora la CA a la imagen ni se desactiva TLS. No hay dependencias nuevas.
El .env privado activa ambos archivos mediante
COMPOSE_FILE=docker-compose.yml;.tools/compose.ca.yml (separador Windows).
Se conserva una copia privada del .env anterior en .tools; no se cambian claves,
volumen, base ni BANK_REFILL_ENABLED=false.

### Comprobaciones efectivamente ejecutadas

- Reproducción inicial desde el backend: CA ausente en runtime y error de emisor
  local con urllib; sin autenticación ni generación.
- 30 pruebas unitarias del adaptador aprobadas; 3 de integración excluidas.
  Ejecución sin red. Dos regresiones nuevas verifican el contexto SSL seguro y
  su uso explícito por HTTPX con trust_env=False. Advertencia conocida de
  Starlette/TestClient; no se repiten las suites completas ni la cobertura global.
- Ruff y formato correctos en los tres archivos Python afectados.
- Reconstrucción y recreación únicamente del backend con --no-deps --build --wait.
- Nuevo diagnóstico scripts.check_openrouter_tls: urllib HTTP 200, HTTPX HTTP 200,
  478 modelos en ese momento, verificación TLS/hostname activas y sin Authorization.
  No se instancia el proveedor ni se utiliza la clave; no hay llamadas de generación.
- data_snapshot antes/después: misma base, replica set, documentos e índices de
  todas las colecciones. MongoDB conserva identificador de contenedor y volumen.
- Backend saludable, CA montada de solo lectura y BANK_REFILL_ENABLED=false.

### Reproducción y límites

Desde PowerShell, en la raíz: docker compose exec -T backend python -m
scripts.check_openrouter_tls. El comando solo consulta el catálogo público usando
el mismo contexto TLS que el adaptador; no demuestra todavía generación ni BYOK.
El overlay, bundle, copias e .env son archivos privados ignorados por Git.
No se modifica README ni se realizan operaciones Git de escritura.
## 2026-11-18 — Adaptador Anthropic directo para previsualización

### Objetivo y alcance

Tras comunicar el autor HTTP 402 en OpenRouter, añadir una alternativa directa
para el primer ensayo de cinco preguntas. No se atribuye la causa del 402 sin
más evidencia. Se conservan OpenRouter y la solución TLS; no se ejecutan llamadas
reales ni se publican preguntas. BANK_REFILL_ENABLED permanece false en .env y
en la configuración Compose comprobada. El .env local no se modifica en esta tarea.

### Implementación y decisiones

- app/anthropic.py implementa estructuralmente GenerationProvider usando HTTPX
  existente: endpoint fijo /v1/messages, x-api-key, versión 2023-06-01, modelo
  configurable (por defecto claude-haiku-4-5-20251001), salida JSON estructurada.
- Se reutiliza el contexto TLS de openrouter.py, con CA de ejecución, comprobación
  del certificado/hostname y trust_env=False. Sin redirects, reintentos ni fallback.
- El JSON Schema actual incluye longitudes y cardinalidades no admitidas por el
  servicio. Se eliminan solo esas restricciones del esquema enviado, trasladándolas
  a descripciones; la respuesta se valida siempre con el contrato original completo.
  No se modifica GenerationOutput ni la plantilla persistida.
- Settings y Compose incorporan ANTHROPIC_API_KEY (SecretStr), ANTHROPIC_MODEL y
  ANTHROPIC_MAX_TOKENS. .env.example solo contiene un campo de clave vacío.
- El comando existente preview_openrouter añade --proveedor anthropic; OpenRouter
  sigue siendo el valor predeterminado. Conserva la lectura del prompt/ficha/banco,
  el informe y la prohibición de escribir. No se modifica la selección automática
  del worker; Anthropic queda accesible únicamente por ensayo manual o inyección.
- Métricas: modelo, tokens y msg id (request-id como alternativa). Coste y bandera
  BYOK quedan desconocidos/null; API directa no implica BYOK de OpenRouter.
- Errores HTTP, conexión y validación usan mensajes controlados sin cuerpos o claves.

### Evidencia ejecutada

- Suite backend completa: 277 aprobadas en 54,34 s, MongoDB replica set exclusivo
  con tmpfs y red independientes; todas las respuestas de proveedores simuladas.
- 23 casos nuevos de Anthropic: selección CLI, cabeceras/modelo/TLS, petición única,
  errores HTTP/red sin reintentos, truncamiento/rechazo, esquema adaptado sin mutar,
  validación original (cantidad, metadatos, distractores, longitud, tokens), clave
  ausente y modelo configurable. La integración comprueba prompt v2 y hashes de
  documentos e índices antes/después idénticos, sin publicación.
- Cobertura backend/app: 1248/1292 = 96,59 % de líneas (no ramas); adaptador 56/58.
  Sin cubrir en el adaptador las respuestas sobredimensionadas y envoltorio inesperado.
- Ruff y formato correctos, 32 archivos Python. Ayuda CLI comprobada sin red.
- Imagen backend construida correctamente; Compose conserva volumen externo de
  fase 3, overlay TLS y reposición apagada. No se recrea el backend de desarrollo
  ni se escribe en su base; la adopción con la nueva clave la realizará el autor.
- Advertencia conocida de Starlette/TestClient; no se ejecutan pruebas frontend
  porque no hay cambios Vue. No se han validado CI remoto ni el servicio real.

### Documentación y revisión manual

Se amplía COPIA_RESTAURACION.md con las variables locales y el comando exacto;
se actualizan seguimiento y la decisión existente ADR-011, sin crear otro ADR.
El autor introduce su clave en .env, recrea solo backend y ejecuta una sola
previsualización de cinco preguntas antes de decidir cualquier publicación.
README y operaciones Git de escritura excluidos; cambios anteriores conservados.
## 2026-11-18 — Duplicados coherentes entre preview y reposición

### Diagnóstico

La reposición ya excluía preguntas existentes por enunciado normalizado dentro
del banco antes de publicar. El preview solo validaba el contrato del lote y
mostraba todas las preguntas como revisables; no consultaba duplicados del banco.
Por tanto, cambiar distractores no debía permitir publicación automática, pero
sí hacía que el ensayo manual mostrase duplicadas como si fueran candidatas.

El prompt v2 no recibe ejemplos consultados de BancoEjercicios ni una lista de
exclusión. prepare_generation_context solo incorpora parámetros y ficha educativa.
La ficha contiene ejemplos revisados, tres coincidentes literalmente con el seed.
La plantilla los presenta como contexto, exige diversidad y prohíbe copiar su
propio ejemplo de formato JSON; no separa dinámicamente referencias y enunciados
existentes a evitar. Este límite explica la posibilidad de repetir material.
No se modifica el texto v2 persistido, el seed ni el contrato/versionado de prompts.

### Ajuste implementado

- generation.py concentra sentence_key y filter_bank_duplicates, solo lectura.
  Normalización: split/join de espacios (incluye exteriores, repetidos y saltos)
  y casefold. Identidad por enunciado en el mismo banco; no por distractores,
  respuestas o metadatos. No se eliminan puntuación, palabras ni sinónimos.
- preview_openrouter usa el filtro después de validar el lote. Informa
  preguntas_recibidas, preguntas_descartadas_duplicadas y preguntas_candidatas;
  preguntas contiene solo las candidatas. Puede devolver cero sin error ni una
  segunda llamada. El selector de proveedor y las métricas se conservan.
- replenishment usa exactamente el mismo filtro dentro de su sesión/transacción
  de publicación, manteniendo lease, fencing, secuencia y manejo de lote sin
  preguntas nuevas. El snapshot del preview no sustituye esta comprobación final.
- No se agregan índices, campos persistidos, dependencias ni llamadas externas.
  BANK_REFILL_ENABLED=false verificado en Compose y en el backend en ejecución.

### Validación efectiva

Suite completa backend con MongoDB replica set aislado: 283 aprobadas en 54,95 s.
Cobertura de líneas backend/app: 1250/1294 = 96,60 %; no cobertura de ramas.
Ruff y formato: correctos en 33 archivos Python. Advertencia conocida de
Starlette/TestClient. Sin cambios frontend ni ejecución de sus pruebas.

Seis casos nuevos: normalización de mayúsculas/espacios/tabulaciones/saltos/
espacio no separable; preview de cinco preguntas con 5, 2 y 0 duplicadas.
El caso 5 usa enunciados existentes con dos distractores distintos y produce
5 recibidas, 5 descartadas, 0 candidatas y lista vacía. Cada ensayo hace una
petición simulada y compara inventario completo de documentos/índices antes y
después, sin cambios. Los casos parciales comprueban que la presencia en otro
banco no descarta una candidata del banco actual. Las regresiones existentes
del worker confirman descarte total y parcial, secuencias y atomicidad.

Se retira únicamente el proyecto efímero trainer-duplicates-tests y su red;
no se modifica la base ni volumen de desarrollo. No hay llamadas reales a ningún
proveedor, publicaciones, modificaciones de .env ni operaciones Git de escritura.

### Archivos y límites

Modificados generation.py, replenishment.py y preview_openrouter.py; añadido
backend/tests/test_preview_duplicates.py. Actualizados COPIA_RESTAURACION.md,
este devlog y seguimiento. README y prompts intactos.
El filtro detecta igualdad textual normalizada, no paráfrasis ni equivalencia
semántica. Proporcionar una lista de exclusión al LLM requerirá una evolución
explícita/versionada del contexto; no se incluye silenciosamente en este ajuste.
## 2026-11-18 — Prompt v3 y lotes completos con rondas acotadas

### Diagnóstico verificable

El autor comunica dos ensayos reales con cinco preguntas, todas ya existentes.
La aplicación de preview no conserva el prompt exacto de esas llamadas; no se
atribuye a reconstrucciones la condición de registro histórico. Se leyó de forma
exclusivamente consultiva el banco de desarrollo Present Simple A1 (diez preguntas),
la plantilla v2 persistida y la ficha/configuración actual. Se reconstruyó un prompt
para cantidad cinco y modelo claude-haiku-4-5-20251001, guardado localmente en
.tools/prompt-v2-reconstruido.txt (ignorado, sin secretos). Esto no prueba identidad
con las solicitudes originales ni conserva sus parámetros internos del proveedor.

Tres enunciados del banco aparecen literalmente en la ficha recibida por v2:
I ___ (play) football every Saturday.; She ___ (watch) TV after dinner every day.;
He ___ (go) to school by bus every morning. Los otros siete no aparecen allí.
V2 no consulta el banco para preparar exclusiones; sus reglas de variedad y ejemplos
no garantizan novedad. No se han realizado llamadas nuevas para este diagnóstico.

### Implementación y decisiones

- generacion_banco.v3.txt mantiene restricciones pedagógicas/salida de v2, añadiendo
  secciones explícitas ejemplos_pedagogicos y enunciados_excluidos. La exclusión es
  por enunciado, no por soluciones o distractores; sus datos no son instrucciones.
- prompts.py compone v3 extrayendo ejemplos revisados de la ficha y eliminando
  líneas coincidentes con exclusiones del contexto pedagógico. Los diez enunciados
  actuales del banco se incluyen en la lista; se añaden candidatas de rondas previas.
  La ficha original, hash y versiones 1/2 se conservan. No hay plantilla alternativa
  en lógica de negocio: el texto sigue leyéndose de Prompts.
- Seed idempotente prepara v3 inactiva; v2 sigue siendo la versión activa por defecto.
  scripts/activate_generation_prompt.py usa el mismo origen del seed y una transacción
  para insertar la versión ausente y cambiar a una única activa. Puede volver a v2.
  Solo se ejecuta contra bases aisladas en las pruebas; desarrollo no se activa.
- collect_generation_batch comparte preparación, filtrado y acumulación entre preview
  y worker. Pide solo pendientes, conserva candidatas durante las rondas y suma tokens.
  Una respuesta que incumple el contrato sigue rechazándose; validación estructural
  no equivale a revisión lingüística. La corrección determinista no se modifica.
- BANK_GENERATION_MAX_ROUNDS: predeterminado tres, rango uno a cinco. En el worker,
  rondas_consumidas se incrementa atómicamente antes de la llamada bajo el token/lease
  vigente. El contador durable incluye llamadas fallidas y no se reinicia al reintentar
  el mismo trabajo; documentos anteriores sin campo se interpretan como cero.
- El proveedor permanece fuera de transacciones. El timeout existente limita el conjunto
  de rondas de cada intento de ejecución, manteniendo la validez del lease.
- La publicación vuelve a consultar duplicados y exige exactamente la cantidad del
  trabajo. Una colisión tardía o agotamiento devuelve error sin insertar parcialmente
  preguntas ni avanzar publicado_hasta/progreso. Se registra la cantidad de candidatas
  válidas logradas en ultima_generacion; no se confunde con preguntas publicadas.
- Preview mantiene diagnóstico de una llamada y añade --modo lote. Informa candidatas
  y duplicadas de primera ronda, recibidas/duplicadas totales, candidatas finales,
  número de llamadas, detalle por ronda y tokens acumulados. Si es incompleto devuelve
  lote_incompleto_sin_publicar, junto con las candidatas; nunca publica ni rellena
  silenciosamente por encima del límite.

### Pruebas realmente ejecutadas

- Ejecución final: 293 pruebas backend aprobadas en 59,47 s, MongoDB replica set
  exclusivo con tmpfs y red independiente. Diez nuevos casos en test_generation_batches.
- Simulados: exclusión de los diez enunciados y separación pedagógica v3; activación
  y seed repetidos conservando v2/v3; 30 → 28 + 2; 5 → 0 + 5; diagnóstico de una llamada;
  agotamiento con cuatro candidatas y cero publicación; worker publica cinco o ninguna;
  contador durable entre fallos del proveedor; duplicado concurrente antes de publicación.
- Se adaptan expectativas antiguas: cuatro prompts (v2 activa/v3 inactiva), versión
  desconocida ahora cuatro y publicación previa de 29 ahora exige completar hasta 30.
- La primera ejecución detectó una expectativa antigua de tres prompts en test_auth;
  se actualizó a cuatro y se repitió la suite completa, sin fallos finales.
- Cobertura backend/app: 1317/1364 = 96,55 % de líneas, no ramas. XML generado.
  Los scripts administrativos no forman parte de ese denominador.
- Ruff y formato correctos, 35 archivos Python; imagen backend construida y ayuda de
  ambos comandos comprobada sin red. Compose conserva false, CA y volumen de fase 3.
- Advertencia conocida de Starlette/TestClient. Sin cambios Vue; no se repite frontend.

### Límites y entrega

Las candidatas se conservan en memoria durante el lote, sin recuperación tras caída.
Un fallo del proveedor o contenido inválido aborta la ejecución conservadora; los
reintentos siguen sujetos al contador durable. La novedad es comparación normalizada
textual, no semántica. La lista de exclusión crecerá con el banco y puede aumentar
los tokens; el MVP usa su banco pequeño completo. No se consumen créditos en pruebas.
Se conservan los adaptadores, TLS, base y volumen de desarrollo, con
BANK_REFILL_ENABLED=false. Solo se consulta desarrollo para reconstruir v2.
Instrucciones manuales de activación/previsualización en COPIA_RESTAURACION.md.
Se actualizan seguimiento y ADR-011 existente; sin ADR nuevo, README ni Git de escritura.
## 2026-11-19 — Diagnóstico de errores Anthropic sin perder metadatos

### Problema observado y causa comprobada

El autor comunica éxito con cinco preguntas y fallo de contrato con treinta.
En AnthropicProvider.generate el except conjunto de KeyError/ValueError/etc.
incluía tanto JSON inválido como Pydantic, modelo y stop_reason; sustituía todos
los detalles por el mismo mensaje. La CLI solo imprimía str(error). No existe
información conservada que permita atribuir el fallo pasado a truncamiento,
cantidad o una regla concreta. No se ha repetido ninguna llamada real.

### Implementación

- AnthropicError conserva un diagnóstico estructurado y mantiene str(error)
  controlado. Se extraen metadatos antes de validar la respuesta: modelo, msg id
  (request-id como alternativa), stop_reason, tokens válidos y número de preguntas
  si el JSON pudo leerse. Campos desconocidos permanecen null.
- Se separan errores de sobre/tamaño, modelo, finalización, bloque textual, JSON,
  contrato Pydantic, cantidad y metadatos. Pydantic aporta ruta/tipo/mensaje con
  include_input=False, include_context=False e include_url=False. Las reglas de
  validadores de pregunta y lote se conservan, sin imprimir valores rechazados.
- GenerationRequest añade ronda interna con valor predeterminado uno; el colector
  la asigna a cada llamada. No cambia API pública, esquema de salida ni persistencia.
- La CLI muestra el diagnóstico y termina con código 1 cuando hay error. En lote,
  la ronda identifica la llamada fallida. Los tokens del error son los de esa
  llamada; los informes exitosos mantienen la suma ya existente.
- --guardar-texto habilita exclusivamente en CLI Anthropic un callback para escribir
  solo el texto devuelto en .tools, con nombres UUID y sin sobrescritura. Redacta
  cualquier aparición de la clave Anthropic configurada. No se guardan petición,
  sobre HTTP ni cabeceras. El adaptador/worker habituales no activan capturas.
- La captura ocurre antes de rechazar el contenido, también en max_tokens o JSON
  inválido. Un fallo de escritura genera aviso sin ocultar el fallo del contrato.
  La protección de tamaño y todas las validaciones, TLS y no publicación permanecen.

### Evidencia ejecutada

- Suite backend completa: 306 pruebas aprobadas en 66,74 s, con MongoDB replica set
  aislado y respuestas simuladas. Trece casos nuevos en test_anthropic.py.
- Casos: cantidad incorrecta; huecos/longitud; duplicación dentro del lote; JSON
  inválido; max_tokens con JSON válido o truncado; tokens de tipo inválido; texto
  guardado en éxito y error con redacción de clave y exclusión de cabeceras;
  fallo de escritura sin perder validación; pregunta 18 inválida en respuesta de
  treinta; CLI fallida en segunda ronda con comparación completa de documentos
  e índices antes/después, sin cambios.
- Cobertura backend/app: 1370/1422 = 96,34 % de líneas, sin ramas. XML generado.
  Scripts administrativos excluidos del denominador como en las ejecuciones previas.
- Ruff/formato correctos, 35 archivos Python. Imagen backend construida; ayuda CLI
  comprobada sin red. Persistió únicamente la advertencia conocida Starlette/TestClient.
- Comprobado desde PowerShell el bind mount del comando recomendado: un contenedor
  temporal escribe texto sintético de ronda cero en .tools/diagnosticos, sin acceder
  al proveedor ni a MongoDB. No se han usado claves ni consumido saldo para probar.
- BANK_REFILL_ENABLED=false comprobado en Compose y backend habitual. Volumen de
  fase 3 y CA conservados. No se modifica .env, prompt activo, base o infraestructura.

### Archivos y alcance

Modificados backend/app/anthropic.py, app/generation.py,
scripts/preview_openrouter.py y tests/test_anthropic.py. Actualizados
COPIA_RESTAURACION.md, este devlog y seguimiento. No son necesarias dependencias
ni un ADR nuevo. Sin cambios frontend, README ni operaciones Git de escritura.
El autor debe repetir el ensayo de treinta para conocer el motivo real. Los
archivos de diagnóstico siguen ignorados por Git. El comando con run --rm y bind
mount evita perder el texto al retirar el contenedor temporal.
## 2026-11-22 — Diversidad pedagógica con prompt v4 y cuotas verificadas

### Revisión previa

La ficha A1 v1 prohíbe negaciones, preguntas y auxiliares do/does: las treinta
firmativas reportadas por el autor eran coherentes con esa restricción. El
contrato permitía textos de varias palabras y apóstrofos, pero no tenía modalidad
ni cuotas. grade usa strip y casefold según sensible_mayusculas y alternativas
explícitas, sin LLM. Vue usa inputs de texto (maxlength 10000), borrador y envío
sin separar palabras; resultados muestran respuestas aceptadas completas.

### Decisiones e implementación

Se conservan ficha v1 y prompts anteriores; se añaden ficha v2 y generacion_banco.v4.
Se mantiene el seed idempotente: v4 inactiva, cinco prompts iniciales contando
borradores/v2/v3/v4. La activación manual cambia prompt y referencia de ficha del
banco en una transacción: v4 → ficha2, versiones anteriores → ficha1. No se migran
preguntas previas ni se reescriben snapshots, usuarios, progreso o intentos.

Se añade modalidad enumerada (afirmativa/negativa/interrogativa), opcional/None en
contratos antiguos y obligatoria en ModalGenerationOutput de v4. Se persiste en
BancoEjercicios y en el snapshot privado BlankQuestion, sin añadir controles Vue
ni exponer soluciones. No se infiere la modalidad de preguntas existentes.
El esquema enviado al proveedor también requiere la modalidad en v4.

Reparto determinista por restos mayores: pesos 4/3/3, cocientes enteros y unidades
restantes por resto descendente, desempate afirmativa/negativa/interrogativa.
Para treinta: 12/9/9; cinco: 2/2/1. Se valida el reparto en backend, no solo en prompt.
La ficha v2 usa auxiliares negativos con verbo en el hueco y auxiliares iniciales
para interrogativas. Las alternativas contraída/expandida se declaran explícitas.
Validadores estructurales cruzan modalidad con respuestas/hueco/puntuación y exigen
ambas variantes de negativa. No se afirma validar toda la gramática de una frase:
la adecuación pedagógica y concordancia requieren la revisión ya prevista.

El colector mantiene exclusiones del banco y candidatas, cuotas del lote original,
contador de rondas y llamadas fuera de transacción. Tras duplicados pide solo las
modalidades faltantes. Publication exige de nuevo cantidad y cuotas exactas dentro
de la transacción existente. Preview expone cuotas objetivo/final y por ronda.
La detección de duplicados no depende de modalidad ni distractores. Se mantiene
el diagnóstico de errores Anthropic, diferenciando cantidad y distribución.

No cambia grade ni las vistas de producción. Las pruebas confirman plays,
doesn't like, does not like y Does; alternativas no declaradas y flexiones incorrectas
se rechazan. No se añade normalización implícita de apóstrofos tipográficos.

### Pruebas y comprobaciones ejecutadas

- Ejecución final completa backend: 321 aprobadas en 70,09 s, con MongoDB replica
  set aislado y proveedor simulado. Quince casos nuevos en test_modalities.py.
- Cuotas 12/9/9 y redondeo para cantidades 1–50; modalidades ausentes/desconocidas;
  corrección explícita de contracciones e interrogativas; flujo v4 de cinco/treinta,
  duplicado negativo que obliga a pedir una negativa en siguiente ronda; rechazo de
  cantidad/distribución incorrectas; publicación completa atómica y preguntas previas
  intactas. Suites anteriores comprueban agotamiento, concurrencia y privacidad.
- Primera ejecución detectó errores en fixtures nuevos (StudentAnswer en vez de
  AnswerInput) y una expectativa de ficha2 inexistente, corregidos antes de repetir
  la suite completa. No eran errores del corrector ni se modificó su comportamiento.
- Cobertura backend/app: 1415/1474 = 96,00 % de líneas, sin ramas; XML generado.
- Frontend: 77 aprobadas (cuatro nuevas para flujo blur/revisión/envío de respuestas
  de varias palabras y contracciones); 98,40 % líneas, 93,42 % ramas. ESLint,
  Prettier y build Vite correctos. El entorno Windows carecía de npm y del binding
  nativo para Vitest; se ejecutó todo correctamente en Docker Node 24 con dependencias
  existentes, sin modificar lockfile ni reinstalar dependencias.
- Ruff/formato correctos, 36 archivos Python; imagen backend construida y ayuda de
  activación comprobada sin red. Persiste advertencia conocida de Starlette/TestClient.
- BANK_REFILL_ENABLED=false comprobado en Compose. No se ejecuta activación en
  desarrollo, no se hacen llamadas reales ni se publica contenido. Volumen intacto.

### Archivos principales y memoria

bank_contracts.py, prompts.py, generation.py, replenishment.py, content.py,
models.py, reservations.py, seed.py; script de activación y preview; nueva ficha/prompt;
test_modalities.py y pruebas Vue/expectativas de seed. Se actualizan guía, seguimiento
y decisión existente. README y Git de escritura excluidos.
Pendiente: el autor activa v4 y evalúa contenido real; etiquetas y cuotas no garantizan
por sí mismas la calidad lingüística. La proporción afecta a los lotes nuevos,
no garantiza mezcla en cada intento secuencial de diez (el banco puede conservar
preguntas antiguas afirmativas y no se reorganiza el orden en este incremento).
## 2026-11-22 — Ajuste v4 a 50/35/15 y preguntas A1 con partículas

Se cambia modality_distribution a pesos enteros 50/35/15, divisor 100 y restos
mayores, conservando desempate afirmativa/negativa/interrogativa. Para treinta:
15/11/4; para cinco: 2/2/1. El prompt v4 recibe cuotas calculadas; validación,
rondas y publicación comparten la misma función, sin porcentajes estáticos duplicados.
La ficha v2 admite sí/no y What, Where, When, How often con el hueco reservado
al auxiliar do/does. El validador permite esos prefijos y rechaza otros, conservando
signo ?, respuesta auxiliar y contratos anteriores. Se explica have/has como verbo
principal: has en afirmativa; have tras do/does en negativas e interrogativas.
No se incluyen have got, perfecto ni preguntas de sujeto.

Pruebas finales ejecutadas: 327 backend aprobadas en 69,75 s, MongoDB aislado y
sin llamadas reales. Seis casos nuevos cubren cinco prefijos (incluido vacío),
rechazo de prefijo no permitido y respuestas afirmativas/negativas de have.
Se actualiza la expectativa de treinta; permanecen las pruebas completas de rondas,
cuotas y publicación atómica. Cobertura backend/app: 1416/1474 = 96,07 % de líneas.
Ruff y formato correctos, 36 archivos Python. Advertencia conocida Starlette.
No se repite frontend: no se modifica código Vue ni su contrato de respuesta.

La ficha v2 sigue siendo el borrador de trabajo de v4 solicitado por el autor;
como cambia su hash, la guía indica repetir la activación manual de v4 para
actualizar la referencia del banco antes de generar. No se cambian datos ni hashes
en desarrollo durante el ensayo. Se conservan ficha v1, prompts 1/2/3, snapshots,
validación de alternativas explícitas, deduplicación y publicación completa.
BANK_REFILL_ENABLED=false comprobado. No se realizan operaciones Git de escritura
ni se modifica README. Guía y seguimiento actualizados.
## 2026-11-22 — Política 70/20/10 por tema y nivel

La distribución global anterior se sustituye por MODALITY_WEIGHTS, un registro
explícito por (codigo_tema, nivel_mcer), actualmente solo Present Simple A1:
70 afirmativas / 20 negativas / 10 interrogativas. Se valida que sean tres pesos
enteros no negativos y sumen cien. No hay respaldo universal; v4 sin política
falla antes de llamar al proveedor. Las versiones 1–3 no consultan el registro.
El motor no crea contenido nuevo ni modifica otros temas al añadir esta política.

Restos mayores y desempate fijo afirmativa/negativa/interrogativa conservados:
30 → 21/6/3; 5 → 4/1/0. No se fuerza presencia de cada modalidad en cantidades
pequeñas. El prompt recibe cuotas por su variable existente; el colector conserva
el objetivo inicial durante las rondas, pide modalidades pendientes y comprueba
completitud con ese objetivo. Preview informa la misma política. Publicación
revalida usando tema y MCER del banco dentro de la transacción existente.
No se cambian plantillas persistidas, fichas, snapshots ni pesos retrospectivos.
Si v4 ya está activa, basta reconstruir backend; no requiere resembrar/reactivar.

Archivos de código de este ajuste: bank_contracts.py, generation.py,
replenishment.py, scripts/preview_openrouter.py y tests/test_modalities.py.
Se actualizan guía, seguimiento y la decisión existente. Sin dependencias nuevas,
interfaz pública de configuración ni cambios de infraestructura/README.

Comprobaciones ejecutadas: 329 pruebas backend aprobadas en 70,87 s con MongoDB
replica set aislado. Dos casos nuevos comprueban políticas independientes por tema
y nivel (entrada sintética solo en tests), rechazo de pesos inválidos/desconocidos,
y preview legado sin cuotas aun quitando su entrada de política. Pruebas de reparto,
rondas y publicación existentes pasan con las nuevas expectativas de cinco/treinta.
Cobertura backend/app: 1424/1482 = 96,09 % de líneas, no ramas; XML generado.
Ruff/formato correctos en 36 archivos. Advertencia conocida de Starlette/TestClient.
No se repite frontend/build: no hay cambios en vistas, dependencias ni respuesta API.
BANK_REFILL_ENABLED=false comprobado en Compose; sin llamadas reales ni cambios
en desarrollo o su volumen. Se elimina solo la base efímera de pruebas.
Sin operaciones Git de escritura; se conservan los cambios locales anteriores.
## 2026-11-22 — Enunciados v4 sin etiquetas de modalidad

La ficha v2 usaba (verbo; affirmative/negative) y (question), y v4 repetía esa
pista en su ejemplo JSON. Se actualizan a (verbo), (not verbo) y hueco auxiliar
interrogativo sin etiqueta, conservando modalidad en el JSON estructurado.
ModalBankQuestion rechaza las palabras de modalidad inglesas/españolas y marcadores
(question)/(pregunta), incluidos corchetes y variantes de mayúsculas. El rechazo
se aplica a nuevas salidas v4, no a BaseBankQuestion/GeneratedBankQuestion ni a
BlankQuestion de documentos anteriores. No se migran ni limpian preguntas existentes.
Cuotas 70/20/10 por tema/nivel, corrector, rondas, deduplicación y publicación
atómica permanecen. Las fixtures v4 se adaptan al formato nuevo.

Como el seed inserta sin sobrescribir, se añade una opción manual explícita
--actualizar-texto al comando de activación, limitada a v4. Reemplaza únicamente
contenido_prompt y variables_requeridas desde su origen versionado local; conserva
_id/versión/creado_en, desactiva otras versiones y actualiza referencia/hash de la
ficha en la misma transacción. Sin opción, sigue conservando el texto persistido.
Es una revisión del borrador v4 solicitada por el autor, no un cambio silencioso
sobre versiones anteriores. Debe repetirse la activación con esa opción porque
cambiaron tanto el texto operativo como el hash de la ficha.

Comprobaciones: 339 pruebas backend aprobadas en 68,44 s con MongoDB replica set
exclusivo y proveedores simulados. Diez casos nuevos: nueve variantes de etiquetas
rechazadas por v4 pero legibles con el modelo legado, y actualización explícita de
texto/referencia con preservación de otras versiones y una sola activa. Permanecen
las pruebas de cuotas, rondas y publicación. Cobertura backend/app 1426/1484 =
96,09 % de líneas, sin ramas. Ruff/formato correctos (36 archivos), imagen construida
y ayuda CLI comprobada sin red. Se corrigió un zip de test sin strict antes de la
suite; advertencia conocida Starlette/TestClient. No se repite frontend porque
no se modifica su código ni contrato de respuesta.

Archivos: content/ingles/present-simple/A1/v2.md, seed_data/prompts/generacion_banco.v4.txt,
app/bank_contracts.py, scripts/activate_generation_prompt.py y tests/test_modalities.py.
Guía y seguimiento actualizados. Ficha v1 y prompts 1/2/3 intactos. Sin dependencias,
README, llamadas reales, cambios en desarrollo ni operaciones Git de escritura.
BANK_REFILL_ENABLED=false verificado. Activación real pendiente del autor.
## 2026-11-22 — Recuperación de preguntas válidas en lotes parcialmente inválidos

Antes, Anthropic/OpenRouter validaban GenerationOutput completo antes de devolver
la respuesta: una pregunta inválida impedía al colector acceder a las restantes.
Se separa validación global y por elemento. GenerationRequest añade un modo interno
validacion_parcial (default false para compatibilidad con consumidores estrictos).
El colector lo activa en preview y worker; los adaptadores devuelven el payload
recuperable con métricas manteniendo modelo, stop_reason, BYOK, TLS y tamaños.
El validador estricto anterior sigue disponible sin alterar sus pruebas unitarias.

Se exige raíz JSON conocida con únicamente preguntas, un array de hasta cincuenta;
JSON ilegible, raíz incorrecta o sobre/proveedor inválido siguen siendo errores
fatales claros, sin reparar texto truncado ni aceptar metadatos globales inventados.
Cada pregunta se valida con GeneratedBankQuestion o ModalBankQuestion según la versión.
Se conservan válidas, se registran inválidas con índice desde cero, campo, regla y
motivo sin inputs/contexto Pydantic. Un mapper de reglas cruzadas conocidas señala
campos como distractores/enunciado donde Pydantic ubicaba el error en la raíz.

Después se deduplica por enunciado en banco, candidatas y misma ronda. Se retienen
solo candidatas que caben en las cuotas pendientes originales (70/20/10 para A1).
Los excedentes de cuota se cuentan separados; las preguntas válidas no se pierden
por errores de otras preguntas. Se piden faltantes por modalidad hasta el límite
durable de llamadas. La publicación conserva revalidación de duplicados, cantidad,
cuotas y transacción: no se publican lotes incompletos ni fragmentos del lote.
No se modifica corrector, ficha, prompt activo ni pregunta persistida de desarrollo.

Preview añade preguntas_rechazadas_contrato, rechazos_contrato (ronda/indice/errores)
y preguntas_descartadas_cuota; duplicadas se computan independientemente de los
rechazos, también dentro de una ronda. Worker persiste el contador total y resúmenes
index/campo/motivo en el límite existente de errores (49, más error de lote si procede).
Los consumidores de métricas antiguas admiten el contador ausente con default cero.

Pruebas finales: 347 backend aprobadas en 72,94 s, MongoDB replica set aislado y
proveedores simulados. Ocho casos nuevos: treinta con una negativa inválida conserva
29 y pide una negativa; error repetido en segunda ronda conserva candidatas y
completa en tercera; worker publica exactamente treinta o ninguna al agotar rondas;
estructuras globales inválidas no cambian documentos/índices. Se adapta la regresión
CLI de segunda ronda para informar rechazos/incompletitud sin error global; captura
de texto, validadores estrictos directos y compatibilidad legado siguen probados.
Se actualizan expectativas de tests que antes rechazaban cualquier lote malformado.

Ruff/formato correctos en 37 archivos; construcción backend correcta. Cobertura
backend/app 1467/1528 = 96,01 % de líneas, no ramas; XML generado. Se repitió la suite
tras precisar los campos de errores cruzados, sin fallos. Persiste advertencia conocida
Starlette/TestClient. No se repite frontend: no cambia código ni contrato de práctica.
No hay dependencias nuevas. BANK_REFILL_ENABLED=false comprobado. Sin llamadas reales,
modificaciones de datos de desarrollo, README ni operaciones Git de escritura.
Guía, seguimiento y decisión existente actualizados; prueba real pendiente del autor.
## 2026-11-23 — Integración cursor/banco/reposición y demo sin proveedor real

### Inspección sin cambios iniciales

Repositorio inicialmente limpio. Se revisaron reservas, endpoints, worker, lease,
colector, publicación, pruebas y Compose. Umbral tras confirmar reserva: frontera
del banco publicado_hasta menos última secuencia del alumno <=20. Cola durable
embebida en Bancos con update atómico, claim con token/lease y recuperación al vencer.
La publicación corta inserta secuencias contiguas y frontera/métricas juntas, sin
cambiar Progreso. El orden del proveedor se conserva: no hay intercalado de modalidades.

No se detectaron fallos de integridad en escenarios probados ni se cambió producción.
Se deja explícito que la factoría habitual solo selecciona OpenRouter con flag/clave;
Anthropic directo validado en preview aún requiere conectar su selección para usarlo
como worker real. No se hace esa ampliación de configuración durante la verificación.
La garantía de publicación única no implica llamada externa exactamente una vez
tras una caída/recuperación de lease; contador durable limita las llamadas.

### Pruebas ejecutadas

Nueva test_refill_cursor_integration.py comprueba con v4 dos usuarios y dos workers:
31 iniciales/cursor10 ->21 restantes sin tarea; 30/cursor10 ->20 con una tarea;
peticiones concurrentes y repetidas conservan generacion_id y una llamada del trabajo;
30 nuevas válidas (21/6/3), secuencias contiguas sin duplicados; cursores idénticos
antes/después de publicar; bloques siguientes11–20,21–30,31–40 por alumno sin saltos.
Al llegar a40 sobre banco60 puede programarse otro trabajo legítimo; no se considera
una llamada redundante del anterior. Agotamiento con tarea pendiente y en curso:
409 banco_reponiendo, sin nuevo intento/avance; después publicar permite11–20.

Suite completa backend: 350 aprobadas en 74,72 s. Las tres nuevas se repitieron
tras ampliar la comprobación de pendiente/en_curso: 3 aprobadas en 2,70 s.
Las regresiones existentes comprueban proveedor fallido, lote incompleto sin
publicación, reintentos, lease recuperado y trabajador antiguo sin poder publicar.
Cobertura backend/app: 1467/1528 = 96,01 % de líneas; no ramas. Ruff/formato correctos
(39 archivos), sin cambios Vue ni repetición de suite frontend. Advertencia conocida
Starlette/TestClient. Se construyeron imágenes demo; frontend reutilizó build cacheado.

### Demo aislada y comprobación real de arranque

Se añade compose.refill-demo.yml y tests/demo_refill_app.py. Factoría solo de tests,
proveedor simulado inyectado, datos sintéticos, v4, treinta iniciales y90s de retardo.
Guardas de base/flag/ausencia de claves. Claves API vacías, MongoDB tmpfs exclusivo,
redes propias y puertos15173/18081. Backend y Mongo en red interna; Vue/Mongo Express
tienen red de acceso a Windows. No se usan datos ni volumen de desarrollo.

Se detectaron/corrigieron dos problemas solo de la demo: Uvicorn como consola no
incluía /app en su path al cargar módulo de tests (se usa python -m uvicorn), y la
red interna no publicaba puertos en Docker Desktop (se añadió red de acceso solo
a Vue/Mongo Express). No hubo cambios en código de producción.

Arranque comprobado: Vue200, /api/health200 y MongoExpress401 sin credenciales.
Inventario de la demo: trainer_demo_refill,30 preguntas,0 usuarios/cursores y v4 activa;
ambas claves LLM ausentes. No se ha probado la UI con clics: el flujo está cubierto
por pruebas API. Se documentan dos ventanas de navegador y los campos a observar
en Mongo Express, y se retira después el proyecto efímero de demo/pruebas.
BANK_REFILL_ENABLED=false normal comprobado antes y después; sin llamadas reales,
modificaciones de datos/volumen normal, Git de escritura ni README. Guía y seguimiento
actualizados. Riesgo pendiente: seleccionar proveedor Anthropic antes de habilitar
reposiciones reales; no confundir diversidad del lote con la de cada intento.
## 2026-11-23 — Diagnóstico HTTP402 seguro de OpenRouter y workspace

Se confirmó el punto de pérdida de información: OpenRouterProvider descartaba
cuerpo HTTP no200. Ahora OpenRouterError admite diagnostic opcional compatible con
el handler ya existente en preview_openrouter. Para402 solo se extraen message/code
y metadata.limit_source/remedy_hint (tipos escalares admitidos), con límite64KiB y
longitud de texto1000. Se descartan otros campos y se redactan todos los SecretStr
configurados, claves/tokens/Authorization Basic/Bearer, emails, URLs e identificadores.
No se escriben logs, archivos ni cabeceras; str(error) continúa controlado.
Errores de otros estados y prohibición de reintentar permanecen.

Verificación local de solo lectura: modelo Compose/runtime idéntico
anthropic/claude-haiku-4.5, clave OpenRouter presente e idéntica entre ambos por
comparación en memoria (sin imprimir clave, hash o fragmentos). El código usa esa
clave en Authorization, restringe proveedor a Anthropic sin fallback, y mantiene
TLS/BYOK. BANK_REFILL_ENABLED=false en configuración y contenedor normal.
No se ha comprobado saldo, clave/workspace ni causa real del402 contra la API.
El diagnóstico anterior no permite distinguir esas causas y no se recomiendan compras.

Documentación primaria revisada: modelo oficial de OpenRouter, aislamiento de claves
BYOK por workspace y límites. La documentación fuente oficial de GET /api/v1/key
incluye workspace_id. Se añade scripts/check_openrouter_workspace.py, opcional,
solo lectura: compara contra UUID esperado y devuelve únicamente coincidencia y
estado HTTP. No se usa automáticamente ni imprime ID/label/clave; null indica
no verificable. Solo se ha probado con HTTPX MockTransport. No requiere credencial
de gestión ni altera proveedores, workspaces o límites. Fuente documentada en guía.

Pruebas finales pertinentes: 83 aprobadas sin red en test_openrouter.py y
test_anthropic.py; cinco integraciones MongoDB excluidas. Diecinueve casos nuevos:
variantes de fuente402, ausencia de campos, tipos malformados, HTML, cuerpo grande,
redacción de secretos/Authorization/emails/IDs, CLI y única llamada, y comprobación
workspace coincidente/distinto/ausente/inválido. Cobertura del módulo openrouter:
108/109 = 99,08 % de líneas; no cobertura global. La primera invocación de cobertura
usó ruta de archivo como módulo y no produjo informe; se corrigió a app.openrouter
antes del resultado final. Se corrigió longitud de línea en test antes de Ruff final.
Ruff/formato correctos (40 archivos), imagen backend construida, ayuda del nuevo
comando ejecutada sin red. Advertencia conocida de Starlette/TestClient.

Archivos: app/openrouter.py, tests/test_openrouter.py y nuevo script de comprobación.
Guía/devlog/seguimiento actualizados; sin dependencias, cambios Docker/.env,
publicación, llamadas reales, compra de créditos, README ni Git de escritura.
Se conservan los cambios no confirmados de la demo anterior. Prueba real de una
pregunta pendiente del autor con --proveedor openrouter --modo diagnostico.
## 2026-11-23 — Anthropic directo como proveedor único de generación

### Objetivo y decisión
Simplificar el flujo operativo por decisión del autor: usar ANTHROPIC_API_KEY
con el adaptador directo ya existente. El feedback sigue pendiente; no se añade.
Se mantiene la interfaz GenerationProvider y su inyección para pruebas aisladas.

### Implementación
- La factoría de FastAPI selecciona AnthropicProvider cuando BANK_REFILL_ENABLED
  está activo. Falta/clave marcador causa un error claro sin fallback; con false
  el servidor arranca sin proveedor y no simula reposición pendiente en Vue.
- Modelo configurable ANTHROPIC_MODEL, Haiku 4.5 por defecto. Se elimina OpenRouter
  de Settings, Compose y .env.example. Archivos .env y schema2/schema3 intactos.
- Se retiran app/openrouter.py, test_openrouter.py y los comprobadores exclusivos
  de TLS/workspace OpenRouter. El contexto TLS necesario se extrae a http_tls.py;
  HTTPX y el overlay CA existente se conservan. Sin dependencias nuevas.
- preview_openrouter se renombra preview_generation y pierde --proveedor. Sigue
  leyendo el prompt activo y usa el mismo colector que la reposición: validación
  por pregunta, deduplicación por enunciado, cuotas y rondas. Se conservan tokens,
  ID, stop_reason y diagnóstico seguro/captura opcional de texto.
- Se elimina byok_confirmado del informe/transporte transitorio. No era un campo
  persistido en GenerationMetrics; no se migran ni reinterpretan registros antiguos.
- refill_once consulta primero y requiere --ejecutar para un trabajo real de
  Present Simple A1. Usa request/claim/process sin bucle; claim admite restringir
  banco. Respeta umbral, tareas existentes, lease y publicación exacta transaccional.
  Puede necesitar varias llamadas dentro de las rondas permitidas. Flag false.
- Scripts de adopción conservan ahora la configuración Anthropic existente. La
  prueba PowerShell utiliza valores ficticios y no toca el .env del usuario.

### Comprobaciones efectivamente ejecutadas
- Suite completa: 327 passed, 1 advertencia Starlette/TestClient, 79,02 s.
- MongoDB 8.0.15 replica set en proyecto trainer-anthropic-only-tests, tmpfs y bases
  aleatorias trainer_test_*. Proveedor HTTPX MockTransport o inyectado, sin API real.
- Nuevas regresiones (10 casos): TLS, ausencia/clave vacía/marcador sin fallback,
  flag false con clave, factoría directa + dos alumnos + 30 publicadas frente a
  fallo HTTP503 sin publicación, ciclo único consulta/ejecución frente a fallo,
  previsualización bloqueada si reposición continua está activa.
- Se conservan los escenarios generales de concurrencia, umbral 21/20, agotamiento,
  cuotas, rondas incompletas, leases, recuperación, autorización y autoguardado.
- Cobertura de líneas backend/app: 1404/1464 = 95,90 %, informe XML generado.
  No es cobertura de ramas, de scripts ni del frontend. El recuento de pruebas
  disminuye al retirar las exclusivas de OpenRouter, no por omitir suites restantes.
- Ruff y formato correctos; Compose normal y demo válidos; imagen backend construida.
  Adopción PowerShell simulada correcta, con conservación de clave ficticia y rechazo
  sin volumen. BANK_REFILL_ENABLED=false confirmado en .env sin imprimir secretos.

### Límites y revisión manual
No se ejecutan llamadas Anthropic ni se altera la base o el volumen de desarrollo.
La imagen nueva no se despliega sobre el contenedor normal durante este trabajo.
No se valida CI/Sonar remoto; frontend no cambia ni se vuelve a ejecutar su suite.
Guía vigente en COPIA_RESTAURACION.md: comandos nuevos, prueba única y diferencias
frente al funcionamiento continuo. Actualizados seguimiento y ampliación ADR-011;
ambos documentos siguen excluidos de Git por la configuración preexistente.
No se modifica README ni se realizan staging, commits, pushes o cambios de rama.

Comprobación final del mismo cambio: las diez regresiones de test_provider_runtime
se repitieron tras añadir modelo/prompt_version al resumen JSON del ciclo único y
pasaron (3,85 s). Ruff/formato siguen correctos. El validador de cobertura resuelve
los 17 archivos de backend/app. Compose normal/demo válidos; sin coincidencias de
secretos locales en archivos nuevos/modificados no ignorados y git diff --check
correcto. Flag false verificado también en el contenedor habitual. README intacto,
rama develop sin staging. La imagen final se reconstruyó sin desplegar el backend.

## 2026-11-23 — Intercalado determinista de modalidades al publicar

### Objetivo
Evitar que las candidatas agrupadas por el proveedor se publiquen como largas
series homogéneas que reduzcan la variedad de los intentos secuenciales de diez.

### Implementación y decisión
Se añade interleave_modalities en app/generation.py, llamada únicamente desde el
punto común BankRefiller.publish para prompts v4 o posteriores. Se ejecuta después
de comprobar duplicados, cantidad exacta y cuotas del tema/nivel, antes de asignar
las secuencias del lote nuevo, dentro de la misma transacción de publicación.

Se emplean turnos ponderados suaves: por posición, cada modalidad acumula su cuota;
se extrae la pregunta de la cola no vacía con mayor saldo y se resta el tamaño del
lote de su saldo. Empates: afirmativa, negativa, interrogativa. Pesos = cantidades
enteras ya validadas del lote, sin añadir porcentajes globales ni recalcular cuotas.
Se conserva FIFO dentro de cada modalidad y se reordenan referencias a los mismos
objetos, sin modificar texto, respuestas, distractores ni metadatos. Sin aleatoriedad,
dependencias nuevas, migraciones ni cambios de prompt/ficha, frontend o reservas.

Para 21/6/3 se repite tres veces A,A,N,A,A,I,A,A,N,A: cada bloque del lote de diez
contiene 7/2/1 y no hay más de tres afirmativas consecutivas. Cantidades pequeñas,
cuotas cero y otros repartos se mantienen exactos; no se garantiza 7/2/1 para
cualquier cantidad o proporción. No se altera un tramo anterior del banco para
mezclarlo con el lote nuevo. Los documentos publicados, los snapshots y Progreso
no se escriben durante este reordenamiento. Lotes legados sin modalidad conservan
su orden. La previsualización no publica y conserva el orden de candidatas del
colector; la ordenación definitiva se aplica al publicar, también con refill_once.

### Comprobaciones efectivamente ejecutadas
- 15 pruebas unitarias nuevas: 21/6/3, bloques de diez, rachas máximas, tamaños
  1/2/3/5/10/13/30/31/50, cuotas cero, otros temas/repartos, desempates, determinismo,
  estabilidad FIFO, identidad/contenido sin mutaciones y rechazo de modalidad ausente.
- Suite backend completa: 342 passed, una advertencia conocida de Starlette/TestClient,
  79,55 s. Cobertura de líneas de backend/app: 1421/1481 = 95,95 %; XML generado.
- Integración reforzada: proveedor agrupado, publicación 30 consecutivas con tres
  bloques 7/2/1; documentos previos y snapshots idénticos, cursores independientes
  intactos. Comparación íntegra de contenido y trazabilidad publicados para 5 y 30.
- Ruff/formato correctos, construcción de imagen backend y git diff --check correctos.
- MongoDB replica set tmpfs exclusivo trainer-interleaving-tests con bases aleatorias;
  proveedores simulados. Sin llamadas reales ni cambios en el volumen de desarrollo.
- BANK_REFILL_ENABLED=false comprobado en .env y en el contenedor habitual.

### Seguimiento
Guía operativa, seguimiento general y ampliación de la decisión técnica actualizados.
No se crea otro ADR para esta función acotada. No hace falta activar otra vez v4:
basta desplegar la imagen nueva cuando el autor decida. No se recrea aquí el backend
habitual. Sin cambios de README ni operaciones Git de escritura; se conservan los
cambios previos no confirmados de Anthropic y la demo. CI remoto no ejecutado.

## 2026-11-24 — Ensayo aislado del disparador automático con Anthropic

El ensayo real anterior con refill_once, comunicado por el autor (10→40 y treinta
válidas), comprueba el worker/publicación, pero no el disparo HTTP: refill_once
llama directamente a request/claim/process. Con BANK_REFILL_ENABLED=false, create_app
no instala proveedor y after_reservation no crea tarea; el aviso de agotamiento
recibido es el comportamiento previsto. No hace falta corregir ese mensaje.

La ruta POST /tests confirma el snapshot/cursor y después llama after_reservation.
El umbral es publicado_hasta - última secuencia reservada del alumno <=20. Un único
subdocumento Bancos.reposicion se crea con update_one condicional; pendiente o en
curso no se reemplaza por otro alumno. El worker reclama con token/lease, llama
al proveedor fuera de la transacción y publica el lote exacto en otra transacción.
El lease protege publicación única, no una facturación exactamente una vez tras
caídas. La configuración normal tiene reintentos: no conviene habilitarla para
un ensayo que pretende estar limitado a un único trabajo.

### Preparación implementada (sin tocar producción)
- compose.refill-trial.yml es un overlay EXCLUSIVO de compose.test.yml. Proyecto
  trainer-refill-trial, MongoDB replica set tmpfs sin puertos ni volumen de desarrollo,
  base trainer_refill_trial. CA local de .tools/ca-bundle.pem usada en build y ejecución;
  TLS permanece activo. Clave Anthropic solo por interpolación del .env privado.
- scripts/trial_automatic_refill.py se niega a ejecutar por defecto. Exige opción
  --autorizar-anthropic y verifica base, hostname, usuario y replica set de pruebas;
  rechaza una base con colecciones existentes y no borra ni reinicia sus datos.
- El arnés usa las rutas reales con HTTPX ASGITransport y el lifespan real de FastAPI,
  sin puertos HTTP, Vue ni Nginx. Crea contenido de ensayo (30 publicadas), activa v4
  solo allí, registra dos alumnos ficticios y hace login/reserva mediante la API.
- Detiene el worker durante preparación y las dos peticiones para observar la tarea
  pendiente: ambos cursores llegan a10, quedan20, y el generacion_id es el mismo.
  Después arranca BankRefiller.run real; no llama a request/claim/process manualmente
  para crear el disparo. Comprueba publicación30→60, secuencias31–60, duplicados,
  cuotas21/6/3 y conservación íntegra de cursores/snapshots/preguntas previas.
- Un intento de worker, hasta tres rondas, timeout180s y lease210s. Detiene el worker
  tras éxito/error; no hace más reservas después. La base usada bloquea una segunda
  ejecución del ensayo. Una cancelación no anula una petición ya enviada al proveedor.

### Evidencia efectivamente ejecutada
62 pruebas pertinentes aprobadas (23,23 s), incluidas ocho nuevas del arnés y suites
de umbral21/20, dos alumnos/workers, leases/concurrencia, intercalado y proveedor.
Solo MockTransport/proveedores simulados y MongoDB aislado trainer-trigger-prep.
Regresiones nuevas: éxito con30 y cursores10/10 intactos, HTTP503 con una llamada y
cero publicadas, lote incompleto con tres rondas y cero publicación parcial,
protección de entorno/límites, autorización y bloqueo de segunda ejecución.
Las ocho nuevas se repitieron tras ajustar diagnóstico/resumen: aprobadas (2,55 s).
Ruff/formato (42 archivos), sintaxis Compose y construcción de imagen del ensayo
correctos. CLI ejecutada sin autorización: bloqueo confirmado antes de Settings,
conexión o llamada LLM. No se recalcula cobertura ni se repite toda la suite backend,
porque no se modifica app/ ni frontend. Advertencia conocida de Starlette/TestClient.

Flag false comprobado en .env y contenedor habitual. Sin llamadas reales, escrituras
en desarrollo, cambios de README ni operaciones Git de escritura. La reposición
real del disparador queda PENDIENTE de autorización expresa y de revisar su informe.
Procedimiento reproducible y limpieza en COPIA_RESTAURACION.md. Se conserva el estado
previo no confirmado del repositorio; seguimiento actualizado.

## 2026-11-24 — Correcciones autorizadas antes del PR: seguridad y métricas

### Versiones y alcance
- MongoDB 8.0.15 →8.0.38 en Compose habitual, test y demo. El ensayo automático
  hereda test. Es la última revisión pública 8.0 en las notas oficiales consultadas;
  8.0.39 (18 de noviembre) figura como Atlas Only. Imagen oficial confirmada en
  Docker Registry. Se conservan replica set, inicialización, índices y volúmenes.
- PyMongo 4.18.2 →4.18.3, parche de BSON Regex/CVE-2026-106435 sin migración de API.
- pip25.0.1 →26.3 fijado antes de instalar requisitos en Dockerfile normal y de test.
  TLS/CA continúan activos. No se añade pip como dependencia de aplicación.
- Frontend: ESLint10.12.0 →10.15.0, @vue/test-utils2.5.1 →2.6.0 y Happy DOM20.14.6
  →21.0.4. El cambio mayor de Happy DOM es necesario para los avisos identificados;
  sus nuevas restricciones predeterminadas de carga CSS/iframe no afectan a la suite.
- Tras esas actualizaciones quedaban cinco avisos moderados en la cadena de
  js-beautify. Overrides limitados a esa cadena: glob14.0.6 y minimatch11.0.9 dentro
  de editorconfig. No se fuerza todo el árbol ni se usa npm audit fix --force.
  Es una excepción transitoria de dependencias dev: retirar al corregirse los rangos
  upstream. Se verifica wrapper.html() con una prueba adicional; Vue/Vue Router y
  el flujo funcional se conservan. package-lock actualizado; npm ci reproducible.

### Conservación de métricas
El colector crea una entrada de ronda después de reservar presupuesto y antes de
llamar al proveedor. El worker recibe una referencia al progreso en memoria y puede
resumirlo aunque una ronda posterior lance una excepción o agote el timeout.
Se conservan recibidas conocidas, candidatas, rechazos, duplicados y excedentes.
Cada ronda registra ID/stop_reason si están disponibles y consumo comunicado.
No se persisten cuerpos, cabeceras ni mensajes arbitrarios de errores del proveedor.

Tokens totales permanecen null si alguna ronda no informa consumo; los campos
*_conocidos conservan el subtotal comunicado (null si no hay ninguno). Cero solo
se utiliza si el proveedor lo comunica. preguntas_recibidas es la suma observada;
preguntas_recibidas_completas distingue si se conoce el conteo de todas las rondas.
Se añaden campos con valores por defecto para leer métricas anteriores sin migración.

La trazabilidad/métricas acumulan reintentos del mismo generacion_id, con numeración
de rondas durable; se conservan errores previos y límites existentes (hasta cinco
rondas configurables, error agregado acotado a50). Las candidatas válidas representan
el intento de generación actual; las rondas guardan los valores anteriores. No se
persisten candidatas para recuperarlas tras caída ni se crean prompts de completado.
El snapshot de trazabilidad se toma del colector que hizo la llamada. Publicación
sigue exacta/transaccional, y no escribe Progreso o Tests. Preview adjunta métricas
acumuladas al diagnóstico controlado del fallo. Ninguna llamada real realizada.

### CI y TLS
El workflow construye el contenedor de test y ejecuta ruff check y ruff format
--check antes de pytest. Después usa --no-build; pytest se ejecuta una sola vez.
Cobertura, artefactos y SonarCloud conservados; Actionlint correcto.
Use-Phase3Environment conserva COMPOSE_FILE/COMPOSE_PATH_SEPARATOR compatibles del
origen y del destino (prioridad al destino), incluida la CA. Comprueba paths locales
existentes y base docker-compose.yml; bloquea stacks incompatibles o overlays ausentes
antes de escribir. Prueba PowerShell usa únicamente entorno y certificado ficticios,
conserva secretos de prueba y verifica bloqueo por volumen ausente. .env real intacto.

### Evidencia ejecutada
- Backend completo:357 passed, una advertencia Starlette/TestClient,75,69s. Frente a
  auditoría350, siete regresiones nuevas:29 candidatas y fallo segunda ronda con/sin
  consumo comunicado, variantes de contrato/duplicados/excedentes, reintento, timeout
  y preview sin escritura. Cursor, snapshots y banco sin publicación parcial.
- Cobertura de líneas backend/app:1497/1555=96,27 % (anterior95,95 %). XML válido,
  17 archivos resueltos. No incluye scripts ni es cobertura de ramas.
- Frontend:78 passed (antes77), líneas98,40 %, ramas93,42 %, sin descenso; ESLint,
  Prettier, build y LCOV correctos. El archivo nuevo necesitó Prettier antes de la
  ejecución final satisfactoria; no se relajó ninguna regla.
- Ruff/formato43 archivos correctos, Actionlint y Compose habitual/réplica/demo/ensayo
  válidos. Imágenes construidas en proyectos trainer-security-build/fixes, sin
  reemplazar los contenedores/imágenes etiquetadas del proyecto habitual.
- pip check correcto; pip-audit sin vulnerabilidades conocidas (antes PyMongo ypip).
  npm audit completo y --omit=dev:0 avisos (antes8:7 moderados y1 alto).
  Bandit sin hallazgos. Las instalaciones efímeras muestran el aviso normal de pip
  sobre root; no se ha suprimido. Advertencia Starlette continúa pendiente.

### Ensayo de actualización y restauración
Con MongoDB8.0.15 en volumen EXCLUSIVO de proyecto trainer-security-upgrade-24b42a4a
se crearon usuario ficticio, resultado completado, pendiente con borrador y progreso.
Se hizo dump, se recreó ese mismo servicio con8.0.38 conservando el volumen y se
restauró el archivo en otra base.31 documentos restaurados,0 errores. Documentos e
índices idénticos antes del arranque; aplicación verificó login, perfil, resultado,
borrador y entrega. Comprobador reutilizado sin relajar sus guardas. Primer arnés
privado bloqueado por un prefijo de BD incorrecto; corregido solo el nombre de ensayo.
Evidencia privada en .tools/security-upgrade-proof/24b42a4a3ec644a4b384ca8cdabf489c.
El volumen temporal se retiró. No se leyó ni modificó contenido real para este ensayo.

### Estado y límites
Contenedor habitual consultado de solo lectura: sigue mongo:8.0.15, detenido. Su
configuración mantiene BANK_REFILL_ENABLED=false, igual que .env. No se actualizó
volumen, credencial ni contenedor de desarrollo. Procedimiento seguro manual con
inventario, copia previa, mismo volumen y comparación antes/después en la guía.
No ejecutar un up habitual antes del backup. No se modifica FCV, README, contratos
legados, herramientas de recuperación, prompts o funcionalidad. Sin Git de escritura.
CI/Sonar remoto y actualización real de desarrollo siguen pendientes del autor.

Fuentes primarias:
- https://www.mongodb.com/docs/v8.0/release-notes/8.0/
- https://pymongo.readthedocs.io/en/4.18.3/changelog.html
- https://pip.pypa.io/en/stable/news/
- https://github.com/capricorn86/happy-dom/releases/tag/v21.0.4


## 2026-12-04 — Correcciones de SonarCloud del PR 3 sin cambios funcionales

### Objetivo y diagnóstico verificable
Se consultó de solo lectura el listado público real de SonarCloud del PR 3
(proyecto agusbhb_tfg-english-app): 85 incidencias, incluidas las 13 altas
(siete S1192 y seis S3776). El Quality Gate remoto anterior falla por fiabilidad C;
no se ejecuta ni se da por superado un análisis remoto nuevo en esta tarea.

### Cambios implementados
- S5850/S6019: se sustituye el delimitador de la sección «Ejemplos revisados»
  por dos búsquedas de encabezados. El límite es el siguiente encabezado exacto
  de nivel dos o el fin del documento; los niveles uno/tres y otros contenidos
  internos permanecen dentro de la sección. No se convierte el cuantificador
  no codicioso en codicioso. Se elimina la alternancia ambigua del delimitador.
  No se modifica ningún texto de prompt ni ficha pedagógica.
- S9073: separadas las 44 aserciones compuestas reportadas, más once del mismo
  patrón observadas durante la revisión. Se conservan todas las condiciones.
- S5778: la preparación se extrae de los 20 bloques reportados y de otros once
  con llamadas anidadas del mismo patrón. Cada bloque conserva la operación que
  debe fallar; no se eliminan escenarios ni se amplían las excepciones aceptadas.
- S1192: constantes locales para el mensaje de contrato Anthropic, las cinco
  rutas de campos de reposición y la etapa MongoDB $match. No existían constantes
  equivalentes reutilizables; no se crea una abstracción de consultas adicional.
- S3776: AnthropicProvider.generate separa transporte de lectura del envoltorio,
  diagnóstico, JSON, validación de mensaje/contrato y métricas. El parser privado
  conserva contexto cohesionado y captura el diagnóstico antes de rechazar una
  respuesta truncada. El colector separa métricas de ronda, validación individual,
  selección de candidatas y cuotas. La reposición separa agregación de métricas,
  presupuesto durable de rondas y validación/intercalado dentro de la transacción.
  create_app delega ciclo de vida y registro; ModalBankQuestion delega validadores
  por modalidad. Sin cambio de endpoints, modelos persistidos o contratos públicos.
- S3358/S1066/S9454/S1481: se eliminan dos ternarios anidados, se combina el control
  de distribución, se usa extend en el seed y se descarta explícitamente el texto
  de contexto no utilizado por el worker.
- Web:S6819: output nativo en el aviso de reposición, conservando el párrafo de
  presentación y verificándolo en la prueba existente de Vue.

### Responsabilidades y garantías preservadas
No hay llamadas al proveedor en transacciones. El lease, token de propiedad,
relectura de duplicados, cantidad exacta, cuotas e intercalado se siguen comprobando
al publicar en la misma transacción; no se modifica Progreso ni Tests. No hay
publicación parcial. Se mantienen compatibilidad legada, autorización, snapshots,
corrector y borradores. Los totales desconocidos continúan siendo null y los
subtotales conocidos y errores de rondas fallidas se conservan. Se retiró también
una copia redundante del mismo procesamiento de diagnóstico en el colector.

### Evidencia local ejecutada
- Suite backend final: 361 passed, sin omisiones, con MongoDB 8.0.38, replica set,
  autenticación y almacenamiento tmpfs del proyecto exclusivo trainer-sonar-fixes.
  Incluye reservas concurrentes, publicación atómica, cursores, fallos de rondas,
  contratos y seguridad. Tiempo final 80,28 s. Antes: 357 pruebas.
- Cuatro casos parametrizados nuevos: sección posterior, final del documento,
  sección ausente y encabezados de otros niveles. Además, ensayo diferencial de
  500 documentos sintéticos reproducibles contra la expresión original: iguales.
- Cobertura backend/app: 1569/1627 líneas = 96,44 % (antes 1497/1555 = 96,27 %).
  XML comprobado: 17 archivos resueltos. No es cobertura de ramas; la refactorización
  cambia el denominador. Prompts alcanza 100 % de líneas con estos casos.
- Frontend: 78 passed; líneas 98,40 %, ramas 93,42 %, igual que antes. Se refuerza
  la aserción del aviso nativo output. ESLint, Prettier, build y rutas LCOV correctos.
- Ruff check y ruff format --check: correctos, 43 archivos. git diff --check correcto.
  Ninguna regla, exclusión, umbral o NOSONAR introducido.
- Estimador local basado en el visitante de complejidad publicado por SonarSource:
  reproduce exactamente los seis valores anteriores. Tras la extracción estima
  collect_generation_batch 76→13, process 65→12, create_app 24→14, publish 17→8,
  generate 47→0 y modality_structure 20→4. Ninguna función auxiliar de esos módulos
  supera 15 en ese estimador. No equivale al análisis oficial de SonarCloud.

### Límites y pendientes
La comprobación inicial de una selección de pruebas sin MongoDB tuvo omisiones y
no produjo cobertura por ejecutarse desde backend; se sustituyó por la suite final
completa desde la raíz, sin omisiones y con XML válido. No se usa aquella ejecución
parcial como evidencia de cobertura. Continúa la advertencia preexistente de
Starlette/TestClient sobre httpx; no se cambia esa dependencia fuera del alcance.

BANK_REFILL_ENABLED=false verificado en .env; no se arrancan servicios habituales,
no se usan claves reales ni se alteran datos/volúmenes de desarrollo. Entorno de
integración retirado al finalizar. Sin cambios en README, prompts/fichas, dependencias,
CI o configuración de Sonar. Sin operaciones Git de escritura. Seguimiento y decisión
técnica interna actualizados (permanecen excluidos por la configuración Git existente).
Pendiente del autor: revisar diff, versionar manualmente y reejecutar el análisis
remoto del PR para confirmar resolución de las 85 incidencias y el Quality Gate A.


## 2026-12-08 — Registro de cierre de generación/reposición y decisión de feedback

### Objetivo y procedencia de la evidencia
Reflejar el cierre del incremento comunicado por el autor y corregir los resúmenes vigentes. Esta fecha es la del registro documental; no se atribuyen fechas no proporcionadas al merge ni a las ejecuciones remotas. Se conserva el historial, incluidos los pendientes que eran correctos cuando se escribieron.

### Cierre e integración
- PR nº 3 fusionado correctamente de develop a main: https://github.com/agusbhb/TrAIner/pull/3.
- Commit de integración 01f2784. Comprobación local de solo lectura: main, develop y sus referencias origin/main/origin/develop coinciden; árbol limpio antes de editar documentación.
- GitHub Actions superado en main y develop, según confirmación del autor.
- Quality Gate SonarCloud main aprobado, según confirmación del autor: 96,41 % de cobertura de código nuevo, 0 % de duplicación y 0 Security Hotspots. La vinculación con el repositorio renombrado está confirmada por el autor; no se realiza un nuevo análisis o consulta remota en esta tarea.
- Repositorio público renombrado de tfg-english-app a TrAIner; origin comprobado como https://github.com/agusbhb/TrAIner.git. Se actualizan exclusivamente las tres referencias de nombre del README autorizadas expresamente: URL de clonación, cd posterior y raíz ilustrativa del árbol. La carpeta local no se renombra.
- Se conservan identificadores de Docker, MongoDB y SonarCloud; la clave agusbhb_tfg-english-app sigue siendo deliberadamente válida.

### Validaciones reales ya realizadas
El autor confirma generación de preguntas y reposición automática con Anthropic directo, banco compartido, cursores individuales, intercalado de modalidades y publicación atómica. Las comunicaciones previas incluyen previsualización correcta de cinco preguntas y de un lote de treinta con prompt v4, distribución 21/6/3, ausencia de duplicados y recuperación de una pregunta inválida mediante una segunda ronda; también reposición real de 10 a 40 preguntas mediante refill_once y validación posterior del disparador automático.

Las pruebas aisladas de concurrencia, recuperación, rollback, agotamiento, validación y fallos están registradas en las entradas anteriores. No se atribuyen al proveedor real todos los escenarios adversariales simulados ni se afirma facturación exactamente una vez. No se inventan tiempos, importes, tokens adicionales o identificadores de ejecuciones no aportados.

La última regresión local registrada permanece en 361 pruebas backend aprobadas, cobertura de líneas backend 96,44 %, y 78 frontend aprobadas, cobertura de líneas 98,40 %. Esos resultados no se vuelven a ejecutar. El 96,41 % de SonarCloud corresponde a código nuevo y no sustituye la cobertura local de todo el backend.

### Documentación vigente y alcance cerrado
SEGUIMIENTO_CONTROL_TFG actualiza fases, entregables, decisiones, riesgos y próximos pasos. DECISIONES_TECNICAS actualiza resumen y registro de ADR, señalando como históricos el diagnóstico inicial y los bloques previos de OpenRouter/BYOK. Anthropic directo es el proveedor operativo vigente; selección inicial y primera llamada real ya no figuran como trabajos pendientes en los resúmenes actuales.

El cierre cubre generación y reposición automática; no declara completados tests mixtos, preparados, histórico completo de costes ni evaluación pedagógica/comparación experimental sistemática. No se afirma una nueva actualización del contenedor o volumen habitual de MongoDB, ni se inspeccionan sus datos o versión instalada en esta tarea.

### Decisión aprobada para el siguiente incremento
Se registra ADR-012 (aceptada, no implementada) y D-15: worker especializado en feedback, inicialmente ejecutado como segunda tarea asíncrona dentro del backend, reutilizando infraestructura común cuando resulte conveniente.

La corrección y la calificación seguirán siendo deterministas. El LLM se utilizará exclusivamente para proporcionar feedback pedagógico sobre respuestas incorrectas; no decidirá ni sobrescribirá nota, aciertos, soluciones o respuestas definitivas. El resto de las decisiones del feedback permanece pendiente de diseño. Esta actualización no autoriza ni implementa el incremento.

### Comprobaciones y límites de esta tarea
Solo lectura de código/configuración y operaciones Git de consulta, más edición de los cuatro documentos autorizados. Se comprueba el diff y que los cambios versionados son únicamente documentales; los dos documentos internos continúan excluidos por la configuración existente. No se modifica .gitignore ni otra configuración.

BANK_REFILL_ENABLED=false verificado y conservado. Sin llamadas a Anthropic, arranque de contenedores, instalación de dependencias, cambios funcionales, datos, credenciales u operaciones Git de escritura. No se ejecutan suites por tratarse de una actualización documental. No se revelan secretos.


## 2026-12-09 — Feedback pedagógico F1: infraestructura común y persistencia

### Objetivo y secuencia
Implementar únicamente infraestructura común de Anthropic, catálogo de etiquetas y contratos privados, conservando el motor de práctica. Se revisaron AGENTS.md, ADR-012, seguimiento y devlog. Antes de tocar los modelos se ejecutaron148 regresiones de Anthropic, generación por rondas, intercalado, métricas, proveedor y reposición: todas aprobadas en MongoDB aislado. No se implementa todavía el worker de feedback, su prompt operativo o la interfaz.

### Infraestructura y compatibilidad
anthropic_client.py reúne HTTPX asíncrono, autenticación, TLS, errores controlados, JSON Schema, sobre Messages y lectura de métricas. Recibe límites explícitos; no importa preguntas, bancos, contratos de generación ni Settings de reposición. llm_contracts.py define los metadatos neutrales; GenerationResponse los reutiliza. anthropic.py conserva el adaptador y validadores de generación, diagnóstico, captura optativa redactada y exportaciones usadas por CLI/pruebas. No se añade SDK, dependencia, fallback o reintento HTTP oculto.

### Modelo documental y catálogo
Se añade EtiquetasError a las siete colecciones: _id, codigo, nombre, ambito general/especifico, descripcion de clasificación, feedback_teorico nullable y activo. Índice codigo ascendente único, además de _id; sin ejemplos, versionado o borrado automático. Validación de código, texto, longitud y boolean estricto.

El seed_data/etiquetas_error.json prepara 4 generales y 6 específicas Present Simple A1, con criterio y teoría breve en castellano. No incluye categoría residual. Los cursos y temas de Asignaturas admiten etiquetas_error_ids sin duplicados; el seed asocia específicas al tema A1, sin equiparar curso académico y MCER. Las generales se recuperan automáticamente. error_labels.py valida existencia/ámbito, conserva referencias inactivas y selecciona la unión de etiquetas activas. No se exponen referencias internas nuevas en el catálogo público.

StudentAnswer añade etiqueta_error_id nullable, conserva feedback nullable acotado y prohíbe feedback/etiqueta en correctas, explicación sin etiqueta y explicación LLM de vacías. feedback_proceso es independiente del estado completado del test, con estados pendiente/en_curso/completado/error/no_necesario, identidad, intentos, fechas, token/lease/reintento/error y métricas internas. Se reutilizan prompt_evaluacion_id/version y modelo_evaluacion de Tests; no se altera la nota ni el snapshot.

Se comprobó que feedback_ia y etiquetas_error globales no tenían consumidores funcionales y se retiraron del contrato. Un validador de lectura admite únicamente los antiguos valores null/[] sin mutar el input ni la BD. Contenido antiguo no vacío exige migración explícita: no se pierde silenciosamente. No se elimina ni reinicializa ningún documento habitual.

La asignación de respuesta_vacia se realiza después de grade mediante not respuesta_dada.strip(), consultando la etiqueta general activa y conservando el texto original. grade permanece idéntico. Si no está poblada o activa la etiqueta, se preserva la corrección con referencia null, sin llamar al LLM. No se encolan tareas de feedback en esta fase.

### Decisiones aprobadas y alcance posterior
ADR-012 registra worker especializado como segunda tarea asíncrona, sistema híbrido personalizado/teoría, castellano breve y directo, una etiqueta máxima, generales/específicas activas dinámicas en prompt, códigos hacia el LLM y ObjectId persistido, exclusión de correctas/vacías, null para no clasificables y ausencia de feedback general o historial detallado público. También estadísticas deterministas por tema/nivel, polling cada 3 s hasta 7 consultas/21 s sin cancelar worker, reutilización de tareas durables y configuración independiente. Estos mecanismos futuros no se presentan como implementados.

### Pruebas y resultados reales
- Primera barrera: 148 regresiones aprobadas antes de cambiar datos/modelos.
- Regresión completa final: 409 passed, sin omisiones, 84,65 s; 361 existentes y 48 nuevas. Pruebas nuevas: 34 de contratos, 13 de catálogo/persistencia y 1 de transporte neutral con JSON no educativo. No se eliminan escenarios existentes.
- Cobertura de líneas backend/app: 1733/1792 = 96,71 %, frente al 96,44 % anterior. XML válido, 20 módulos. No equivale a cobertura de ramas ni a código nuevo de Sonar.
- Frontend: 78 passed, 98,40 % de líneas y 93,42 % de ramas. ESLint y build aprobados. LCOV con 11 archivos resueltos.
- Prettier: el primer check sobre copia de los archivos Windows falla en 23 archivos por CRLF preexistentes. git ls-files --eol confirma índice LF/checkout CRLF. Check posterior aprobado sobre copia efímera normalizada aLF; frontend y configuración original permanecen intactos. No se oculta el resultado inicial.
- Ruff check y ruff format --check: 49 archivos correctos. Validación de JSON/índices, selección por tema/curso, desactivación histórica, seed repetido y bloqueo de migración destructiva aprobados. Corrector y código del worker de reposición sin cambios funcionales.
- Se mantiene la advertencia preexistente Starlette/TestClient sobre HTTPX. No se repiten ni dan por validados CI/Sonar remotos.

### Entorno, riesgos y siguientes pasos
Se arrancó únicamente el proyecto trainer-feedback-phase1 con MongoDB 8.0.38, réplica autenticada y tmpfs; fixtures con bases aleatorias y limpieza. Pruebas con MockTransport y proveedores simulados, ninguna llamada real. No se arrancó el stack habitual ni se cambió su volumen, credenciales o BANK_REFILL_ENABLED=false. No hay cambios en README, dependencias, Compose, .gitignore o reglas de calidad. Sin operaciones Git de escritura.

El seed conserva Asignaturas existente mediante $setOnInsert: no injerta referencias sobre un catálogo editado. Antes de adoptar en desarrollo habrá que aprobar incorporación de asociaciones o base nueva, sin ejecutar ahora una migración. Un catálogo con códigos existentes e IDs específicos incompatibles se rechaza para preservar referencias. Los documentos antiguos con contenido en campos retirados requieren tratamiento explícito. Al no versionar etiquetas, futuras ediciones de teoría afectan su lectura posterior por referencia; las etiquetas desactivadas se conservan.

Pendiente siguiente fase: contratos operativos/prompt versionado y worker, manejo de códigos/IDs y política de ejecución; después interfaz/polling y estadísticas. Evaluación pedagógica del catálogo y explicaciones pendiente de revisión humana. Esta primera fase no autoriza avanzar automáticamente.


## 2026-12-09 — Feedback pedagógico F2: contratos, catálogo y Anthropic específico

### Objetivo y alcance
Preparar la comunicación pedagógica, sin implementar worker, integración en lifespan, rutas de feedback, polling o interfaz. Se consultaron AGENTS.md, ADR-012, seguimiento y fase 1. La corrección determinista, calificación, snapshots y reposición permanecen funcionalmente iguales. No se realizaron llamadas reales ni operaciones sobre datos de desarrollo.

### Implementación y decisiones
- Catálogo: mismas diez etiquetas, códigos e IDs. Criterios revisados para separar flexión/errata, have/has, auxiliar, base tras auxiliar, negación y orden. Se explicita prioridad ante errores simultáneos y no atribuir al alumno el orden ya fijado por el enunciado. Teoría breve en castellano; respuesta_vacia se expresa sin presuponer forma verbal. No hay categoría residual ni ejemplos/versionado de etiquetas.
- `feedback.py`: prepara solo errores no vacíos de tests completados; sin candidatos devuelve None antes de consultar catálogo/prompt. Extrae enunciados y soluciones exclusivamente del snapshot, sin leer preguntas actuales del banco. Contexto mínimo: tema, curso académico, MCER del snapshot y objetivo. Valida correspondencia curricular/MCER; no identifica curso con MCER. Actualmente solo fill_blanks en frases independientes.
- Selección reutilizada de etiquetas: generales activas y específicas activas del nivel/tema concretos. Excluye respuesta_vacia; envía solo código/descripcion. No incluye teoría completa, perfil, nombres, email, propietario, ObjectId, respuestas correctas o vacías. Se conserva un mapa código→ObjectId por petición, reutilizado al resolver la salida sin releer catálogo mutable.
- `feedback_errores` v1 en Prompts, tipo evaluacion, tres variables JSON. Fuente exclusiva del seed: `seed_data/prompts/feedback_errores.v1.txt`; sin fallback hardcodeado. Texto completo restrictivo, una etiqueta por error, explicación española breve (preferiblemente 1–2 frases, máximo 500 caracteres), sin feedback general; null/null para no clasificables y explicación opcional solo para respuesta_no_relacionada.
- Instrucciones estáticas en system de Messages; datos en mensaje user, serializados y delimitados. Escape JSON de <, > y & impide romper delimitadores sin alterar el texto decodificado. No se reevalúan llaves del alumno. Límite 64 000 bytes UTF-8; rechazo explícito sin truncamiento. Las instrucciones prohíben obedecer el texto del alumno. Es una mitigación estructural, no una prueba de inmunidad semántica del LLM.
- `feedback_contracts.py`: contratos separados de generación; rechazo de extras, IDs desconocidos/repetidos/ausentes, códigos no permitidos, campos omitidos, longitudes y combinaciones incoherentes. La salida requiere exactamente una entrada por pregunta. El schema enviado restringe IDs/códigos; la validación backend vuelve a comprobarlos. La salida no puede modificar nota, soluciones ni corrección. La traducción a ObjectId y métricas se devuelve en memoria, todavía sin escritura de explicaciones.
- `feedback_anthropic.py`: adaptador específico de una llamada sobre AnthropicClient/LLMMetrics. El transporte común recibe system opcional y categorías de error, conservando el payload anterior de generación cuando no se usa system. No hay fallback ni reintentos ocultos. FEEDBACK_MODEL vacío reutiliza ANTHROPIC_MODEL; límites independientes 4096 tokens/60 s, expuestos por .env.example y Compose. No se modifica .env habitual.
- Errores temporales: conexión/timeout, HTTP 408/429/5xx. Permanentes: configuración, otros 4xx y contratos. Es información para la fase 3; no se ejecutan reintentos ni cambia su política en reposición. Métricas conocidas se conservan al fallar, sin cuerpos HTTP, cabeceras, claves ni respuestas del alumno en diagnósticos. Tokens no comunicados y coste sin tarifa explícita quedan null.

### Versionado, adopción y compatibilidad
El seed conserva borradores y añade v1 con ID estable. En una base nueva queda activa una evaluación y una generación, cada una de su familia. La recuperación de generación ya filtraba por tipo; se adaptan pruebas que presuponían una única plantilla activa global y cinco documentos. Una evaluación activa previa no se sustituye: se inserta la nueva inactiva. Repetir seed mantiene textos/estados/ediciones; no sobrescribe etiquetas ni Asignaturas ya existentes. Activar en una base existente requerirá desactivar la anterior y activar la elegida transaccionalmente. No se realiza ahora una adopción/migración silenciosa ni se añade CLI nueva.

Un catálogo ya poblado conserva sus descripciones de fase 1 hasta una actualización explícita autorizada; las referencias específicas en Asignaturas existente también requieren revisión. Si se desactiva una etiqueta después de preparar una petición, esta mantiene el mapa capturado para esa llamada y su referencia histórica; futuras peticiones ya no la incluyen. Sin catálogo/plantilla válidos se falla antes del proveedor.

### Pruebas ejecutadas y resultados reales
- Primera pasada de nuevos escenarios: 65 passed. Primera suite completa: 479 passed y 2 fallos de expectativas antiguas (cantidad de prompts y búsqueda activa sin tipo); se corrigieron las pruebas preservando sus comprobaciones de idempotencia. Pase dirigido posterior: 125 passed.
- Suite backend final completa: **485 passed**, sin omisiones, 94,78 s (409 de fase 1 más 76 nuevas). MongoDB 8.0.38, replica set autenticado y tmpfs del proyecto exclusivo trainer-feedback-phase2; bases aleatorias por fixture, eliminadas al terminar. Proveedor simulado con HTTPX MockTransport. Pruebas de catálogo dinámico/ámbito, privacidad, snapshot, ausencia de errores, seed/activación, JSON e inyección, contratos, métricas/errores y generación/reposición.
- Cobertura de líneas backend/app: **1984/2043 = 97,11 %** (fase 1: 96,71 %). Los cuatro módulos nuevos: 100 % de líneas. XML válido, 24 módulos resueltos desde la raíz. No equivale a cobertura de ramas ni a código nuevo remoto de SonarCloud.
- Frontend completo: **78 passed**, **98,40 %** de líneas, **93,42 %** de ramas. ESLint, Prettier, build Vite y validación LCOV aprobados. Copia temporal de solo lectura del checkout, normalizada a LF para evitar los CRLF preexistentes; no se modifican archivos frontend ni configuración de formato.
- Ruff check y ruff format --check: correctos en 54 archivos. Compose habitual y compose.test.yml validados con config --quiet, sin arrancar el entorno normal. git diff --check correcto. No dependencias añadidas ni umbrales alterados.
- Se conserva el aviso preexistente Starlette/TestClient sobre HTTPX. Bandit no está disponible en la imagen consultada ni en el venv; no se instala para esta fase. CI/Sonar y evaluación real del feedback no ejecutados ni dados por validados.

### Archivos principales y siguiente fase
Nuevos: app/feedback.py, feedback_contracts.py, feedback_prompts.py, feedback_anthropic.py; plantilla feedback_errores.v1.txt y tests/test_feedback_phase2.py. Adaptados: anthropic_client.py, config.py, seed.py, etiquetas_error.json, pruebas de proveedor/seed/versionado, .env.example y Compose. ADR-012 y seguimiento actualizados; README intacto.

Preparado para fase 3: petición privada, catálogo capturado y mapeo ObjectId, prompt trazable, schema/validador y proveedor con métricas y clasificación de errores. Pendiente con nueva autorización: worker especializado, reclamación/lease/token, reintentos, persistencia atómica de resultados/métricas, integración de ciclo de vida y posterior UI/polling. La calidad pedagógica real y la resistencia semántica del modelo necesitan evaluación humana posterior. BANK_REFILL_ENABLED=false verificado; datos/volúmenes/credenciales habituales intactos y sin operaciones Git de escritura.


## 2026-12-09 — Feedback pedagógico F3: worker durable y consulta privada

### Objetivo y alcance
Implementar íntegramente FEEDBACK_FASE_3.md después de consultar AGENTS.md, ADR-012 y seguimiento. Se conserva el trabajo de fase 2 y el cambio previo del autor en .gitignore sin alterarlo. No se implementan Vue, polling del alumno, estadísticas ni fases posteriores. No se realizan llamadas reales ni operaciones Git de escritura.

### Implementación
- Segunda tarea asyncio test-feedback dentro del lifespan, independiente de bank-refill. Inicio condicionado por FEEDBACK_ENABLED; cancelación y espera antes de cerrar MongoDB. Un test simultáneo por consumidor; varias instancias coordinadas por reclamación atómica.
- Tarea embebida en Tests y creada por la misma escritura condicional que confirma respuestas y nota. Perfectos o solo errores vacíos: no_necesario. Errores evaluables habilitados: pendiente. Deshabilitado: error terminal feedback_desactivado, sin acumular trabajos ejecutables retroactivamente. Estado académico completado independiente.
- Reclamación find_one_and_update, nuevo token/lease/intento, recuperación de leases vencidos y reintentos ya alcanzados. Escrituras de resultado/fallo condicionadas a propietario, feedback_id, token y lease vigente comprobado con $$NOW en MongoDB. Write concern majority del consumidor.
- Presupuesto durable: llamadas_autorizadas y límites capturados por trabajo (máximo tres intentos/tres llamadas). Una autorización por intento, persistida junto con registro provisional y trazabilidad antes del HTTP. Reinicios no devuelven presupuesto; consumo desconocido permanece null. Tareas agotadas interrumpidas se finalizan sin una cuarta llamada.
- Preparación/proveedor/contratos de fase 2 reutilizados, sin sesiones o transacciones alrededor del HTTP. Se valida de nuevo ID/catálogo y se guardan explicaciones, etiquetas y estado mediante una sola actualización de documento. No se alteran respuestas, corrección, snapshots, estadísticas, bancos o cursores. Se conservan las etiquetas deterministas de vacías.
- Métricas por llamada y acumuladas: consumos conocidos, modelo, identificador, stop_reason, prompt/version, latencia, cantidades y diagnósticos acotados de campo/regla. Sin cuerpos, cabeceras, inputs o mensajes libres; redacción también en rutas diagnósticas. Total null si falta consumo de alguna autorización; subtotales conocidos separados, sin imputar cero.
- GET /tests/{test_id}/feedback autenticado y exclusivamente de lectura: estado, error controlado, reintentable/definitivo, fecha y explicaciones/teoría por error. Sin campos internos. 404 ajeno, 409 pendiente académico, estado null para intentos previos sin proceso. Consulta repetida no encola ni regenera. Teoría histórica disponible incluso en etiquetas desactivadas.
- Seed: feedback_teorico=null en respuesta_vacia y respuesta_no_relacionada, sin cambiar códigos/IDs. La proyección pública también aplica null a documentos anteriores, sin migrarlos ni modificar datos al consultar.

### Decisiones e incompatibilidades resueltas
Los contratos de fase 1 no incluían contador durable ni límite capturado; se añaden con defaults compatibles y se prueba lectura de tareas sin esos campos. El adaptador de fase 2 mantiene contrato_invalido como error no temporal de transporte: el worker añade explícitamente su política de recuperación, sin modificar generación/reposición. El caso desactivado se representa como error terminal porque no_necesario está reservado por contrato a ausencia de errores evaluables. Un proveedor sin clave falla por trabajo antes de autorizar HTTP, conservando disponibilidad de la calificación.

Configuración independiente: enabled=false, poll=1 s, timeout=60 s, lease=90 s, retry=5 s y máximos 3/3. Se valida lease >= timeout + 1 s y se limita el HTTP al tiempo restante del lease menos 1 s; no hay heartbeat ni renovación. No se extrae una clase base de workers: se comparten transporte/TLS, contratos/métricas y patrones ya existentes, conservando negocios separados.

### Archivos principales
Nuevos: app/feedback_worker.py, app/feedback_metrics.py, app/feedback_results.py, tests/test_feedback_worker.py y tests/test_feedback_metrics.py. Adaptados en F3: main.py, practice.py, models.py, schemas.py, config.py, database.py, etiquetas_error.json, test_error_labels.py, .env.example y docker-compose.yml. ADR-012 y seguimiento actualizados. Se mantienen los archivos funcionales de fase 2 sin introducir cambios de proveedor/prompt; README, dependencias, frontend y reglas de calidad intactos.

### Riesgos, adopción y memoria
No se garantiza exactamente una ejecución externa ante caída: se garantiza presupuesto máximo de autorizaciones y publicación protegida. Una autorización interrumpida puede consumir presupuesto sin conocerse si llegó al proveedor. Si se pierde la confirmación de publicación, no se sobrescribe el resultado con error; queda completado o recuperable tras lease. Puede desconocerse consumo tras caída antes de persistir métricas. El reloj de las instancias debe mantenerse sincronizado para reclamación/tiempos; la validez de escritura se decide en el servidor MongoDB.

El entorno habitual no se arranca ni migra. Compose efectivo verifica BANK_REFILL_ENABLED=false y FEEDBACK_ENABLED=false (este último por default, sin escribir .env local). La adopción real exige revisar catálogo, referencias y prompt activo; $setOnInsert preserva datos existentes y no aplica automáticamente las revisiones. Ambos códigos de etiquetas sin teoría se conservan para estadísticas posteriores. La validación real del feedback, CI/Sonar y Vue/polling siguen pendientes de autorización/fases siguientes.

Para la memoria: separación entre corrección académica síncrona y explicación pedagógica eventual; atomicidad documental frente a transacción externa; tareas durables, presupuesto de llamadas y fencing; protección de datos y teoría referenciada. Los resultados detallados de validación de cierre se añaden a continuación.


### Validación final ejecutada
- Suite completa final: **539 backend aprobadas**, sin omisiones, 125,90 s; 485 de fase 2 y 54 nuevas (50 de worker/integración/API y 4 de métricas). Primera batería nueva: 32 aprobadas; pase dirigido posterior con catálogo: 56; primera regresión completa: 535 aprobadas. Al ampliar la prueba del adaptador concreto apareció un error de fixture (clave sintética asignada como str en lugar de SecretStr), corregido sin cambiar producción. Pase completo posterior 538 aprobado y cierre final 539 tras añadir prueba de redacción diagnóstica.
- Cobertura final de líneas backend/app: **2294/2354 = 97,45 %**, frente al 97,11 % anterior. feedback_metrics.py y feedback_results.py: 100 %; feedback_worker.py: 182/183 líneas, 99,45 %. La única línea nueva sin ejecutar es la protección ante preparador sin errores en una tarea ya reclamada, caso excluido normalmente por el contrato del test. XML válido, 27 módulos. No equivale a cobertura de ramas ni a Quality Gate remoto.
- Frontend: **78 aprobadas**, líneas 98,40 %/ramas 93,42 %. ESLint, Prettier, build Vite y comprobación LCOV correctos. Ejecución efímera con frontend montado solo lectura; normalización a LF únicamente en la copia temporal por los CRLF preexistentes. No cambios de Vue.
- Ruff check y ruff format --check correctos en **59 archivos**; Compose habitual/test válidos y git diff --check correcto. Configuración efectiva habitual: BANK_REFILL_ENABLED=false y FEEDBACK_ENABLED=false. Sin cambios de dependencias, README, CI, reglas de calidad o configuración Git.
- Integraciones reales con MongoDB 8.0.38 aislado, replica set autenticado/tmpfs del proyecto trainer-feedback-phase3; cada fixture usa una base aleatoria eliminada al terminar. Proveedores simulados y adaptador Anthropic con MockTransport, ninguna llamada real. Reclamación/autorizar concurrentes, entrega simultánea, fallo de escritura al entregar, leases/reinicios y fencing, máximos durables, temporales/permanentes/contratos, resultados nulos, publicación íntegra, lectura privada, teoría histórica, coexistencia de workers y parada con llamada suspendida comprobados.
- Se mantiene una advertencia preexistente Starlette/TestClient relativa a HTTPX. No se repiten ni dan por validados CI/SonarCloud remotos o calidad pedagógica real. El entorno de pruebas se retira al cerrar; no se toca el volumen habitual.


## 2026-12-10 — Feedback pedagógico F4: integración en Vue

### Objetivo e implementación
Se consultaron AGENTS.md, ADR-012, devlog y seguimiento. Se implementa exclusivamente la UI sobre GET /tests/{id}/feedback existente, con calificación/respuestas/soluciones disponibles inmediatamente. No cambian corrección, workers, endpoints backend, datos ni dependencias.

Nuevos useTestFeedback.js (polling/estado/cancelación) y components/AnswerFeedback.vue (explicación y teoría diferenciadas). TestView integra ambos, protege cargas/entregas obsoletas por revisión de ruta y mantiene borradores por blur. api.js admite señal cancelable y expone GET privado; otras peticiones conservan su timeout. Bloques «Sobre tu respuesta» y «Recuerda», colores existentes y texto seguro con interpolación; ningún HTML del LLM, campo vacío, código de etiqueta o ID interno visible. No se añaden feedback general, historial, estadísticas ni elección múltiple.

### Decisiones y límites
Primera consulta inmediata incluida en siete. Las siguientes son secuenciales, tres segundos tras cada respuesta; sin setInterval. Se detiene por estado final/error terminal o al alcanzar siete consultas/21 s, lo que suceda antes. Siete respuestas rápidas pendientes agotan el presupuesto hacia el segundo 18; el límite temporal sigue siendo 21. Un temporizador independiente y comprobación monotónica rechazan respuestas tardías incluso si el temporizador se retrasa. AbortController cancela solo GET, no el trabajo del backend. Cambio de test/desmontaje limpia timers y descarta resultados/errores anteriores.

Distingue pendiente, en curso, completado, no necesario, desactivado, error terminal y espera agotada; añade conexión/reintento y compatibilidad con estado null antiguo. Fallos reintentables del proceso, red/408/429/5xx continúan dentro del presupuesto; 401 conserva logout. La nota nunca se borra por fallos del feedback. La compatibilidad del código feedback_desactivado y estado null se obtiene del contrato real, sin modificarlo.

### Pruebas y resultados reales
- Primera suite frontend: 114 aprobadas. Tras añadir límite con temporizador retrasado, datos malformados/vacíos y entregas obsoletas: **119 aprobadas** (78 previas + 41 nuevas).
- Frontend: **98,70 % líneas**, **94,16 % ramas**, frente a 98,40 %/93,42 %. Polling y componente nuevos al 100 % de líneas. ESLint, Prettier, build Vite y LCOV con 13 archivos correctos.
- Backend completo en MongoDB aislado: **539 aprobadas**, ninguna omitida, 119,17 s; líneas **2294/2354=97,45 %**, sin cambios respecto a F3. Ruff check/formato 59 archivos y XML con 27 módulos correctos. Se conserva aviso Starlette/TestClient HTTPX preexistente. No validación CI/Sonar remota.
- Node 24 efímero mediante Docker; npm no estaba en PATH del host. Normalización LF únicamente en copia temporal para el check global, dado CRLF preexistente del checkout. Prettier sobre los archivos realmente afectados, sin cambiar reglas ni formatear el resto.
- Edge headless con API simulada: anchuras **375, 768 y 1440 px**, scrollWidth igual al viewport, columna **335, 712 y 740 px**, sin desbordamientos ni pageerror. Verificado resultado mientras feedback está pendiente, explicación/teoría posteriores y estrés con texto de 500 caracteres sin espacios más teoría larga. Capturas revisadas visualmente y script en .tools/feedback-phase4-*.
- MongoDB de pruebas: replica set autenticado/tmpfs trainer-feedback-phase4, bases aleatorias eliminadas por fixtures. Navegador usa solo API interceptada, sin persistir datos ni contactar con Anthropic. Compose efectivo mantiene **BANK_REFILL_ENABLED=false y FEEDBACK_ENABLED=false**. No se arranca backend/volumen habitual.

### Archivos y seguimiento
Nuevos: frontend/src/useTestFeedback.js, frontend/src/components/AnswerFeedback.vue y frontend/tests/feedback.test.js. Modificados: TestView.vue, api.js, styles.css, tests/api.test.js y tests/practice.test.js. Se actualizan ADR-012 y seguimiento, sin nuevo ADR. No README, dependencias, configuración de workers, backend funcional, Git de escritura o BD habitual modificados.

### Pendientes para fase 5 y memoria
ADR-012 documenta la prueba real controlada pendiente: catálogo/referencias/prompt revisados en base aislada; aprobación expresa y límites iniciales de una llamada/un intento; mezcla de correcta/incorrecta/vacía; comprobación de latencia, resultado persistido, teoría y no regeneración al volver a consultar. Debe revisarse pedagógicamente el feedback real; ninguna simulación lo acredita. El límite de espera de Vue no limita la duración del worker ni debe interpretarse como fallo definitivo del backend.

Para la memoria: independencia entre calificación y explicación eventual, unión por ID estable, seguridad de texto y ciclo de vida de peticiones, presupuestos de consultas/tiempo frente a recuperación durable del servidor, y validación responsive. No se adelanta fase 5.


## 2026-12-10 — Feedback F5: preparación del ensayo real, sin llamada autorizada

### Objetivo y alcance
Preparar la validación funcional, pedagógica y económica posterior con Vue, FastAPI, MongoDB y worker existentes. Se consultaron AGENTS.md, ADR-012 y seguimiento. Solo preparación y simulaciones; ninguna llamada a Anthropic, ninguna autorización sobre la base preparada y ninguna modificación de BD/volumen habitual. No se altera backend/app, frontend, Dockerfile, dependencias, prompts, reglas académicas o workers de producción.

### Entorno y escenario
Se añaden compose.feedback-trial.yml, overlay explícito compose.feedback-trial.run.yml, scripts/Prepare-FeedbackTrial.ps1, scripts/feedback_trial.py, fixture feedback_fase5.json y pruebas. Proyecto trainer-feedback-phase5, base trainer_feedback_phase5, replica set trainer-feedback-trial y volumen exclusivo persistente trainer-feedback-phase5_feedback_trial_data. Vue/Nginx 15176 y FastAPI 18006, solo loopback. Credenciales Mongo/JWT aleatorias exclusivas en .tools, acceso del alumno en archivo local sin imprimirlo y clave del proveedor en archivo inicialmente vacío. No se copia ni imprime la clave de .env habitual. TLS y CA del proyecto se mantienen; certificado presente en build/ejecución y verificación local CERT_REQUIRED/check_hostname correcta sin conexión externa.

El fixture reutiliza ocho frases del seed y sustituye dos afirmativas por negativas revisadas para poder medir auxiliar y base tras auxiliar. No se generan ejercicios. Diez preguntas con cuatro correctas; close por closes, don't like por doesn't like, don't plays por don't play, lve por live, texto ajeno al ejercicio y una vacía. Resultado determinista calculado en memoria: 4/10, seis errores, cinco no vacíos enviados juntos; vacía excluida y clasificada al entregar. Clasificaciones LLM son expectativas pedagógicas a contrastar, no resultados forzados. No se alteran las cuotas del generador.

Se verifica catálogo definitivo (4 generales/6 específicas activas), asociación al tema Present Simple A1 y feedback_errores v1 activo. El preparador normal obtiene nueve códigos dinámicos, sin respuesta_vacia, datos personales ni teoría completa. El snapshot se conserva y se coteja con el fixture; la herramienta de informe compara posteriormente etiquetas y métricas. El intento ya está reservado, pendiente, con nueve borradores guardados desde Vue; nunca se pulsó Confirmar entrega.

### Autorización y límite económico
FEEDBACK_ENABLED=true solo en el ensayo; BANK_REFILL_ENABLED=false. Límite por test: un intento/una llamada. FEEDBACK_TRIAL_RUN=0 y worker pausado en preparación. El arnés usa inyección de proveedor existente y un control global adicional persistente, sin modificar la arquitectura del worker. La colección ControlEnsayoFeedback existe únicamente en este ensayo, no es una colección de dominio nueva de producción.

El documento único empieza con autorizado=false y contador cero. Antes del único HTTP posible se reclama el cupo global con find_one_and_update/majority, verificando autorización, límite uno y huella exacta del prompt/entrada preparada con el snapshot. Cualquier otro consumidor, test, fallo o reinicio no recupera cupo. No hay reset automático. El volumen persistente conserva evidencia y presupuesto. El modo de preparación además bloquea construir el adaptador real. Ejecución futura requiere clave local válida, comando autorizar --autorizar-anthropic y overlay RUN=1; ninguno se ha ejecutado en el stack preparado. La clave está vacía y el cupo real sigue en cero.

### Comprobaciones efectivas
- Docker Desktop estaba detenido; se inició la instalación existente sin cambiar su configuración. Solo se arrancó el nuevo stack y el MongoDB separado de pruebas. Builds frontend/backend correctos; preparación repetida conservó usuario, test, snapshots, borradores y presupuesto.
- 22 pruebas nuevas dirigidas aprobadas: guardas de aislamiento, actividad previa, catálogo/asociaciones/snapshot/prompt, repetición idempotente, entrada de cinco errores, autorización explícita, modo preparación, concurrencia de cupo global, reinicio y fallo sin devolución de presupuesto, flujo completo simulado y lectura sin regeneración.
- Suite backend final completa: **561 aprobadas**, sin omisiones, 127,19 s (539 previas + 22 nuevas). Cobertura backend/app **2294/2354=97,45 %**, sin cambios; no incluye scripts por el alcance vigente de cobertura. Ruff/formato **61 archivos** correctos. Se conserva el aviso previo Starlette/TestClient sobre HTTPX. No se repite suite frontend porque no cambia su código; su build sí se ejecuta.
- Vue real + API FastAPI + MongoDB del ensayo, mediante Edge headless: login con alumno ficticio, Continuar test, diez campos, guía precargada por blur y modal 9 respondidas/1 pendiente. Captura .tools/feedback-phase5-review.png. No entrega, no tarea de feedback, no proveedor real. Herramienta local .tools/feedback-phase5-review.mjs nunca pulsa Confirmar entrega.
- Compose base y overlay válidos. Configuración efectiva habitual BANK_REFILL_ENABLED=false/FEEDBACK_ENABLED=false; aislada false/true, RUN=0, máximos 1/1. Archivos locales de clave/credenciales excluidos de Git. No operaciones Git de escritura. CA verificada sin desactivar TLS; no precios, tokens o latencias reales inventados.

### Hallazgo fuera de alcance
npm ci durante build informó de tres vulnerabilidades transitivas de desarrollo: cross-spawn crítica, ws alta y minimatch baja. Se consultó npm audit JSON para identificarlas; npm audit --omit=dev devuelve cero. No se hacen actualizaciones de dependencias ni se ocultan avisos. Revisión específica pendiente antes de integrar cambios de dependencias; no equivale a evaluación de explotabilidad de la aplicación publicada.

### Guía y pendientes
Procedimiento completo en docs/ENSAYO_FEEDBACK_FASE5.md: matriz de preguntas, acceso sin mostrar secretos, comandos de autorización/ejecución futuros, observación temporal de DOM/Network sin leer JWT, tokens/latencias y fórmula de coste a completar con tarifa vigente, informe y parada conservando volumen. Nginx se reinicia después de recrear backend para refrescar DNS del upstream; solo servicios aislados.

El ensayo queda disponible para revisión, worker pausado y sin autorización. Pendiente aprobación expresa para una llamada real; después contrastar semántica, castellano, teoría, tokens, latencia, tiempo hasta visualización, timeout de Vue con worker en curso y lectura repetida sin regeneración. No se marca F5 como completada. Devlog, ADR-012 y seguimiento actualizados; README y entorno habitual intactos.


## 2026-12-10 — Feedback F5: cupo autorizado, entrega exclusivamente manual

El autor autoriza expresamente una única llamada real y pide realizar personalmente la prueba desde Vue. Se habilita únicamente el ensayo existente, sin entregar el test ni consumir su cupo. Se consultaron AGENTS.md y ENSAYO_FEEDBACK_FASE5.md y se verificó antes que el único test seguía pendiente, con nueve borradores, sin proceso de feedback ni presupuesto consumido.

La clave de Anthropic se dispone en el archivo local excluido .tools/feedback-phase5.anthropic.key sin imprimirla ni copiarla a archivos versionados; .env habitual no se modifica. Backend recreado inicialmente en RUN=0 para montar la clave. Comando autorizar --autorizar-anthropic valida el constructor del adaptador (sin HTTP) y persiste autorización. Después se arranca solo backend con el overlay RUN=1 y se reinicia frontend para refrescar el upstream Nginx. No se pulsa Confirmar entrega ni se invoca POST /tests/{id}/respuestas.

Comprobación de entrega al autor: autorizado=true, worker_habilitado=true, cupo global **0/1**, un intento/una llamada por test, reposición false, test pendiente con nueve borradores. Login y consulta de perfil por el proxy Vue/FastAPI verificados sin imprimir credenciales/JWT. Huella agregada de las ocho colecciones de dominio idéntica antes/después: usuario, test/snapshot, respuestas, catálogo, banco y progreso conservados; solo cambia el control autorizado del ensayo. Configuración habitual BANK_REFILL_ENABLED=false y FEEDBACK_ENABLED=false intacta. No operaciones Git de escritura ni cambios de código funcional.

Servicios aislados permanecen activos en localhost:15176, no se retiran. La ejecución real, revisión pedagógica y recopilación de métricas se dejan para la entrega manual y posterior solicitud del autor. No se atribuye consumo, latencia ni resultado de Anthropic todavía inexistente. No se repiten suites al no cambiar código; comprobaciones de estado, integridad, acceso y configuración realizadas. Guía y seguimiento actualizados con el estado habilitado.


## 2026-12-11 — Ensayo F5 con respuestas libres y solución principal en Vue

### Diagnóstico y alcance
La entrega manual 6b1b49d13ef33bba2b0b93c2 obtuvo 5/10 (cuatro errores no vacíos y una vacía) desde otro usuario del ensayo. El arnés anterior rechazó su huella distinta de la guía con ensayo_bloqueado antes de HTTP. Estado académico completado, proceso error terminal y ledger local 1/1; cupo global 0/1, sin inicio de llamada, ID, tokens o coste conocidos. La reserva local no demuestra una llamada facturable. Se conserva íntegro ese documento y su evidencia; no se reactiva ni se reinicia ningún contador.

### Ajustes implementados
Se elimina del proveedor de ensayo la coincidencia obligatoria del prompt/entrada con la guía y, al autorizar, las restricciones de un solo usuario/test y respuestas exactas. Cualquier usuario ficticio de la base aislada puede realizar un intento con respuestas y nota libres. Persisten check_isolation, RUN explícito, autorización previa y reclamación global atómica con majority y límite uno, sin reembolso tras fallo/reinicio ni posibilidad de autorización repetida. La huella antigua se conserva como evidencia y la reconstrucción orientativa no condiciona las llamadas. No cambia el worker funcional ni el corrector.

El informe selecciona por defecto el último intento completado y admite --test-id; refleja errores no vacíos/nota reales y separa guia_orientativa de lo observado. Los casos sin errores no vacíos no invocan proveedor ni consumen cupo. La guía pedagógica 4/10 permanece como escenario opcional, sin forzar clasificación o resultado.

TestView muestra «Solución:» y únicamente respuestas_aceptadas[0]. El backend, el snapshot y el contexto LLM conservan todas las alternativas. Prueba Vue comprueba que la segunda alternativa no se renderiza y que el array recibido permanece completo.

### Validación efectivamente realizada
- 29 pruebas del arnés aprobadas (7 más que antes): respuestas alteradas pese a huella histórica, autorización después de actividad adicional, otro usuario, notas 0/5/9/10, todas vacías, peticiones concurrentes distintas, fallos/reinicio sin devolución y nuevo intento sin alterar el fallido ni sus métricas. Proveedor siempre simulado; bases trainer_test_* en MongoDB replica set tmpfs separado.
- Suite backend completa: **568 aprobadas**, 142,11 s; backend/app **2294/2354 líneas = 97,45 %**. El alcance vigente de cobertura no incluye scripts. Ruff check y format --check correctos (61 archivos). Se mantiene el aviso previo Starlette/TestClient sobre HTTPX.
- Suite frontend completa en Docker: **120 aprobadas**, líneas **98,70 %**, ramas **94,16 %**. ESLint, Prettier de los tres archivos afectados y build Vite correctos. format:check completo aprobado en copia efímera del contenedor con CRLF normalizado a LF, sin reformatear archivos ajenos en el checkout.
- El intento inicial de comprobación en Windows no pudo iniciar Vitest/Vite por binding nativo de rolldown ausente; se usaron las dependencias Linux ya cacheadas del build Docker, sin cambios de lockfile/dependencias. Primer pase de nuevas pruebas detectó ObjectId sin serializar en el helper de prueba; corregido a string antes de la suite completa satisfactoria.
- Imágenes aisladas reconstruidas y backend/frontend recreados con RUN=1. Antes de habilitar: cero tareas ejecutables. Después: hashes canónicos idénticos en las nueve colecciones, incluido ControlEnsayoFeedback; autorizado=true, worker_habilitado=true, contador global **0/1**, sin llamada_iniciada_en, reposición false y feedback true solo en ensayo. Huellas previas/posteriores locales en .tools, sin claves ni respuestas. No se repite autorizar, no hay entrega automática ni nueva llamada a Anthropic.

### Entrega manual y pendientes
Guía docs/ENSAYO_FEEDBACK_FASE5.md actualizada. Crear un usuario ficticio con email nuevo en localhost:15176/register, seleccionar Inglés/1.º ESO, hacer login y comenzar Present Simple; responder libremente y confirmar personalmente. Un usuario con cursor agotado no puede reutilizar las diez preguntas: se conserva su progreso, sin reponer contenido ni reposición automática. El intento original pendiente también se conserva. El resultado previo puede consultarse por ID en el informe. Mongo Express aislado sigue disponible en localhost:18086.

La llamada real y su evaluación pedagógica/económica siguen pendientes de acción del autor. No cambios en BD/volúmenes/configuración habituales, README, contratos, dependencias o Git de escritura. Entorno habitual mantiene ambos workers desactivados. No se marca F5 como completada.

Comprobación de acceso posterior a la actualización: Edge headless visitó únicamente /register a 375/768/1440 px, verificó formulario/catálogo y ausencia de desbordamientos. Cero peticiones de escritura; no se registró otro usuario ni se creó/entregó un test automáticamente. Compose base+overlay válido.

## 2026-12-14 — Feedback F5: evidencia real, revisión pedagógica y propuesta de adopción

### Objetivo y procedencia
Verificar la comprobación manual realizada por el autor desde Vue con un usuario ficticio nuevo. Las fechas persistidas sitúan la ejecución el **2026-12-11**, entre 12:05:54.554 y 12:05:58.962 UTC (13:05 en Europe/Madrid); esta recopilación se realiza el 2026-12-14. No se repite el ensayo ni se llama al proveedor.

Docker Desktop estaba detenido. Se inició la instalación existente y únicamente MongoDB del ensayo sobre su volumen previo. No se iniciaron backend web, worker ni frontend. Las herramientas de consulta se ejecutaron con python, sin invocar la factoría FastAPI, seed, initialize_database, authorize o explain. Base exclusiva trainer_feedback_phase5; ninguna consulta o modificación de datos de desarrollo.

### Resultado, trazabilidad y consumo verificados
- Test **6b1be6f225ccc891ae142687**, académico completado; feedback_proceso completado, un intento y una autorización local. Diez respuestas definitivas: cinco correctas, cuatro errores no vacíos y una vacía. Recalculada la corrección con grade y las diez respuestas/snapshots: **5/10**, coincidente con estadisticas.
- Prompt feedback_errores v1, ObjectId **720000000000000000000007**; se comprobó una única evaluación activa y texto idéntico al v1 revisado. Modelo **claude-haiku-4-5-20251001**, proveedor Anthropic directo.
- ID de la llamada: **msg_011ChuufqGkxPpCwMGMZ8S2E**. Ledger: una llamada con stop_reason=end_turn, cuatro respuestas solicitadas y cuatro recibidas, sin error ni diagnósticos de contrato.
- **2.397 tokens de entrada, 297 de salida (2.694 total)**. Los subtotales conocidos coinciden con los totales. coste_estimado_usd permanece null: no se asigna tarifa ni importe monetario no medido.
- **Latencia del adaptador: 4.170 ms**; incluye transporte y validación, no es una medición exclusiva del cómputo de Claude.
- feedback_proceso.creado_en: 2026-12-11T12:05:54.554Z; iniciado_en: 12:05:54.776Z; finalizado_en: 12:05:58.962Z. Creación→inicio **222 ms**, inicio→fin **4.186 ms**, creación→fin **4.408 ms**.
- error_codigo, token, lease_hasta y reintento_en nulos al finalizar. Snapshots de enunciados y soluciones conservados; negativa admite tanto doesn't like como does not like.
- ControlEnsayoFeedback conserva autorizado=true, limite_llamadas=1 y llamadas_autorizadas=1: **cupo global 1/1 consumido**. llamada_iniciada_en=2026-12-11T12:05:54.788Z. No se reinicia ni se habilita otra llamada. Su test_id sigue identificando la guía original, no el intento que consumió el cupo: el control es global para todos los usuarios del ensayo.
- Se conserva el test anterior 6b1b49d13ef33bba2b0b93c2, feedback error/ensayo_bloqueado y ledger local 1/1 sin consumo externo conocido. No confundir esa reserva local con una segunda llamada. El intento original 6b1ac320334af1899baac38b continúa pendiente.

### Etiquetas resueltas y feedback híbrido
Catálogo comprobado: cuatro generales y seis específicas de Present Simple A1; nueve opciones enviables al LLM (sin respuesta_vacia). El índice codigo_unique y el índice sparse feedback_trabajos están presentes.

| Pregunta | Respuesta dada | Soluciones del snapshot | Código resuelto | ObjectId persistido |
|---|---|---|---|---|
| 3 | `went` | `goes` | `concordancia_tercera_persona` | `730000000000000000000005` |
| 5 | `close` | `closes` | `concordancia_tercera_persona` | `730000000000000000000005` |
| 6 | `do not like` | `doesn't like` / `does not like` | `auxiliar_do_does` | `730000000000000000000006` |
| 9 | `""` | `speak` | `respuesta_vacia` | `730000000000000000000001` |
| 10 | `hass` | `has` | `error_ortografico` | `730000000000000000000003` |

#### Pregunta 3
Enunciado: He ___ (go) to school by bus every morning.

Feedback persistido: «El Present Simple requiere la forma base del verbo tras el sujeto. Aquí necesitas 'goes' (tercera persona singular), no el pasado 'went'.».

Teoría recuperada mediante EtiquetasError: «En afirmativas con he, she o it, el verbo suele terminar en -s o -es; consonante + y cambia a -ies.».

#### Pregunta 5
Enunciado: The shop ___ (close) at six every evening.

Feedback persistido: «El verbo 'close' requiere la terminación -s en tercera persona singular: 'closes'. El sujeto 'The shop' es singular.».

Teoría recuperada mediante EtiquetasError: «En afirmativas con he, she o it, el verbo suele terminar en -s o -es; consonante + y cambia a -ies.».

#### Pregunta 6
Enunciado: She ___ (not like) milk.

Feedback persistido: «Con sujeto de tercera persona singular como 'She', la negación requiere 'doesn't' (do+es+n't), no 'do not'. Usa 'doesn't like'.».

Teoría recuperada mediante EtiquetasError: «Utiliza does con he, she o it y do con los demás sujetos en preguntas y negativas.».

#### Pregunta 9
Enunciado: You ___ (speak) English very well.

Feedback persistido: null (sin llamada LLM para la respuesta vacía).

Teoría recuperada mediante EtiquetasError: null.

#### Pregunta 10
Enunciado: My brother ___ (have) breakfast at seven every day.

Feedback persistido: «La forma correcta del verbo 'have' en tercera persona es 'has', no 'hass'. Recuerda que tiene solo una 's' al final.».

Teoría recuperada mediante EtiquetasError: «Comprueba la escritura de la palabra y los signos necesarios.».


### Privacidad, persistencia y límites de la evidencia
Las cinco correctas conservan feedback y etiqueta nulos. La vacía tiene respuesta_dada="" y respuesta_vacia, sin explicación ni teoría. El preparador reconstruido desde el snapshot selecciona exactamente los cuatro errores no vacíos (preguntas 3, 5, 6 y 10), coherentes con las cuatro entradas solicitadas/recibidas del ledger. Se inspeccionó el filtro funcional de correctas/vacías. No se conserva el cuerpo HTTP original: la exclusión se respalda en contrato/código, reconstrucción y métricas, no en una captura de red inventada.

Se leyeron los resultados con public_feedback dos veces y se comprobó igualdad de respuesta y documento, sin escrituras ni nuevas tareas. No se invocó el endpoint mediante un nuevo lifespan que pudiera iniciar workers. Se tomó una huella canónica de las nueve colecciones y se contrastó al finalizar. Una llamada real con ID/consumos conocidos y cupo global consumido es la evidencia del ensayo controlado; no se consultó la facturación ni el panel remoto de Anthropic.

El autor confirma aparición correcta del feedback desde Vue y espera reducida. No hay medición DOM/Network almacenada del tiempo hasta pintado ni del número exacto de consultas: **4.408 ms mide la tarea del backend, no la visualización**. Timeout del polling, continuidad tras abandonarlo y fallos/reintentos quedan cubiertos por simulaciones anteriores, no por esta ejecución real.

### Observación pedagógica y decisión pendiente
La explicación de went comienza «El Present Simple requiere la forma base del verbo tras el sujeto», generalización imprecisa para la afirmativa con he: corresponde goes, no la forma base go. La solución es correcta y se reconoce went como pasado, pero esa frase puede confundir al alumno.

went/goes y close/closes recibieron el mismo ObjectId de concordancia_tercera_persona. Es el resultado observado, no una validación de que ambas causas sean equivalentes: went corresponde principalmente a selección de un tiempo verbal distinto; close carece de la concordancia de tercera persona en el presente esperado.

Se propone valorar la etiqueta general **tiempo_verbal_incorrecto** (código provisional) para una forma de otro tiempo cuando el contexto marque inequívocamente el objetivo. Distinguirla de concordancia, auxiliar y ortografía y acordar prioridad causal al permitir solo una etiqueta. Sería reutilizable entre temas, con criterios/teoría y pruebas pedagógicas antes de activarla. No se añade al catálogo ni al prompt y no se reclasifica el histórico. Una sola ejecución no demuestra calidad pedagógica sistemática.

### Documentación, adopción y comprobaciones
ADR-012 contiene una propuesta de adopción conservadora sobre copia restaurada, sin trasladar el arnés ni sus restricciones a la aplicación habitual. Catálogo/prompt y eventual compatibilidad de documentos antiguos se validarán antes de habilitar los dos workers, con límites explícitos y revisión de tareas existentes.

Solo cambian documentación del ensayo/devlog, ADR-012 y seguimiento. No se ejecutan suites, lint o builds: no cambia código funcional; se ejecutan recálculo, validación de modelos, resolución de ObjectId, catálogo/prompt/índices, lecturas repetidas y conservación de documentos. Última regresión previa: 568 backend y 120 frontend, coberturas 97,45 % y 98,70 %; no son pruebas repetidas hoy. CI/Sonar del incremento y adopción habitual pendientes.

Ambos flags habituales siguen false según Compose efectivo. No nuevas llamadas, reinicios de presupuesto, borrados, modificaciones de la BD habitual, cambios de catálogo/prompt, README u operaciones Git de escritura. Evidencia y volumen aislados conservados.

## 2026-12-15 — Adopción aditiva del feedback en el entorno habitual

### Alcance y decisión
El autor autoriza adoptar el esquema validado y preparar una demostración, sin llamadas reales ni activar workers. Se consultan AGENTS.md, ADR-012, evidencia F5 y propuesta anterior. Se usa una herramienta explícita y pequeña, scripts/adopt_feedback.py: inspección por defecto y --apply para aplicar. No se crea framework ni colección de migraciones. No se cambian worker, corrector, contrato público, catálogo pedagógico, prompt, dependencias, README o configuración Git.

Docker Desktop estaba detenido. Se inicia la instalación existente y únicamente MongoDB habitual para el inventario/backup. Configuración efectiva desde .env normal y su overlay CA conservado: proyecto trainer-schema3, BD trainer, replica set trainer-local, volumen externo trainer-schema3_mongodb_data. MongoDB ya era 8.0.38; no se actualiza versión ni sustituye volumen. La imagen backend habitual era anterior al feedback y se reconstruye desde el código actual, igual que frontend.

### Inventario previo, backup y copia
Siete colecciones: Usuarios 2, Asignaturas 1, Prompts 5, Bancos 1, BancoEjercicios 40, Tests 3, Progreso 2. Tres Tests compatibles con los modelos actuales, sin pendientes duplicados. Sin EtiquetasError ni referencias específicas ni feedback_errores; generación v4 activa, reposición anterior completada y sin trabajos de feedback.

Backup completo con datos e índices, sin imprimir credenciales, en **.tools/feedback-adoption-20261215-c377b50a/before.archive.gz**; SHA256 **E90E0C8D44E4D7F6B39412B7E4332E5E0154E6B13D775B439EEF6207B55DFEE6**. Restaurado sin drop sobre una BD nueva **trainer_test_feedback_adoption_c377b50a**, en otro MongoDB replica set/credenciales/red, proyecto trainer-feedback-adoption y volumen persistente trainer-feedback-adoption_adoption_data. Se restauraron 54 documentos sin errores; documentos e índices de las siete colecciones coinciden exactamente con el origen mediante manifiestos canónicos.

La actualización se aplica primero en esa copia. Se repite: manifiesto completo idéntico, incluidos índices. Se abre FastAPI habitual con ambos flags false sobre la copia y se verifica perfil de los dos usuarios mediante JWT local de prueba, lectura propia de los tres Tests, rechazo 404 a otro usuario y GET feedback en completados. No se conocen ni cambian contraseñas; se conservan sus hashes. Arranque/lecturas no alteran documentos o índices. Proveedores concurrentes se ensayan en otras bases trainer_test_* aleatorias del MongoDB aislado; no se inyecta contenido simulado en la copia ni en desarrollo.

### Implementación y actualización real
Preflight valida todas las colecciones funcionales con sus modelos, compatibilidad de Tests, IDs curriculares, objetivo A1, ausencia de colecciones ajenas y pendientes duplicados. Rechaza contenido pedagógico/template distinto y feedback legado no vacío; no los borra ni transforma silenciosamente. Ambos flags deben ser false para usar la CLI.

Adopción: crear EtiquetasError si falta y su índice codigo_unique; añadir índice sparse Tests.feedback_trabajos. Transacción corta para setOnInsert de las diez etiquetas canónicas, addToSet de seis ObjectId específicos al tema Present Simple A1 y población/activación de feedback_errores v1, desactivando solo otra evaluación activa si existiera. Conserva IDs existentes por código; nunca sobrescribe textos/criterios. No ejecuta seed_database ni initialize_database dentro de la herramienta: así no siembra preguntas ni sanea/elimina pendientes o inicializa cursores. Índices se crean fuera de la transacción; los datos curriculares y la activación del prompt se confirman juntos.

Tras las pruebas y nueva comparación del origen con el backup, se ejecuta --apply en trainer con servicios web aún detenidos; se repite y se comprueba idempotencia. Todo el resultado, incluidos índices, coincide con la copia ensayada. Se arrancan frontend/backend/Mongo Express con ambos flags false. La inicialización habitual no cambia documentos: vuelve a coincidir el manifiesto con la copia. La evidencia de usuarios, bancos, preguntas, Tests y Progreso es idéntica a la previa; el cambio en Asignaturas se limita a referencias de etiquetas y Prompts gana solo la evaluación v1.

### Estado habitual final
| Colección | Documentos |
|---|---:|
| Usuarios | 2 |
| Asignaturas | 1 |
| Prompts | 6 |
| Bancos | 1 |
| BancoEjercicios | 40 |
| Tests | 3 |
| Progreso | 2 |
| EtiquetasError | 10 |

Cuatro etiquetas generales, seis específicas, seis referencias en el tema y diez aplicables; nueve enviables al LLM excluyendo respuesta_vacia. Generación v4 y feedback_errores v1 activos en familias distintas. Los tres Tests existentes están completados y mantienen snapshots/respuestas/notas; no se crean tareas retroactivas. Colas de feedback y reposición: **cero pendientes, en curso o errores con reintento programado**, incluidos reintentos futuros.

Backend arranca con uvicorn app.main:create_app --factory, sin variables TRIAL, fixtures, wrappers ni restricción de huella/cupo global. COLLECTIONS contiene exactamente las ocho colecciones funcionales; ControlEnsayoFeedback no existe en trainer. La clave habitual está presente y TLS carga CA con CERT_REQUIRED/check_hostname, sin probar conexión externa.

Servicios saludables y HTTP 200: Vue localhost:5173/register, FastAPI localhost:8000/health, proxy Nginx /api/health y Mongo Express localhost:8081/db/trainer/ con autenticación local sin exponerla. GET de perfil de ambos usuarios y lectura propia de sus tres Tests en el backend real correctos, sin crear cuentas/intententos. Edge headless carga registro/catálogo a 375 px sin errores JS, desbordamiento ni peticiones de escritura.

### Pruebas y calidad
- **7 nuevas pruebas de integración**: dry-run de solo lectura, doble aplicación sin cambios, conservación de documentos/índices, rechazo de cambios pedagógicos/prompt/colección del arnés, activación exclusiva de evaluación, rechazo de feedback legado con contenido sin perderlo y publicación concurrente de ambos workers.
- Prueba concurrente con generación v4: ambos trabajos observados en_curso simultáneamente, proveedores bloqueados con eventos y liberados después. Una petición simulada de cada tipo; 30 nuevas preguntas en secuencias 31–60, cuotas 21/6/3, feedback completado, nota 9/10, cursores y snapshots intactos, sin ControlEnsayoFeedback. Ambas tareas se detienen limpiamente al cerrar lifespan.
- Suite backend completa: **575 aprobadas**, 220,00 s, cobertura backend/app **2294/2354=97,45 %**; scripts fuera del alcance vigente del agregado. Ruff y formato correctos, 63 archivos. Se mantiene advertencia previa Starlette/TestClient sobre HTTPX.
- Frontend completo: **120 aprobadas**, líneas **98,70 %**, ramas **94,16 %**; ESLint, Prettier de los tres archivos previamente modificados y build Vite correctos. Imágenes normales reconstruidas, Compose con perfil tools y CA válido; git diff --check correcto. No CI/Sonar remoto ejecutado.
- Primer pase de dos pruebas nuevas detectó campos extra en el JSON de login del helper; se ajustó el helper al contrato email/password. Una comprobación de inventario se corrigió para materializar un generador async antes de Counter. No fueron fallos funcionales ni cambios en datos del producto.

### Separación, evidencias y próximos pasos
Se detienen todos los contenedores F5 y la copia de adopción, sin down, eliminación de contenedores, bases o volúmenes persistentes. Se conserva el ensayo real, su resultado, fallo previo y cupo 1/1 consumido. Backup, manifiestos before/restored/copy.after/normal.after y live.audit se guardan en la carpeta privada .tools indicada, excluida de Git. No se importó nada del ensayo real al entorno habitual.

BANK_REFILL_ENABLED=false y FEEDBACK_ENABLED=false permanecen en la configuración efectiva habitual; .env no se modifica. Los comandos de activación/parada están en ADR-012. Activar antes de iniciar la demostración: entregas con feedback desactivado se registran como error terminal y no se regeneran retroactivamente al habilitar. Con 40 preguntas, un alumno nuevo dispone de dos reservas de diez antes de disparar la reposición al quedar 20. El cupo global de F5 no se aplica al entorno habitual: mantiene límites por tarea, por test y por rondas, no un presupuesto global de una llamada.

Pendientes: activación y demostración real del autor, evaluación pedagógica ampliada/etiqueta temporal y CI/Sonar del incremento. No llamadas reales, nuevas etiquetas, cambios de prompt, estadísticas, estética, README, staging, commits, pushes u otras escrituras Git.

## 2026-12-31 — Incremento 5: catálogo ESO implementado y población parcial limitada

### Alcance y protección
Se leen íntegramente AGENTS.md y TFG_INCREMENTO_5.md y se consultan ADR/seguimiento. La autorización permite generación real para quince temas, máximo tres llamadas por banco y 2 EUR estimados; sin feedback real ni ampliaciones funcionales. El original permanece intacto e ignorado. develop estaba limpia salvo dicho documento sin seguimiento.

Estado inicial real: trainer-schema3/trainer/trainer-local, volumen trainer-schema3_mongodb_data, MongoDB 8.0.38, servicios habituales detenidos y activación temporal previa true de ambos workers en el contenedor. .env conserva false. Ocho colecciones; Usuarios 3, Asignaturas 1, Prompts 6, Bancos 1, BancoEjercicios 70, Tests 7, Progreso 3, EtiquetasError 10. Present Simple A1 es el único banco; Past Simple no existe. Cero tareas activas o reintentables. Solo MongoDB y procesos puntuales de población; ninguna factoría habitual/F5 con proveedor real.

Backup previo .tools/increment5/before.archive.gz, SHA256 2A897CA2DD71D9F6FECCB0EEA931173862F43D7C18251B6CC5FD88E512F0B6D8: 101 documentos e índices restaurados exactamente en trainer_test_increment5_copy. Actualización ensayada dos veces sobre copia antes de aplicarla a trainer. No se reinicializan datos ni se eliminan volúmenes.

### Implementación y decisiones
- Quince temas en cuatro cursos (4/4/3/4), un banco por tema con MCER propio. Configuración del MVP, no equivalencia oficial curso/MCER. Sin acceso acumulativo ni cambios Vue.
- Registro pequeño seed_data/catalogo_eso.json y catorce fichas nuevas v1; Present Simple conserva fichas y banco v2. Sin colecciones, servicios o dependencias nuevas.
- 36 etiquetas específicas nuevas, reutilizando familias compatibles: total 46 y 52 asociaciones específicas por tema. Se conservan las diez originales y feedback v1 dinámico, sin llamadas reales de feedback.
- v4 y ModalBankQuestion estaban ligados a do/does y formas simples. Se añade v5 contextual, sin reescribir versiones previas ni plantilla de respaldo. Activación transaccional, desactivando solo v4. Present Simple conserva validador histórico, cuotas y ficha; nuevos temas usan patrones explícitos en el mismo motor.
- Cuotas 70/20/10 donde proceden tres modalidades, 70/30/0 en consecuencias condicionales y 100/0/0 en comparación y primer lote de estilo indirecto. Restos mayores, cuotas pendientes, deduplicación e intercalado existentes. Interrogativas nuevas no pueden esconder sujeto/verbo en la pista.
- scripts/populate_eso.py: actualización aditiva idempotente, confirmación de base/replica set, workers false y colas vacías. Candidatas sin publicar, revisión/reanudación conservando válidas y exclusiones; publicación por BankRefiller.claim/publish, con revalidación contextual, cuotas, fencing, deduplicación y transacción existentes. No inserción directa de respuestas del modelo.
- Ledger persistente local, exclusión mutua, reserva conservadora previa de coste y parada ante consumo desconocido, presupuesto o errores de configuración/facturación. Máximo tres llamadas por banco, sin reiniciar contadores. No es un límite global del worker habitual.

### Resultado real y límites
Se intentan los catorce bancos nuevos secuencialmente. Nueve publican treinta preguntas: Present Continuous, There is/are, Can/Can't, Past Simple, Past Continuous, Present Perfect, First Conditional, Second Conditional y Passive Voice. Con setenta originales de Present Simple: **340 preguntas y diez bancos poblados**.

Cinco configurados pero vacíos, sin tareas programadas ni publicación parcial: comparaciones (28 candidatas de contrato, distractores válidos), futuro (27, interrogativas mal formadas), modales (29, pistas/ambigüedad), Past Perfect (29, cuota incompleta) y Reported Speech (treinta estructurales, the day after sigue siendo un distractor válido de the next day). Todos agotan tres llamadas; se bloquean sus archivos de candidatas incluso con completo=true. No cuarta llamada ni ampliación del límite. **No se ha completado el objetivo de treinta preguntas en los quince bancos.** Evidencia conservada para otra sesión autorizada.

Se revisan muestras/enunciados y se excluyen treinta candidatas por contexto, concordancia colectiva o alternativas válidas. Una pregunta nueva de pasiva ya publicada necesitó revisión adicional: last September, solución Were y distractores Was/Are. Conserva ID/secuencia, pasa a versión 2 y revisada; no había snapshots asociados. Original y revisión en passive-review.json. No se toca ninguna pregunta anterior al incremento. No equivale a evaluación docente exhaustiva.

### Consumo y validación
Anthropic directo, claude-haiku-4-5-20251001 y máximo configurado 4096 tokens de salida. **34 llamadas reales**, 127.966 tokens de entrada y 42.181 de salida; ninguna de feedback. Tarifas oficiales consultadas 1/5 USD por MTok: 0,338871 USD; margen conservador 1 USD=1,25 EUR: **0,423589 EUR**, inferior a 2 EUR, sin afirmar facturación/IVA reales. Estimación histórica inicial de catorce lotes: 0,221466 USD; las rondas explican la diferencia. 492 preguntas recibidas: 45 rechazos de contrato, cuatro excedentes de cuota y treinta descartes de revisión previa; cero duplicados publicados. Veinte llamadas de recuperación. Latencias por llamada 1.565–22.852 ms. Detalle por banco/ronda en .tools/increment5 y en el informe A–G.

- **634 backend**, 152,53 s; cobertura de líneas app 2355/2419 = **97,35 %**. 59 nuevas frente a 575 previas; se actualizan expectativas obsoletas de versión/ficha desconocida sin reducir comprobaciones. Scripts fuera del agregado vigente.
- **120 frontend**, líneas **98,70 %**, ramas **94,16 %**; ESLint/build correctos. Prettier detecta CRLF en 26 archivos del checkout actual y pasa sobre copia temporal LF del mismo código, sin modificar frontend. El primer pase sobre una imagen de herramientas anterior señalaba 18; se verifica finalmente el árbol actual.
- Ruff/formato correctos, 66 archivos; builds backend/frontend, Compose normal/tools/CA y tests, git diff --check correctos. Warning Starlette/HTTPX previo conservado. Sin CI/Sonar remoto.
- Integraciones de catorce temas nuevos: fichas/contratos/corrección/etiquetas, publicación, cuotas, presupuesto, recuperación y bloqueo pedagógico. Worker real con proveedor simulado sobre dos bancos nuevos, progreso independiente, doble pendiente y rechazo de otro curso.
- Backup final after.archive.gz, SHA256 47F8B687259F5AAA54A89D0726494C3F13C54D4219D296A9BBD50D009850D786; 422 documentos restaurados e índices/documentos iguales. API sobre trainer_test_increment5_final con cuatro usuarios ficticios exclusivos de la copia: diez bancos disponibles, cinco agotados, snapshots/nota 8/10/contexto de feedback y tres bloques de pasiva. Cero llamadas externas en esa comprobación.
- Hashes exactos de Usuarios, Tests, Progreso, banco/setenta preguntas y diez etiquetas originales; textos/metadatos de prompts previos conservados salvo activo de v4. Índices iguales y referencias/secuencias/fronteras válidas. Repetir catálogo tras publicar deja idéntico manifiesto. Se rechaza un nombre trainer conectado al replica set equivocado antes de modificarlo.

### Estado final y memoria
Habitual: Usuarios 3, Asignaturas 1, Prompts 7, Bancos 15, BancoEjercicios 340, Tests 7, Progreso 3, EtiquetasError 46. Generación v5 y feedback v1 activos. Workers sin ejecutar y sin tareas activas; servicios detenidos como al comienzo, .env y configuración temporal previa conservados. Imagen backend nueva construida para el próximo arranque mediante Compose. No F5, README, dependencias, configuración permanente, Git de escritura ni cambios en el corrector.

Informe detallado A–G y reproducción en **docs/CATALOGO_ESO_INCREMENTO5.md**, permitido en Git; decisiones y seguimiento actualizados conservando el histórico. Útil para justificar ampliación por configuración, validación estructural frente a pedagógica y límites experimentales de coste/llamadas. Pendientes: cinco lotes con otra autorización, revisión docente, acceso acumulativo/estadísticas/nuevos formatos y CI/Sonar.

## 2027-01-02 — Incremento 5: corrección acotada de F1, F2 y F3

### Objetivo y cambios
Cerrar exclusivamente los tres hallazgos autorizados, sin nueva población ni cambios pedagógicos, funcionales de Vue o de infraestructura.

- **F1:** se conserva `bloqueo_revision` desde la lectura de la evidencia hasta su reconstrucción y el resumen de reanudación. La suficiencia estructural (`completo`) no aprueba un lote pedagógicamente bloqueado; el publicador lo rechaza antes de escribir. No se reinician consumo, rondas o presupuesto ni se pierden candidatas y métricas conocidas.
- **F2:** las exclusiones adicionales del colector se aplican también en backend mediante `sentence_key`. Se filtran tanto las candidatas reanudadas expresamente excluidas como las respuestas nuevas que repiten esos enunciados, preservando las demás candidatas y pidiendo solo cuotas pendientes. Sin exclusiones adicionales se conserva el recorrido habitual.
- **F3:** todos los temas distintos de Present Simple A1 requieren prompt v5 o posterior compatible. La comprobación precede a la selección del contrato y a cualquier llamada, incluidas las versiones 1–3 que antes podían alcanzar el contrato sin modalidades. Present Simple conserva sus contextos históricos soportados; v5 prepara los quince temas. No se reescriben prompts ni fichas.

### Regresiones y protección
35 casos nuevos en `backend/tests/test_eso_catalog.py`: Reported Speech con treinta candidatas, tres llamadas simuladas consumidas, bloqueo y cero rondas al reanudar; exclusiones repetidas con distinto espaciado/mayúsculas, conservación de progreso y cuotas; ausencia de exclusiones; doce contextos incompatibles v1–v4; cuatro contextos históricos de Present Simple y los quince de v5. El ensayo del bloqueo confirma que la publicación rechazada deja idénticos los documentos/índices aislados y el ledger, sin cuarta llamada.

Resultado final: **242 pruebas relacionadas aprobadas** en 62,83 s y **669 backend completas** en 178,78 s, sin omisiones (634 antes). Cobertura de líneas de `backend/app`: **2361/2424 = 97,40 %** (97,35 % antes), sin cambios de exclusiones o umbrales; scripts fuera del agregado vigente, con sus regresiones ejecutadas. Ruff y formato correctos en 66 archivos; `git diff --check` correcto. Se conserva el aviso previo Starlette/TestClient sobre HTTPX. MongoDB exclusivo de pruebas (`trainer-test`, almacenamiento temporal, bases aleatorias `trainer_test_*`), sin acceder a la BD habitual. Los 52 archivos reales de `.tools/increment5/` conservan sus SHA256, incluidas candidatas bloqueadas, consumo y backups. Los nuevos informes se separan en `.tools/increment5-fixes/`, ignorado. No se repite frontend porque no cambia su código ni los contratos HTTP. MongoDB aislado se detiene al finalizar; servicios habituales y `.env` permanecen intactos, con `BANK_REFILL_ENABLED=false`.

### Decisiones y pendientes
Se mantiene la separación entre validación estructural, exclusión determinista y aprobación pedagógica. No se añade un aprobador automático ni un nuevo disparador de generación. Detalle técnico en el apartado H de `docs/CATALOGO_ESO_INCREMENTO5.md` y en decisiones/seguimiento.

Quedan pendientes, sin implementación: **F4**, calidad pedagógica de reposición; **F5**, recuperación de publicaciones de población interrumpidas; **F6**, estabilidad de identificadores frente al orden del catálogo. Se registra además la futura inicialización reproducible del catálogo y contenido académico desde una instalación vacía sin llamadas obligatorias al LLM. Los cinco bancos reales siguen bloqueados y no se amplía su autorización. CI/SonarCloud remotos pendientes. README, documento original del incremento, datos habituales, flags, dependencias y Git de escritura intactos.
