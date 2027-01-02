# Incremento 5 — Catálogo ESO: ejecución y resultados

Fecha local verificada: 2026-12-31. Documento de especificación original leído íntegramente y conservado sin cambios, excluido mediante .gitignore. Estado: **implementación local validada y población parcial; cinco bancos bloqueados por el límite autorizado y/o revisión pedagógica**. No equivale a cierre satisfactorio de los quince bancos.

## A. Estado inicial y final

Entorno habitual confirmado: proyecto Compose trainer-schema3, BD trainer, replica set trainer-local, volumen externo trainer-schema3_mongodb_data, MongoDB 8.0.38. Archivos docker-compose.yml y overlay privado .tools/compose.ca.yml, conservando TLS verificado. No se utiliza el ensayo F5. Al comienzo los cuatro servicios habituales estaban detenidos; el contenedor backend conservaba la activación temporal previa de ambos workers (true). El .env habitual mantiene sus valores persistentes false. No había trabajos activos o reintentables: reposición anterior completada, cero feedback pendientes.

| Colección | Inicial | Final |
|---|---:|---:|
| Usuarios | 3 | 3 |
| Asignaturas | 1 | 1 |
| Prompts | 6 | 7 |
| Bancos | 1 | 15 |
| BancoEjercicios | 70 | 340 |
| Tests | 7 | 7 |
| Progreso | 3 | 3 |
| EtiquetasError | 10 | 46 |

Inicialmente solo existía Present Simple A1: 70 preguntas y ficha v2. Past Simple **no existía**. No se asumió que hubiera dos bancos poblados. Se preparan los quince temas con 4/4/3/4 temas en los cuatro cursos y un banco por tema. Se conservan el nivel, el tema y el banco de Present Simple, sus setenta documentos exactos y sus metadatos.

Resultado: diez bancos disponen de al menos treinta preguntas; cinco permanecen vacíos. Se publican 270 preguntas nuevas. No se inventan las 150 preguntas que faltan ni se publican las candidatas bloqueadas.

## B. Resultado por banco

Entrada/salida y llamadas corresponden exclusivamente a esta sesión. El tiempo es el acumulado de ejecución de generación de cada banco, excluidas las pausas de revisión; no mide la interfaz. Los estados «bloqueado» no indican una tarea en ejecución en MongoDB.

| Curso ESO | Tema | MCER | Iniciales | Nuevas publicadas | Finales | Llamadas | Tokens entrada / salida | Tiempo (s) | Estado | Incidencia |
|---|---|---|---:|---:|---:|---:|---|---:|---|---|
| 1.º | Present Simple | A1 | 70 | 0 | 70 | 0 | 0 / 0 | — | Conservado | Sin incidencia bloqueante. |
| 1.º | Present Continuous | A1 | 0 | 30 | 30 | 2 | 7329 / 2628 | 22.749 | Publicado | 2 exclusiones en revisión. |
| 1.º | There is / There are | A1 | 0 | 30 | 30 | 2 | 7189 / 2219 | 17.208 | Publicado | 1 exclusiones en revisión. |
| 1.º | Can / Can't | A1 | 0 | 30 | 30 | 2 | 7210 / 2882 | 22.113 | Publicado | 5 exclusiones en revisión. |
| 2.º | Past Simple | A1 | 0 | 30 | 30 | 1 | 3401 / 2336 | 17.620 | Publicado | Sin incidencia bloqueante. |
| 2.º | Past Continuous | A2 | 0 | 30 | 30 | 3 | 11.072 / 2779 | 23.703 | Publicado | 2 exclusiones en revisión. |
| 2.º | Comparatives and Superlatives | A2 | 0 | 0 | 0 | 3 | 11.272 / 3198 | 25.777 | Bloqueado | 28 candidatas de contrato; alternativas válidas entre los distractores. Tres llamadas agotadas. |
| 2.º | Future: Will / Going to | A2 | 0 | 0 | 0 | 3 | 11.631 / 3466 | 29.564 | Bloqueado | 27 candidatas; interrogativas mal formadas. Tres llamadas agotadas. |
| 3.º | Present Perfect | A2 | 0 | 30 | 30 | 2 | 7317 / 2613 | 21.372 | Publicado | 1 exclusiones en revisión. |
| 3.º | First Conditional | A2 | 0 | 30 | 30 | 1 | 3455 / 2554 | 19.467 | Publicado | Sin incidencia bloqueante. |
| 3.º | Modal Verbs | A2 | 0 | 0 | 0 | 3 | 11.539 / 3249 | 26.905 | Bloqueado | 29 candidatas; formato y ambigüedad de modales. Tres llamadas agotadas. |
| 4.º | Past Perfect | B1 | 0 | 0 | 0 | 3 | 10.901 / 4598 | 36.661 | Bloqueado | 29 candidatas; cuota incompleta tras rechazos de contrato. Tres llamadas agotadas. |
| 4.º | Second Conditional | B1 | 0 | 30 | 30 | 3 | 11.446 / 3008 | 24.743 | Publicado | Sin incidencia bloqueante. |
| 4.º | Passive Voice | B1 | 0 | 30 | 30 | 3 | 11.393 / 3132 | 26.618 | Publicado | 1 exclusiones en revisión. |
| 4.º | Reported Speech | B1 | 0 | 0 | 0 | 3 | 12.811 / 3519 | 29.890 | Bloqueado | 30 candidatas de contrato; «the day after» sigue siendo distractor válido. Tres llamadas agotadas. |

Las candidatas pendientes de esos cinco bancos son **28, 27, 29, 29 y 30**, respectivamente. «Completo por contrato» no significa «aprobado pedagógicamente»: Reported Speech llega a treinta pero contiene un distractor válido. Los archivos de candidatas llevan bloqueo_revision; el publicador de la herramienta rechaza su publicación incluso si completo=true. Sus bancos conservan publicado_hasta=0, ultima_generacion=null y reposicion=null; no se dejan tareas listas para consumir API al reanudar el backend.

## C. Configuración pedagógica

- Distribución curricular exactamente acordada, sin equivalencia oficial curso/MCER y sin variantes I/II ni bancos duplicados por curso.
- Catorce fichas nuevas v1 en backend/content/ingles/<codigo>/<MCER>/v1.md. Present Simple A1 v1/v2 permanece intacto y el banco sigue referenciando v2.
- Fichas con objetivo, gramática, alcance del hueco, exclusiones, nivel, ejemplos, alternativas, distractores, vocabulario, restricciones de contenido y criterios de ambigüedad.
- 70/20/10 por contenido en las once familias que admiten las tres modalidades; 70/30/0 en First y Second Conditional (polaridad de la consecuencia); 100/0/0 en Comparatives and Superlatives y en el lote inicial de Reported Speech. No se inventan interrogativas para cubrir cuotas.
- Restos mayores y desempate afirmativa/negativa/interrogativa, generación por cuotas pendientes e intercalado existentes. Para treinta: 21/6/3, 21/9/0 o 30/0/0.
- Quince bancos configurados, 52 asociaciones específicas por tema, 36 etiquetas nuevas. Total 46: cuatro generales y 42 específicas. Se reutilizan las de -ing, be, participio, modales y will entre temas cuando coinciden sus criterios; no se altera ninguna de las diez originales.
- Generales activas más específicas activas del tema/nivel; respuesta_vacia sigue excluida del LLM. No se amplía todo el curso con etiquetas de un único tema.
- El catálogo completo (nombre, criterio y teoría breve en castellano) vive en backend/seed_data/etiquetas_eso.json; las asociaciones y políticas, en catalogo_eso.json. Feedback utiliza el prompt v1 existente sin cambios ni llamadas reales.

| Tema / nivel | Códigos específicos asociados |
|---|---|
| Present Simple (A1) | `concordancia_tercera_persona`, `auxiliar_do_does`, `forma_verbal_tras_auxiliar`, `negacion_present_simple`, `orden_interrogativo_present_simple`, `uso_have_has` |
| Present Continuous (A1) | `auxiliar_be_presente`, `formacion_ing`, `negacion_con_be`, `orden_interrogativo_be` |
| There is / There are (A1) | `concordancia_there_be`, `negacion_con_be`, `orden_interrogativo_be` |
| Can / Can't (A1) | `forma_base_tras_modal`, `negacion_modal`, `orden_interrogativo_modal` |
| Past Simple (A1) | `pasado_regular`, `pasado_irregular`, `auxiliar_did`, `forma_base_tras_did` |
| Past Continuous (A2) | `auxiliar_be_pasado`, `formacion_ing`, `negacion_con_be`, `orden_interrogativo_be` |
| Comparatives and Superlatives (A2) | `formacion_comparativo`, `formacion_superlativo`, `comparacion_irregular`, `uso_than_the` |
| Future: Will / Going to (A2) | `construccion_will`, `construccion_going_to`, `seleccion_futuro` |
| Present Perfect (A2) | `auxiliar_have_has_perfecto`, `formacion_participio`, `marcadores_perfecto` |
| First Conditional (A2) | `clausula_if_presente`, `construccion_will` |
| Modal Verbs (A2) | `seleccion_modal`, `forma_base_tras_modal`, `negacion_modal`, `obligacion_prohibicion` |
| Past Perfect (B1) | `auxiliar_had`, `formacion_participio`, `anterioridad_pasada` |
| Second Conditional (B1) | `clausula_if_pasado`, `construccion_would` |
| Passive Voice (B1) | `auxiliar_pasiva`, `formacion_participio`, `tiempo_pasiva` |
| Reported Speech (B1) | `tiempo_reportado`, `pronombre_reportado`, `referencia_temporal_reportada`, `say_tell` |

Revisión de contenido: se detectan y excluyen contextos temporales imprecisos, usos de can ajenos a habilidad, nombres colectivos con concordancia variable y distractores que son alternativas gramaticalmente válidas. Hay treinta exclusiones explícitas en la revisión previa. Se conserva la evidencia anterior a cada revisión. La corrección determinista no se modifica: strip exterior, casefold según snapshot y alternativas explícitas, incluidas contracciones.

En una pregunta nueva de pasiva ya publicada se detectó una ambigüedad adicional Are/Were. Se corrigió con last September, solución Were y distractores Was/Are, sin nueva llamada. Conserva ID, banco y secuencia, pasa a versión 2 y validacion.pedagogica=revisada. No tenía snapshots asociados. Original, cambio y aplicación se conservan en .tools/increment5/passive-review.json. No se modifica ninguna de las setenta preguntas anteriores al incremento.

**Límite de la revisión:** comprobaciones deterministas y revisión de muestras/enunciados; no constituyen una evaluación pedagógica exhaustiva realizada por un docente. Se observan vocabulario o contextos mejorables y cierta repetición de estructuras. No se afirma que la validación automática demuestre corrección lingüística de todos los distractores.

## D. Consumo real autorizado

- Proveedor Anthropic directo y modelo existente **claude-haiku-4-5-20251001**, sin cambiar modelo, TLS ni autenticación. Máximo de salida configurado: 4096 tokens por llamada.
- **34 llamadas reales**, todas con métricas conocidas; ninguna de feedback. Máximo por banco: tres. Catorce bancos nuevos procesados secuencialmente; cero llamadas para Present Simple.
- **127.966 tokens de entrada y 42.181 de salida**.
- Coste estimado **0,338871 USD**. Se aplican 1 USD/MTok de entrada y 5 USD/MTok de salida, precios de Haiku 4.5 consultados en la documentación oficial. Cálculo: (127966 + 5 × 42181) / 1 000 000.
- Antes de empezar: estimación histórica de 4.054/2.353 tokens por treinta preguntas, catorce lotes ≈0,221466 USD. Fue una estimación, no una promesa de cantidad de rondas.
- El BCE publicaba 1 EUR=1,0597 USD el 30/12/2026. Para limitar consumo se usa deliberadamente un margen mayor: **1 USD=1,25 EUR** como techo conservador, no como cotización. Resultado **0,423589 EUR**, inferior al máximo de 2 EUR; no es una factura ni verifica IVA/cargos reales de la cuenta.
- Antes de cada envío se reserva el coste de un límite conservador de entrada (bytes UTF-8 del prompt/esquema más 8192) y de todos los tokens máximos de salida. Se liquida con métricas conocidas. Si faltan consumos se mantiene la reserva y se detiene la sesión; no se inventan ceros.
- Ledger persistente consumo.json y exclusión mutua mediante fichero local. No se reinicia al repetir un comando. Autenticación/facturación/configuración bloquean llamadas posteriores. La herramienta no activa workers.
- **492 preguntas recibidas**; 45 rechazadas por contrato, cero duplicadas aceptadas/descartadas en esta ejecución, cuatro excedentes de cuota y treinta descartadas en revisión previa. Cero duplicados publicados.
- Veinte llamadas de recuperación además de las catorce iniciales. Tiempo por llamada: **1.565–22.852 ms**, medido alrededor del adaptador. Las métricas por banco y por ronda se conservan, también para los bancos no publicados.

Fuentes de precios: [Anthropic, Haiku 4.5](https://platform.claude.com/docs/en/models/haiku-4-5/overview) y [tarifas](https://platform.claude.com/docs/en/about-claude/pricing). Cambio de referencia: [BCE](https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.nb.html).

## E. Adaptaciones técnicas y validación

El prompt v4 y ModalBankQuestion estaban ligados a do/does, negativas con verbo base y afirmativas de una palabra. Imponerlos a los nuevos temas habría rechazado contenido válido o exigido falsear modalidades.

Se prepara y activa **generacion_banco v5**, contextual y restrictivo. Se conservan las versiones anteriores, sus textos y el feedback v1; solo se desactiva v4 al activar v5 de forma transaccional. Se mantiene una generación activa por asignatura. Present Simple conserva su ficha, cuotas y validador histórico; v5 delega el contenido académico en las fichas. No hay plantilla hardcodeada de respaldo.

El contrato contextual de los temas nuevos comprueba modalidad, estructura básica según tema/nivel, hueco único, pistas, interrogativas, alternativas negativas y ausencia de etiquetas en el enunciado. Refuerza que una interrogativa no esconda sujeto y verbo dentro de la pista. Se valida en recogida y se vuelve a validar al publicar. No se elimina ninguna regla del contrato histórico.

El colector compartido conserva válidas, excluye candidatas y rechazos de revisión y pide solo las cuotas faltantes. La población genera primero candidatas sin escribir preguntas; tras revisión explícita usa **BankRefiller.claim/publish**, con fencing, deduplicación, cuotas, intercalado y transacción existentes. No inserta respuestas del modelo directamente.

Archivos principales:
- app/academic_content.py, content.py y bank_contracts.py.
- app/prompts.py, generation.py, replenishment.py y seed.py.
- scripts/populate_eso.py y activate_generation_prompt.py.
- seed_data/catalogo_eso.json, etiquetas_eso.json y prompts/generacion_banco.v5.txt.
- Catorce fichas y tests/test_eso_catalog.py, eso_examples.json; expectativas obsoletas de test_prompts.py y test_modalities.py actualizadas a versiones/fichas realmente desconocidas.
- .gitignore y documentación técnica/seguimiento.

Validación final:
- **634 tests backend aprobados**, 152,53 s. Cobertura de líneas backend/app: **2355/2419 = 97,35 %**; scripts fuera del agregado vigente. No se cambian exclusiones ni umbrales.
- **120 tests frontend**, cobertura de líneas **98,70 %**, ramas **94,16 %**.
- Ruff y formato: 66 archivos correctos. ESLint, build frontend Vite y construcción backend Docker correctos.
- Prettier detecta CRLF en **26 archivos del checkout frontend actual**; pasa sobre copia temporal LF del mismo código sin modificar el checkout. Un primer pase sobre la imagen de herramientas anterior señalaba 18; la comprobación final usa el árbol actual. Se registra la limitación, sin reformatear archivos ajenos.
- Compose normal con perfil tools y CA, y Compose de tests, válidos; git diff --check correcto.
- Nuevas pruebas de fichas, reglas por tema, cuotas cero/redondeos, respuestas multipalabra/contracciones, corrección, etiquetas contextuales, idempotencia, presupuesto persistente, revisión/reanudación, rechazo sin publicación, nuevos bancos mediante el worker real con proveedor simulado, autorización por curso y cursores independientes.
- Warning previo Starlette/TestClient sobre HTTPX conservado. No análisis remoto CI/Sonar ni Quality Gate afirmados.
- Restauración final exacta en trainer_test_increment5_final: cuatro usuarios ficticios exclusivos de la copia, diez bancos disponibles, cinco agotados, reservas 1–10 y tres bloques de pasiva, snapshots privados, corrección 8/10 con un error y una vacía, contexto LLM de una sola respuesta, consulta de feedback sin proveedor. **Cero llamadas LLM en esa validación**.
- Se rechaza de forma local un destino con nombre trainer pero replica set trainer-test, antes de modificarlo.

## F. Integridad, copia y reproducción

Copia previa: **.tools/increment5/before.archive.gz**; SHA256 **2A897CA2DD71D9F6FECCB0EEA931173862F43D7C18251B6CC5FD88E512F0B6D8**. 101 documentos e índices restaurados sin errores en trainer_test_increment5_copy; hashes de las ocho colecciones iguales al origen antes de ensayar la actualización.

Copia final: **.tools/increment5/after.archive.gz**; SHA256 **47F8B687259F5AAA54A89D0726494C3F13C54D4219D296A9BBD50D009850D786**. 422 documentos; restauración sin drop sobre trainer_test_increment5_final e igualdad de datos/índices antes de las pruebas de la aplicación.

Se comprueban mediante hashes todos los Usuarios, Tests y Progreso originales, las setenta preguntas de Present Simple y su banco completo. También las diez etiquetas originales y los prompts anteriores, salvo el cambio autorizado de activo en v4. Todos los índices conservan su hash. Se validan los ocho modelos, referencias académicas, bancos, fichas/hash, etiquetas, propietarios, prompts, secuencias consecutivas, fronteras y cuotas. Repetir la actualización tras poblar conserva el manifiesto completo. Ocho colecciones; sin ControlEnsayoFeedback.

No se arranca ni modifica F5, ni se borra dato o volumen. No pruebas sobre las cuentas reales. No código Vue, infraestructura, dependencias, corrector ni arquitectura de workers modificados. Los servicios habituales se dejan detenidos como al comienzo; se conservan tanto .env como la configuración temporal previa de los contenedores. Ambos workers permanecen sin ejecutar y sin tareas activas. La imagen backend se construye con el código nuevo para el siguiente arranque mediante Compose.

Comprobación reproducible **sin llamadas** desde PowerShell, raíz del repositorio:

```powershell
$env:BANK_REFILL_ENABLED = 'false'
$env:FEEDBACK_ENABLED = 'false'
$evidenciasContenido = Join-Path (Get-Location) '.tools/increment5'
docker compose build backend
docker compose up -d mongodb
docker compose run --rm --no-deps -T -v "${evidenciasContenido}:/evidence" backend python -m scripts.populate_eso --entorno habitual --confirmar-base trainer --evidencias /evidence
```

Añadir --aplicar-catalogo aplica o repite solo el catálogo idempotente, sin llamadas ni preguntas. La herramienta verifica base y replica set: trainer/trainer-local habitual; trainer_test_*/trainer-test aislado.

Generar requiere explícitamente --generar --api-real --tema y produce candidatas; --publicar publica solo un lote completo sin bloqueo de revisión. --reanudar permite mantener válidas y el ledger, y --rechazar-indices identifica índices cero-based de las candidatas actuales, conservando exclusiones e historia local. **No repetir ahora las generaciones bloqueadas ni borrar consumo.json: han agotado la autorización de esta sesión.**

Para una instalación vacía aislada: ejecutar seed habitual, activar v4 para adoptar la ficha Present Simple v2 mediante la herramienta existente y aplicar el catálogo ESO. Nunca ejecutar esa secuencia a ciegas sobre desarrollo ni reactivar v4 en el entorno ya actualizado. Las generaciones requieren otra autorización explícita y su presupuesto; el seed no llama al LLM.

Para reproducir exactamente este conjunto sin gastar tokens, restaurar la copia final en una base aislada nueva siguiendo docs/COPIA_RESTAURACION.md y contrastar el manifiesto. No restaurar encima de trainer ni utilizar --drop. La revisión manual de pasiva está documentada, con original y versión 2, en passive-review.json. Los archivos .tools contienen datos privados de prueba/backup y están excluidos de Git.

Git: únicamente consultas. Sin staging, commits, pushes, cambios de rama o configuración Git. develop sigue activa. README intacto. TFG_INCREMENTO_5.md sigue ignorado y conserva SHA256 **DCEA49B4C804E4D29F39965B37308A1B2D175437DCF602725554D0E534FA7A66**.

## G. Pendientes y límites

1. **Cinco bancos sin publicar**: revisar primero sus candidatas y causas, corregir la configuración pedagógica/prompt de forma versionada cuando proceda y acordar una nueva sesión de generación. No ampliar el cupo actual ni volver a generar los nueve lotes válidos.
2. Reported Speech y comparaciones requieren controlar sinónimos/alternativas correctas entre distractores. Future y Modal Verbs requieren mejorar la delimitación de interrogativas y pistas. Past Perfect no completó la cuota dentro de tres llamadas.
3. Los patrones detectan estructura, no verdad semántica. Mantener revisión docente de muestras y ampliar evaluación; algunas pistas de Past Simple se repiten y el vocabulario de ciertas preguntas puede mejorarse.
4. Si se habilita el worker habitual y se selecciona un banco vacío, el flujo de agotamiento existente puede solicitar un lote nuevo. El ledger de población **no es un límite global del worker de producción**. Mantener ambos flags false al inspeccionar estos resultados.
5. Autorización estricta del curso actual, sin acceso acumulativo. Nuevos cursos disponibles en registro y temas del curso mediante el frontend existente; usuarios previos conservan su perfil.
6. Sin estadísticas, elección múltiple, cloze, bancos preparados, nuevos servicios/colecciones ni cambios en feedback. Su desarrollo corresponde a otros incrementos.
7. Validación remota CI/Sonar pendiente. No presentar esta población parcial como cumplimiento de treinta preguntas en los quince bancos.

## H. 2027-01-02 — Correcciones acotadas tras la auditoría: F1, F2 y F3

Esta revisión no vuelve a poblar bancos ni modifica las evidencias de la ejecución del 31 de diciembre. Los resultados y consumos de los apartados anteriores son históricos y permanecen vigentes.

- **F1, bloqueo pedagógico:** `resume_review` devuelve también `bloqueo_revision` y `generate_candidates` lo conserva al reconstruir la evidencia y en su resumen. `completo` sigue describiendo la suficiencia estructural del lote, no su aprobación pedagógica. El publicador rechaza explícitamente un bloqueo vigente antes de escribir en MongoDB. Treinta candidatas con tres llamadas consumidas no quedan aprobadas al reanudar con cero rondas disponibles; tampoco se reinicia el ledger ni se descartan las candidatas o métricas.
- **F2, exclusiones deterministas:** `collect_generation_batch` materializa las exclusiones adicionales, retira de un progreso reanudado únicamente las candidatas expresamente excluidas y las incorpora al conjunto backend de deduplicación en cada ronda. Utiliza `sentence_key`, igual que la comparación con el banco: normalización de espacios y `casefold`, sin depender de los distractores. Se conservan las demás candidatas y se solicitan las cuotas pendientes. Las instrucciones del prompt complementan este filtro, no lo sustituyen.
- **F3, contexto y versión:** `prepare_generation_context` rechaza versiones anteriores a v5 para cualquier contexto distinto de Present Simple A1, antes de llamar al proveedor. Se cierra el paso por v1–v3 y se sigue rechazando v4 para los temas nuevos. Present Simple A1 mantiene la compatibilidad expresamente soportada con v1–v3 y con v4/ficha v2; v5 prepara correctamente los quince contextos configurados. No se modifica ningún texto de prompt ni ficha.

Se añaden 35 casos de regresión en `backend/tests/test_eso_catalog.py`: Reported Speech con bloqueo y cupo agotado; proveedor que repite un enunciado excluido con otras mayúsculas/espacios; conservación de candidatas válidas y cuotas; recorrido sin exclusiones adicionales; rechazo de v1–v4 en tres temas representativos antes de llamar; cuatro contextos históricos de Present Simple y los quince contextos con v5. El ensayo del bloqueo comprueba además la igualdad del presupuesto persistente, de las preguntas, rondas y métricas conocidas y de los datos/índices de la BD simulada después del rechazo de publicación.

**Validación local de esta corrección:** 242 pruebas relacionadas aprobadas (62,83 s); suite completa **669 aprobadas** (178,78 s), sin omisiones, frente a las 634 anteriores. Cobertura de líneas de `backend/app`: **2361/2424 = 97,40 %**, frente al 97,35 % previo, sin modificar exclusiones o umbrales; los scripts siguen fuera del agregado vigente aunque sus regresiones se ejecutan. Ruff y formato correctos en 66 archivos; `git diff --check` correcto. Se conserva el aviso previo Starlette/TestClient sobre HTTPX. Solo MongoDB de `compose.test.yml`, replica set `trainer-test`, almacenamiento temporal y bases aleatorias `trainer_test_*`; proveedores simulados, sin acceso a la BD habitual ni llamadas reales. Los 52 archivos privados originales de `.tools/increment5/`, incluidos ledger, candidatas y backups, conservan sus SHA256. Informes nuevos separados en `.tools/increment5-fixes/` e ignorados. No se repiten pruebas frontend porque no cambia su código ni sus contratos HTTP. MongoDB de pruebas se detiene al terminar; los servicios habituales permanecen detenidos y `BANK_REFILL_ENABLED=false` sigue intacto en `.env`.

### Pendientes explícitos, fuera de estas correcciones

| Hallazgo / tarea | Estado y límite |
|---|---|
| **F4 — Calidad pedagógica de reposición** | Pendiente antes de cerrar el MVP: la validación estructural del worker no garantiza por sí sola la incorrección semántica de cada distractor. La revisión de población no equivale a una garantía automática ni se incorpora ahora al worker. |
| **F5 — Publicación interrumpida** | Pendiente: definir la recuperación de una publicación de población interrumpida después de crear/reclamar su tarea, sin regenerar ni eludir `require_idle`. No se modifica el mecanismo en esta tarea. |
| **F6 — Identificadores y orden del catálogo** | Pendiente: los identificadores derivados de posiciones necesitan estabilidad si se reordena o intercala el catálogo. No se renumeran datos ni se cambia su estrategia ahora. |
| **Inicialización reproducible sin LLM obligatorio** | Tarea futura: preparar catálogo y contenido académico inicial reproducibles desde una instalación vacía mediante archivos versionables y sin generación obligatoria. Las 270 preguntas reales siguen dependiendo de la BD y sus backups; no se exportan ni repueblan en esta corrección. |

La corrección de F1–F3 no resuelve esos pendientes ni completa los cinco bancos bloqueados. CI/SonarCloud remotos continúan pendientes de una nueva ejecución; no se modifica ninguna regla, exclusión o umbral de calidad.
