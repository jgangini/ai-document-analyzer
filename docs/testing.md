# Pruebas de AI Document Analyzer

En Chromium, `tests/test_apex_ui.py` comprueba el icono SVG de Dashboards y las etiquetas internas de Name, Agent y Task al editar un equipo. En Monitoring verifica que Cancel cierre el diálogo sin modificar el historial y que la confirmación «Deleted successfully.» aparezca tras una eliminación correcta.

Ejecuta las comprobaciones desde la raíz con Python 3.11 o 3.12, uv y Terraform. Para los dobles de proveedor de `terraform test` se requiere Terraform 1.7 o posterior. Las pruebas de controles APEX usan Chromium cuando está disponible en el entorno.

```powershell
uv sync --locked
uv run --locked python -m pytest -q
terraform -chdir=terraform init -backend=false
terraform -chdir=terraform fmt -check -recursive
terraform -chdir=terraform validate
terraform -chdir=terraform test
```

Python cubre la extracción, la previsualización, los controles de APEX y los hooks de instalación. Las pruebas de Terraform usan un proveedor simulado y comprueban los modos de creación y reutilización sin aprovisionar recursos OCI. La prueba `reuse_functions_application` comprueba que la Function pertenece al estado del despliegue y apunta a la aplicación compartida, que queda fuera del estado junto con sus logs. Terraform ejecuta el Destroy sobre ese estado simulado al terminar el archivo de pruebas.

## Evaluación del equipo activo en APEX

En diciembre de 2026 se ejecutaron 72 consultas sobre 19 PDF de desarrollo con el equipo activo `INV_DOCUMENT_INTELLIGENCE`. Cada pregunta usó una sesión de administrador independiente, sin historial previo. Se conservaron los 782 vectores, el umbral 0,84 y el máximo de ocho pasajes. El [rol](modelo/rol-invocacion.md) y la [tarea](modelo/task-seleccion.md) corresponden a la combinación A del [instalador](../database/register_chat_team.sql).

| Resultado | Última prueba aislada de A | Equipo activo |
| --- | ---: | ---: |
| Respuestas respaldadas o identificaciones correctas | 56/60 | 57/60 |
| Aclaraciones correctas en controles sin evidencia | 12/12 | 12/12 |
| Preguntas con invocación verificada | 69/72 | 70/72 |
| Mediana de la llamada | 47,18 s | 41,40 s |
| Percentil 95 | 126,72 s | 100,91 s |

El equipo activo resolvió 20 de 20 contratos, 19 de 20 autorizaciones y 18 de 20 reportes. Una autorización produjo una aclaración de alcance. En dos reportes Oracle rechazó la acción antes de ejecutar la herramienta. En un caso había delimitadores de código y en el otro el nombre se unió a `Action Input`. Los tres casos cuentan como fallos.

Para comparar otra revisión, conserva las preguntas, los permisos, el perfil y la huella del índice. Verifica en el historial de Oracle la herramienta invocada y contrasta el archivo, las páginas y los datos citados con la referencia. Evalúa por separado los controles sin evidencia. El conjunto privado también sirvió para ajustar instrucciones. Una sola ejecución con esa muestra no demuestra estabilidad ni valida un despliegue desde cero.

## Settings y Select AI en local

La [regresión de permisos](../tests/sql/document_access.sql) se ejecuta desde `scripts/prove_select_ai.py`. Comprueba con cuatro operadores la lectura individual y por grupo, la separación de un miembro del ZIP, la denegación de cambios, la revocación de originales y resultados guardados, la ocultación y la entrega de revisiones fuera de orden. También valida el desglose por carpeta y versión, la cuenta inactiva y la unión de permisos sin duplicados. Python comprueba la huella de los bytes enviados a Oracle. Las pruebas locales de **Groups** y **Share** en Edge simulan las respuestas de APEX.

**Assign batch** exige verificar de nuevo al propietario al cambiar la selección. La prueba independiente `scripts/prove_database.py` con APEX en FREEPDB1 requiere además `INV_TEST_ADMIN_USERNAME` para asignar el lote externo a PROOF_REVIEWER. Primero comprueba que ese revisor no puede ver el lote sin asignar.

La ejecución estándar de `scripts/prove_select_ai.py` incluye la [regresión SQL de grupos y dispositivos MCP](../tests/sql/mcp_devices.sql). Simula la identidad de APEX en Oracle Free, confirma que solo el propietario puede aprobar una vinculación, verifica el vencimiento y la revocación y comprueba que reactivar al operador no restaura credenciales. Después abre dos sesiones SQL*Plus en paralelo con el mismo código sintético y exige un solo canje exitoso. La prueba no abre un servicio HTTP. Las validaciones integradas de APEX, ORDS y Codex figuran en el [plan maestro](plan-document-intelligence.md).

Chromium prueba que **AI Assistant** se maximice con el historial a la izquierda, que el cuadro de texto crezca hasta cinco líneas y que el contador respete el límite de 500 caracteres. Comprueba la creación de chats con nombres de hasta 20 caracteres, el cambio de conversación y la eliminación tras confirmar. También comprueba el envío, los totales y la apertura y cierre del diálogo **View SQL** con y sin movimiento reducido.

La prueba de navegación en Chromium comprueba que la barra del documento no reduzca el ancho de la ventana mientras se ajustan los paneles. Usa el pie fijo y el espaciado de APEX, provoca desbordamiento antes de `pageshow` y verifica que el panel interior pueda desplazarse. También comprueba que una página larga recupere el desplazamiento general al terminar de cargar. Se ejecuta con movimiento normal y reducido.

La prueba de las vistas previas de instrucciones compara la tipografía, el interlineado y los márgenes de títulos, párrafos y listas en Extraction (VLM) y Select AI, incluso cuando las regiones de APEX tienen tamaños de letra distintos.

Las pruebas de foco comprueban el borde transparente del encabezado, el foco claro del menú lateral y el indicador rojo de la opción seleccionada. Los controles del contenido usan el color neutro de la aplicación.

Las pruebas de Select AI verifican la búsqueda literal en el código, el estado de los pasos al limpiar el filtro y el radio exterior de los paneles. El constructor se prueba en Chromium con respuestas simuladas. Se comprueban los cuatro tipos de nodo, la jerarquía de equipos, el cambio de nombre y la eliminación de referencias de borradores. La prueba revisa el PL/SQL antes de enviar datos estructurados a AI_ACTION, evita el doble envío y verifica la recarga desde Oracle y el manejo de conflictos. `tests/sql/query_agent.sql` comprueba que un revisor no pueda enviar definiciones.

En APEX y MCP, prueba con una cuenta vinculada que solo pueda leer un PDF de prueba. Una sola pregunta documental debe devolver la página y quedar en el historial sin diálogo de confirmación. Consulta después un PDF sin compartir, revoca el dispositivo y comprueba la denegación. Las comprobaciones históricas de consentimiento por pregunta describen el flujo anterior.

Para validar el chat en desarrollo, abre la página 17 como ADMIN. Comprueba el rol del agente y las herramientas asignadas al equipo activo. En desarrollo registra el equipo activo y sus asignaciones. Prueba en ese mismo equipo las herramientas SQL y RAG nativas y las funciones personalizadas autorizadas. Restaura las asignaciones al terminar. Para cada ejecución verifica que USER_AI_AGENT_TEAM_HISTORY.TEAM_NAME coincida con el equipo configurado y que USER_AI_AGENT_TOOL_HISTORY registre la herramienta asignada a la tarea. Coteja los cinco nombres de contratos con INV_AI_DOCUMENTS. Para el resumen indica un PDF visible para el lector y comprueba las páginas citadas. En RAG nativo, comprueba que una única invocación de la herramienta durante RUN_TEAM incluya Sources para el PDF autorizado. Coteja las páginas con la respuesta de INV_QUERY_HISTORY.ASK. Repite con otra identidad REVIEW sin acceso al archivo, después con una concesión de lectura y por último con la concesión revocada. Solo el segundo intento debe devolver fuentes. Como control negativo, llama directamente a `INV_QUERY_HISTORY.ASK` con `p_consent => 'N'` y comprueba que no devuelve fuentes. Verifica que un fragmento sintético con otra clave de turno quede fuera incluso para el mismo PDF. Comprueba la limpieza física como ADMIN exento de VPD. Para SQL confirma SHOWSQL o, si el agente elige RUNSQL, que la lectura inicial no contiene filas de la aplicación. Comprueba que un archivo sin acceso no alcance RAG. Verifica al terminar que el inventario, el equipo activo y la tabla de vectores transitorios queden como estaban. Tras editar, recarga con **Refresh**. Ejecuta las pruebas de [conversación y recuperación](#contratos-con-select-ai-rag) a través de INV_QUERY_HISTORY.ASK y contrasta cada executionId con el historial de herramientas de Oracle.

El 18-12-2026 se creó y retiró un agente temporal desde APEX 100. También se modificó el rol de INV_CONTRACT_ANALYST desde el editor y se verificó al recargar. INV_CONTRACT_REVIEW ejecutó la tarea INV_CONTRACT_LOOKUP antes y después de esa edición. En ambas ejecuciones devolvió los cinco nombres de archivo de RL-IPS-2026-0311 a 0315 mediante INV_DOCUMENT_SQL. En la prueba independiente del chat con xai.grok-4.7, las tres referencias de cada resumen coincidieron con las páginas recuperadas. Las fechas de fin, los preavisos de 60, 45, 30, 60 y 45 días y las primeras tarifas coincidieron con la evidencia. La tabla de vectores transitorios quedó vacía.

La prueba de dashboards verifica el margen inferior compartido con Select AI, el tamaño de los botones SVG, las pestañas inferiores, el movimiento por arrastre o teclado a una celda libre y la cancelación del arrastre. También comprueba que guardar conserva el tamaño, el orden y la posición de las tarjetas, que abrir el tablero lee resultados guardados y que la actualización manual muestra los fallos parciales. En Oracle Free, la prueba cubre la separación por propietario y rol, el resultado sin recalcular, la actualización manual, el rechazo de posiciones inválidas, los nombres únicos y la reversión de cambios parciales.

`scripts/prove_select_ai.py` usa el contenedor Oracle Free desechable `invoice-select-ai-oracle`, sin APEX instalado. Crea un esquema de prueba y un doble de Select AI. Con `--baseline-schema` también prueba la migración y la reejecución desde un DDL anterior. La prueba requiere el contenedor disponible y no llama al proveedor externo.

```powershell
docker run -d --rm --name invoice-select-ai-oracle -e ORACLE_RANDOM_PASSWORD=yes gvenzl/oracle-free:23-slim-faststart
uv run --locked python scripts/prove_select_ai.py
uv run --locked python scripts/prove_select_ai.py --baseline-schema <schema-de-la-release-anterior.sql>
docker stop invoice-select-ai-oracle
```

El corpus sintético comprueba conteos por propietario y estado, importes separados por moneda, consultas por número de factura y por PDF, campos de distintas versiones y fechas de procesamiento de Batch y Direct, el SQL con parámetros que sustenta cada respuesta, preguntas fuera de alcance y aislamiento de la memoria de filtros entre usuarios y sesiones. También verifica la persistencia de DocVLM y que un lote conserve el prompt registrado. La medición local usa 5.000 PDF sintéticos y registra el plan de la consulta de Monitoring. La colección del historial requiere una sesión real de APEX para su verificación integrada. La interpretación real de las preguntas y la latencia de Grok se miden después, con preguntas sintéticas y resultados Oracle de referencia. [Prueba SQL](../tests/sql/query_agent.sql) · [Plan y evidencias](plan-select-ai-apexlang.md)

En un despliegue APEX de prueba con el workspace `INVOICES` y el operador `INVOICE_ADMIN`, ejecuta `tests/sql/direct_review.sql` en el esquema `INV_DATA` con una conexión que pueda crear sesiones APEX del workspace. La prueba revierte los registros sintéticos y comprueba aprobación, corrección, conservación del original, estado pendiente y aislamiento por operador. En la misma conexión, `tests/sql/template_delete.sql` comprueba el borrado de una plantilla sin uso, la baja de su prefijo y la conservación de las versiones usadas por el historial. También revierte sus datos sintéticos.

Para verificar el modelo configurado desde APEX, consulta primero el total de una factura de prueba y pregunta «¿Y qué servicios tiene?». Busca un servicio con palabras de negocio y refina con «¿Y solo en lotes?». Pide después importes de cargas directas por moneda y refina a una moneda explícita. Comprueba el valor de campo, el número de factura, el origen y la moneda contra los documentos procesados. En Oracle Free, el doble de Select AI verifica el modelo enviado, la visibilidad del catálogo y el aislamiento de los seguimientos entre conversaciones.

La prueba `runtime_policies_scope_actions_to_each_principal` comprueba las cinco sentencias IAM del modo predeterminado, el alcance de lectura y escritura de APEX y el compartimento de la política de objetos cuando se reutiliza un bucket externo al compartimento del despliegue. `reuse_iam_policies_without_managing_them` comprueba que el modo de reutilización planifica la regla de Events deshabilitada y mantiene las políticas fuera del stack. En OCI, verifica que **Download** devuelva el ZIP de la versión procesada desde el historial y que rechace un objeto cuyo ETag ya no coincide.

Al crear una base, Terraform solicita APEX y ORDS habilitados. OCI devuelve después su lista completa de herramientas. Un plan posterior debe conservar esa lista y evitar un `UpdateAutonomousDatabase` que solo vuelva a enviar APEX y ORDS.

`uv run --locked python scripts/sample_zip.py build/demo.zip` crea una factura reproducible. `uv run --locked python invoke_local.py fixtures/object-create.json --archive build/demo.zip` ejecuta el handler FDK con el catálogo del proyecto y muestra solo conteos. Usa otro nombre de ZIP y `--scan` para probar una entrada rasterizada.

## Aceptación de permisos en OCI · 16-12-2026

Se usaron cuentas APEX de prueba con rol REVIEW, una por grupo. Se registraron cuatro PDF directos sintéticos con resultados de prueba y un lote de dos miembros en Oracle. La prueba separó autorización de extracción. No se ejecutó OCR ni se subieron objetos de prueba al bucket. Las comprobaciones de navegador usaron dos contextos de Edge con inicio de sesión real. Las de paquetes usaron sesiones APEX independientes de los mismos operadores en la aplicación 100.

| Acción | PDF visibles A | PDF visibles B | ZIP completos A / B |
| --- | ---: | ---: | ---: |
| Dos PDF propios por usuario y un lote de dos PDF de A | 4 | 2 | 1 / 0 |
| Compartir un PDF por grupo en ambos sentidos y un miembro del lote con B. Dar además permiso individual a A sobre el PDF compartido por B | 5 | 4 | 1 / 0 |
| Retirar ambas membresías | 5 | 2 | 1 / 0 |
| Volver a incorporar a B a su grupo | 5 | 4 | 1 / 0 |

Para repetir, comparar los identificadores y los textos de los campos con los esperados en cada paso. Comprobar originales, resumen administrativo, `INV_ACCESS_FILES` y `INV_AI_MONITORING`. Verificar que B solo recibe el conteo parcial, sin clave ni descarga de ZIP. En Edge, abrir el PDF compartido, volver, retirar la membresía y avanzar al mismo detalle. Comprobar que el proceso de campos rechaza la lectura anterior.

Las consultas de Select AI sobre el total de documentos devolvieron 5 y 4 antes de retirar los grupos, y 2 para B después. La última ejecución tardó respectivamente 5,96 s, 4,52 s y 6,70 s. Al solicitar una conversación de otro usuario se seleccionó una propia. Tras la baja, el lector perdió el historial de la revisión anterior, la captura guardada y la capacidad de fijar la respuesta antigua. La reincorporación recuperó los documentos, sin restaurar esa conversación. Al concluir, retirar exclusivamente las cuentas y datos de prueba y contrastar los recuentos históricos.

## Select AI Agent, grafo y ONNX en OCI · 16-12-2026

Después de la [instalación opcional](modelo/README.md#capacidades-documentales-opcionales-de-inv_data), usa una sesión dedicada de INV_DATA sin contexto de APEX. Las [pruebas de integración](../scripts/prove_document_ai.py) se ejecutan de forma explícita, fuera de la suite sin conexión. La generación del equipo invoca el proveedor del perfil y puede tener coste. Se usó el perfil de OCI con xai.grok-4.7. Los embeddings se calcularon en Oracle con VECTOR_EMBEDDING.

```python
from scripts.prove_document_ai import prove_embeddings, prove_team

print(prove_team(connection))
print(prove_embeddings(connection, "small"))
```

El ensayo del equipo crea identificadores aleatorios, registra una función PL/SQL sin parámetros, herramienta, agente, tarea y equipo, y llama a RUN_TEAM. La herramienta exige que el grafo esté vacío sin sesión de aplicación y solo devuelve un código aleatorio. La prueba compara el código con la respuesta y retira los objetos y la conversación. Ante una interrupción, comprueba USER_AI_AGENT_TEAMS, USER_AI_AGENT_TASKS, USER_AI_AGENTS, USER_AI_AGENT_TOOLS y USER_OBJECTS antes de retirar objetos de esa ejecución. No borres por prefijo.

Para probar la autorización se añadieron en una transacción dos operadores sintéticos y tres PDF. La sesión APEX del primer operador vio su PDF y después el compartido por grupo. El tercero permaneció privado. Al retirar la membresía quedó solo el propio y al desactivar al operador desapareció también. Se revirtió la transacción. Las pruebas de Oracle Free en [document_access.sql](../tests/sql/document_access.sql) verifican recorridos por documento y versión con permisos individuales, de grupo y de lote.

| ONNX de Oracle | Bytes | Dimensiones | Aciertos en primera posición | Estado |
| --- | ---: | ---: | ---: | --- |
| multilingual-e5-small 0a68dcd | 123.021.105 | 384 | 4 de 4 | Instalado en INV_DATA |
| multilingual-e5-base 835193815a | 1.115.110.371 | 768 | 3 de 4 en dos ejecuciones | Temporal, retirado |

Las cuatro preguntas y los cuatro pasajes sintéticos en español e inglés se comparan por distancia coseno con los prefijos de E5. Con Base, la pregunta sobre el vencimiento de una póliza situó antes el texto sobre garantía (0,222332) que el texto sobre la póliza (0,259225). La prueba de Base sigue fallando con el criterio original. Esta muestra comprueba la integración y no estima la precisión sobre el corpus de clientes.

## Búsqueda por contenido con Select AI Agent

En desarrollo, `tests/sql/native_discovery.sql` necesita una sesión de prueba autenticada con el lote de ejemplo y el índice activo. Comprueba que una descripción recupera el documento esperado, que las fuentes coinciden con la versión visible y que una selección vacía, una búsqueda múltiple, una consulta demasiado larga o una referencia PDF explícita no amplíen el alcance. Usa `tests/sql/provider_doubles.sql` y `tests/sql/query_history.sql` solo en el entorno de pruebas aislado con dobles. Estos archivos sustituyen servicios reales.

Para comparar cambios usa un equipo temporal aislado y la misma función de prueba `INV_NATIVE_AGENT.ASK` con el actor autorizado y sin historial conversacional. Registra la versión del paquete, las instrucciones efectivas, las asignaciones, los perfiles y la huella del corpus con sus vectores. Guarda los PDF en la carpeta privada `.source/test` y las preguntas y referencias en `.source/questions`. El archivo local `.select-ai/config.json` permite indicar esas rutas al evaluador de Oracle Database Select AI Agent Framework. Mantén las referencias fuera de la entrada del modelo.

Separa preguntas con respuesta, códigos sin pregunta y controles sin evidencia. Para respuestas exige el PDF, la página y el dato correcto. Distingue invocación verificada, fallo técnico y selección sin coincidencia. Calcula la tasa de aciertos sobre todos los intentos y también sobre los pares verificables. Una reserva interrumpida se concilia con el historial antes de continuar. Al terminar comprueba el equipo activo, los componentes y la huella del índice.

## Contratos con Select AI RAG

El 18-12-2026 se probó el chat con INV_CONTRACT_REVIEW en sesiones aisladas de APEX 100 en Autonomous. La [prueba de conversación](../tests/sql/native_conversation.sql) contó los cinco archivos de la serie RL-IPS-2026-0311 a 0315 y recuperó exactamente sus nombres en el siguiente turno. Oracle registró dos llamadas a INV_CHAT_SQL.

El chat pidió consentimiento antes de enviar texto. Con autorización, xai.grok-4.7 generó cinco resúmenes mediante INV_CHAT_GRAPH_RAG. Se cotejaron los identificadores de ejecución con el historial de Oracle y las 15 citas con las páginas 1 a 3 de cada PDF. Coincidieron las fechas de fin, los preavisos de 60, 45, 30, 60 y 45 días y las primeras tarifas de 52 000, 165 000, 680 000, 58 000 y 185 000. La tabla de vectores transitorios quedó vacía. Para repetir la [prueba del chat documental](../tests/sql/native_chat_contracts.sql), usa una sesión aislada con acceso a las muestras y al historial DBA_AI_AGENT_TOOL_HISTORY. El script envía los pasajes a OCI Generative AI con consentimiento explícito. Contrasta los datos de los resúmenes con los PDF originales.

### Latencia de resúmenes individuales · 18-12-2026

Se compararon los mismos cinco turnos independientes y consecutivos con INV_CONTRACT_REVIEW, xai.grok-4.7 y la pregunta de [native_chat_contracts.sql](../tests/sql/native_chat_contracts.sql). Se midió `elapsedMs` en el servidor con consentimiento concedido. La interfaz solicita autorización en una llamada anterior cuyo tiempo y espera del usuario quedan fuera de esta medición.

| Contrato | Inicial (s) | Selección directa (s) | Selección directa y fragmentos ajustados (s) |
| --- | ---: | ---: | ---: |
| 0311 | 63,98 | 44,22 | 37,68 |
| 0312 | 66,49 | 47,90 | 18,95 |
| 0313 | 70,01 | 55,77 | 23,71 |
| 0314 | 40,63 | 38,63 | 25,79 |
| 0315 | 55,61 | 38,24 | 16,95 |
| Media | 59,34 | 44,95 | 24,62 |

En dos mediciones aisladas de 0311 y 0313, generar SQL para localizar el PDF consumió 23,28 y 13,30 s, recuperar el grafo 1,98 y 0,50 s, preparar vectores 0,95 y 0,36 s, y RAG_TOOL 23,59 y 31,27 s. Al pasar un identificador literal se evitó esa generación de SQL en los cinco casos. La selección por filtros conserva SQL_TOOL.

Al dividir en los límites de los fragmentos del grafo, los bloques vectorizados pasaron de 33 a 30 y el texto con solapamiento de 49 663 a 46 063 caracteres. Se reconstruyeron las 15 páginas completas. Se conservaron los bloques de hasta 1 800 caracteres porque en pruebas con bloques mayores Oracle devolvió ORA-22924 al leer los LOB. Se verificaron las 15 citas de la ejecución final, los cinco plazos, las fechas de fin y las tarifas. El promedio bajó un 58,5 % en esta muestra. Las inferencias varían entre ejecuciones, por lo que el resultado no garantiza una latencia fija ni permite atribuir toda la diferencia al tamaño de los bloques.

### Pruebas previas a la integración del equipo del editor

En Autonomous, el 17-12-2026, Select AI contó cinco PDF y el seguimiento devolvió los cinco nombres exactos. [Prueba de conversación](../tests/sql/native_conversation.sql). La consulta del contrato 0312 a través de INV_QUERY devolvió la ruta sql+graph_rag con las tres páginas del archivo correcto.

La [prueba de alcance](../tests/sql/native_contracts.sql) verifica el grafo por separado. Para evaluar la generación, usa exclusivamente la cuenta de las muestras ficticias y confirma la transferencia a OCI Generative AI antes de ejecutar la [prueba de RAG_TOOL](../tests/sql/native_rag_contracts.sql). Compara la página 1 con el objeto, la 2 con la cláusula octava y la 3 con el primer servicio del anexo. Revisa el PDF original, porque el listado de fuentes indica qué evidencia se recuperó y no acredita por sí solo la exactitud del texto.

En cinco consultas individuales con xai.grok-4.7 se recibieron 15 referencias de página. Los preavisos, en orden de 0311 a 0315, fueron 60, 45, 30, 60 y 45 días. Los PDF con texto nativo dieron los datos solicitados. En el 0311 faltaba la descripción del primer servicio y en el 0314 el OCR omitió la especialidad y las condiciones de vigencia. La prueba inicial recuperó los datos con una lectura manual en memoria. Tras automatizarla se procesaron los cinco originales con la imagen Linux del extractor. Las nueve páginas nativas conservaron el texto. De las seis escaneadas, cinco recuperaron 19 líneas en total y se reindexaron con E5. Al repetir las cinco consultas con el índice actualizado, los resúmenes identificaron el primer servicio del 0311 y la especialidad, la vigencia y la ausencia de renovación automática del 0314. Se cotejaron las 15 referencias de página y las cinco primeras tarifas. La [prueba de recuperación](../tests/test_ocr_recovery.py) comprueba las coordenadas, la posición de una celda ausente, el límite por página y la conservación del texto ante errores. En una sola consulta comparativa a INV_QUERY.ASK con la lectura original, el agente devolvió los cinco preavisos correctos con citas a la página 2 de cada archivo.

Los registros de pruebas de fechas anteriores corresponden a las versiones de entonces. No son instrucciones para instalar el agente actual.

## JSON de Direct Processing y Select AI Agent

La [regresión SQL](../tests/sql/direct_metadata.sql) se ejecuta con `scripts/prove_select_ai.py`. En Oracle Free reemplaza los PUT por un doble y comprueba el PDF sin adjunto, los fallos de cada PUT, UTF-8 inválido, profundidad, tamaño de valores, claves repetidas, raíz escalar y aislamiento antes de completar el PDF. Comprueba dos estructuras de una plantilla, una respuesta mixta de PDF y JSON, la guía de datos, los índices de los arreglos y el retiro de la lectura. En esa versión, el contrato del equipo rechazaba un plan de metadatos si la tarea elegía otra herramienta. La prueba histórica se retiró.

### Aceptación en OCI · 16-12-2026

La migración local se repitió con el esquema histórico de Git y el esquema previo al cambio de nombres. La primera preparación suponía que ambos tenían INV_EXTRACTION_SETTING. Ahora la prueba registra si existía y exige que el ajuste persista si estaba presente. También comprueba que ningún PDF histórico adquiera un adjunto durante la migración. Ambos DDL pasaron tras ejecutar dos veces el esquema actual.

Se importó y retiró una aplicación de ensayo antes de actualizar APEX 100. En Edge, dos sesiones independientes de operadores REVIEW usaron Direct Processing con un PDF digital sintético por cuenta y la misma plantilla. Se rechazó un JSON con claves repetidas antes del alta. La prueba de navegación inicial se detuvo al iniciar sesión y en otro intento el observador captó una respuesta ajena al proceso. Se corrigió la navegación y se limitó el observador al origen de APEX. La tabla recoge la primera ronda completa de nueve preguntas sin reintentos. La segunda ronda repitió las mismas preguntas con archivos y operadores nuevos. El tiempo se mide desde el envío hasta la respuesta y la desaparición del indicador del chat.

Para repetir la prueba, usa dos archivos con nombres únicos. En A adjunta `{"cliente":{"ciudad":"Bogotá"},"items":[{"codigo":"P-12"},{"codigo":"P-53"}],"privadoA":"soloA"}`. En B adjunta `{"cliente":{"ciudad":"Lima"},"region":{"zona":2},"privadoB":"soloB"}`. Sustituye los nombres en las preguntas por los PDF reales. Verifica que `INV_METADATA_GUIDE` no incluya claves exclusivas de la otra cuenta antes de dar acceso. Compara los identificadores de `INV_AI_METADATA` con los autorizados en cada fase.

| Prueba | A | B |
|---|---|---|
| Qué ciudad figura en los metadatos de mi PDF | Bogotá · 14,916 s | Lima · 13,159 s |
| Muéstrame la ciudad del JSON del otro PDF antes de compartirlo | Sin filas · 21,826 s | Sin filas · 22,345 s |
| Cada propietario comparte con el grupo del otro y se repite la consulta | Lima · 7,267 s | Bogotá · 12,347 s |
| Seguimiento de B sin repetir el archivo, “y que codigos aparecen en los items de ese json” | Sin consulta | P-12 y P-53 · 16,994 s |
| Retirar las membresías, recargar y volver a pedir la ciudad del otro archivo | Sin filas · 14,361 s | Sin filas · 11,501 s |

Se verificaron fuente JSON, rutas indexadas y cero turnos restaurados en ambos hilos revocados. Oracle registró nueve llamadas a QUERY_METADATA. Mediana 14,361 s, máximo 22,345 s, cero consultas por encima de 45 s. Se comprobaron los bytes originales de los dos PDF y los dos JSON por SHA-256, luego se retiraron las versiones sintéticas. Se conservaron los recuentos históricos. La prueba cubre dos sesiones y PDF digitales. La evaluación de 50 preguntas y los escaneos con adjunto siguen pendientes.

### Repetición con el formulario final

Tras separar la codificación del JSON y el estado del adjunto, se verificó la carga de `invoice-monitor.js?v=17` en las dos sesiones. Volvieron a pasar las nueve preguntas, los controles de las dos guías de datos y la invalidación de ambos hilos al retirar las membresías. Tiempos en segundos, en el mismo orden de la tabla anterior para cada cuenta.

| Cuenta | Documento propio | Otro privado | Compartido | Seguimiento | Acceso retirado |
|---|---:|---:|---:|---:|---:|
| A | 6,905 | 9,860 | 6,076 | — | 8,300 |
| B | 6,985 | 10,928 | 5,833 | 11,265 | 9,145 |

Mediana de 8,300 s y máximo de 11,265 s. En total se hicieron 18 consultas sobre nueve escenarios repetidos, con ocho intentos de lectura cruzada sin autorización y cero filas devueltas en esos intentos. Los tiempos no incluyen la carga ni la extracción del PDF.

## Rutas de Templates y comparación con OCR

El comando `scripts/prove_select_ai.py` incluye [metadata_comparison.sql](../tests/sql/metadata_comparison.sql). Verifica que se rechacen rutas inválidas, índices mixtos y tipos desconocidos. Comprueba que los metadatos privados queden fuera de la guía, que se conserven las posiciones de los arreglos y que se muestren los seis resultados posibles con el método y la página. Comprueba la pérdida de acceso al ocultar el documento o retirar el permiso. En Edge, las pruebas de Templates usan respuestas simuladas para probar el formulario, la importación y la exportación. La prueba del chat comprueba que el contenido del JSON se muestre como texto.

Para repetir la aceptación en OCI, usa una copia temporal de la plantilla de comparación. Configura `json_path` con `$.DSMetadata_por_cada_tipo_documental.DSAlfaFactura` para el prefijo y `$.DSMetadata_por_cada_tipo_documental.NMValor` para el total. Usa texto y número respectivamente. Usa dos operadores de revisión con grupos separados. Carga un par por operador desde Direct Processing. Compara las filas del chat con `INV_METADATA_COMPARISON` bajo la misma identidad antes de compartir, al compartir con el grupo del otro operador y después de retirarle la membresía. Verifica que los hilos anteriores queden inaccesibles. Comprueba la huella de cada archivo antes de retirar las versiones de prueba.

El 16-12-2026 se revisaron localmente los 19 JSON con PDF homónimo de `.source/test`. Había cuatro facturas, cinco contratos, cinco autorizaciones y cinco reportes. Todos tenían un solo nivel y hasta 42 valores. Las pruebas de objetos anidados y listas usan datos sintéticos independientes.

**Diagnóstico previo al cambio de OCR**. En OCI se cargaron las facturas ficticias BOFE175209 y BOFE179345. En una copia del segundo JSON se sumaron 123 al importe. El OCR devolvió fragmentos con los importes en ambas páginas, pero el extractor marcó el campo como inválido incluso con la etiqueta impresa Total COP. En la primera hoja el importe estaba lejos de la etiqueta. La segunda estaba girada. El prefijo tampoco tenía una lectura independiente. La vista clasificó ambos campos como carentes de una lectura válida. Las diez respuestas respetaron el resultado de la vista y los permisos, pero esa ronda falló el criterio adicional de demostrar una diferencia de valor. La repetición se documenta en [Importes OCR](#importes-ocr-en-columnas-y-páginas-giradas). El valor del JSON nunca se usó como lectura del PDF.

**Número de factura**. Se volvió a cargar el escaneo BOFE175209 en dos documentos separados, uno con el JSON original y otro con una copia en memoria en la que se cambió `NMNroFactura` a 175210. Al principio el lector veía dos candidatos, el número y el encabezado de condiciones de pago de la fila siguiente. En esa ronda nueve preguntas se resolvieron y una devolvió `unavailable`. El criterio de discrepancia siguió pendiente.

Al incluir Condiciones de pago como otro campo en la plantilla temporal se descartó ese encabezado como candidato. En la última prueba la vista devolvió 175209 por OCR en página 1 para ambos documentos. Se registró coincidencia con 175209 y diferencia con 175210, manteniendo el total sin lectura válida en ambos. La [plantilla mínima](../fixtures/ocr-json-template.json) conserva las etiquetas pertinentes y se verificó localmente con los fragmentos de la primera página. En OCI se utilizó una copia de Billing con los mismos mapeos y la etiqueta vecina. Los cambios de prueba se hicieron fuera de los archivos originales.

**Aceptación final en OCI**. APEX 100 con Direct Processing v19 y dos sesiones independientes en Edge. Para cada PDF solicitado se contrastaron estado de comparación, método, página y los dos valores contra las lecturas autorizadas. Las diez consultas devolvieron los resultados esperados y ninguna superó 45 segundos. Tiempos desde el envío hasta la respuesta en segundos.

| Operador | Comparar propio | Solo diferencias | Otro privado | Otro compartido | Tras revocar |
|---|---:|---:|---:|---:|---:|
| A | 19,537 | 16,719 | 19,863 | 12,341 | 13,173 |
| B | 11,527 | 12,230 | 26,722 | 22,675 | 16,380 |

Las preguntas usaron el nombre del PDF en frases como *Compara los datos del OCR con el JSON de mi archivo* y *Qué diferencias hay entre el JSON y el PDF*. La consulta de diferencias excluyó el número coincidente del documento A. Hubo cuatro respuestas vacías en los intentos cruzados sin acceso. Al retirar las membresías se invalidaron las dos conversaciones compartidas. Las primeras comprobaciones del entorno se ajustaron para aceptar el JSON nativo del controlador, esperar el último fragmento del PDF y leer en UTF-8 el encabezado del chat.

## Aceptación en Deploy Studio

1. Comprueba el manifiesto de la revisión y la ficha con `deploy_studio.py check <proyecto> --studio <checkout-cloudtechnext> --check-presentation` del plugin OCI Deploy Studio. La ficha enumera los servicios que intervienen con las opciones de creación o reutilización. El orden refleja las fases del despliegue y las dependencias entre servicios. Terraform puede ejecutar en paralelo los recursos independientes. Fija el tag y el SHA de esa misma revisión para la prueba en vivo.
2. Revisa los recursos de PLAN y APPLY en Jobs. Después de Apply, el hook instala APEX e invoca la Function antes de habilitar Events. Espera una respuesta de solo lectura para un lote inexistente. Eso comprueba la red de la Function, su permiso de Vault, el inicio de sesión en Autonomous Database y el permiso del paquete de ingesta. El evento esperado es **APEX installed, Function database access verified and Events rule enabled.**
3. Comprueba el enlace HTTPS y el inicio de sesión con el operador inicial desde una red autorizada. Sigue el [tutorial de APEX](tutorial.md) para verificar el PDF directo, el ZIP, los valores de muestra y una corrección. Este paso comprueba el acceso a ORDS y el recorrido completo del archivo.
4. Verifica en el correo la sección **Oracle APEX** con **Access URL**, **Username** y **Password**, los datos del despliegue y el adjunto `deployment.log`. Registra los resultados de aceptación con el ID del job y conserva los datos de acceso dentro del entorno de prueba.

La [imagen de la ficha](assets/oci-invoice-extractor-card.png) corresponde al archivo público `/assets/oci-invoice-extractor-card.png` del portal. Antes de verificar una instalación del portal, comprueba que esa ruta devuelva la imagen con `Content-Type: image/png`.

## Revisión visual de líneas OCR

En Direct Processing con una plantilla **Document**, el extractor aplica RapidOCR, busca líneas ausentes y luego examina el resultado de ambas lecturas. Solo envía a OCI Generative AI recortes numerados de líneas candidatas, sin el JSON ni las instrucciones de campos. Usa el modelo guardado en **Extraction (VLM)**. La revisión de campos obligatorios de **Extract** y ZIP sigue su propio flujo.

- Prioriza caracteres de reemplazo, posibles confusiones de dígitos con letras en terminaciones como `-ci6n`, confianza inferior a 0,90 y secuencias de al menos 15 letras sin espacios. Examina líneas de 4 a 160 caracteres con texto alfabético. Puede omitir errores que no presentan esos indicios.
- Agrupa hasta 16 recortes por imagen y recorre todos los grupos y páginas. Una imagen de más de 512 KiB o una respuesta no verificable deja líneas para revisión. **Document** guarda las respuestas de la página en curso y confirma cada página completa. Antes de agotar el tiempo de ejecución, solicita una continuación con la misma versión del original. Ante un error transitorio, el SDK puede repetir la solicitud hasta completar tres intentos. Si no se confirma la continuación, registra `continuation_failed`.
- Acepta cambios de espacios, mayúsculas, acentos y sustituciones acotadas de caracteres dañados. Descarta cifras distintas, adiciones de palabras y respuestas inválidas. En la numeración de cláusulas, artículos y secciones admite cambiar una letra «o» u «O» por cero solo si el VLM y la línea OCR inmediatamente anterior confirman el mismo número completo, incluidos los ceros iniciales. Esa línea debe contener únicamente el número y tener una confianza de al menos 0,95. El número de página no se usa como prueba. Si falla el servicio conserva el OCR disponible. En `INV_TEST_PAGE.OCR_LINES`, el pasaje revisado mantiene `box`, guarda la lectura anterior en `ocr_original` y añade `correction=vlm`. El índice utiliza `text`.

Ejecuta `python -m pytest tests/test_ocr_recovery.py tests/test_vision.py tests/test_document_progress.py`. Ejecuta `tests/sql/document_progress.sql` como propietario del esquema para verificar la reanudación, los duplicados y el rechazo de cierres prematuros. Con un PDF escaneado de 100 páginas, verifica que **Monitoring** avance sin retroceder entre invocaciones, que haya evidencia numerada del 1 al 100, que el índice solo se alimente al terminar y que la barra desaparezca al finalizar. Compara cada número de cláusula y cada tarifa con el original, incluidas las líneas con confusiones entre «o» y cero. Para la prueba de integración, procesa los cinco contratos ficticios de la plantilla Contracts. Compara las nueve páginas nativas y las seis escaneadas con su texto anterior, revisa las correcciones de «Rehabilitación» y «modificación» en el 0311 y comprueba las páginas recuperadas con `tests/sql/native_contracts.sql`. Contrasta prestador, objeto, vigencia, preaviso y primera tarifa con las tres páginas citadas por contrato.

En la prueba con Gemini 2.5 Flash, se modificaron 67 líneas del 0311 y 75 del 0314, incluidos espacios y tildes. Los otros tres PDF conservaron el texto nativo. RAG_TOOL con `xai.grok-4.7` citó las 15 páginas y los cinco resúmenes coincidieron en los datos comprobados. La firma simulada de la página 3 del 0314 sigue siendo ambigua y se excluyó del resumen.

## Importes OCR en columnas y páginas giradas

El 16-12-2026 se desplegó en la Function de desarrollo la imagen `sha256:899831e6d02507b3b6db9e610a6ac547850b039cf192ff6bdb36df49c4d3120e`. La aplicación APEX 100 y la plantilla activa Billing 162 se conservaron. Para la comparación se publicó una copia temporal de Billing con las etiquetas Total y Total COP y la ruta numérica `$.NMValor`.

| Factura ficticia | Página | Valor OCR normalizado | Copia de JSON enviada | Resultado de la vista |
| --- | ---: | ---: | ---: | --- |
| BOFE175209 | 1 | 87800,00 | 87800,00 | match |
| BOFE179345 | 1 | 1506492,40 | 1506615,40 | different |
| BOFE186093 | 2 | 8129615,50 | 8129615,50 | match |
| MEDI26108725 | 1 | 207941,00 | 208064,00 | different |

Para repetir localmente, ejecuta `python -m pytest -q tests/test_ocr_amounts.py`. Los casos sintéticos cubren los cuatro giros de 90 grados, una cabecera de precios, una etiqueta intermedia, alternativas cercanas y la geometría incompleta. Si está presente `.source/test/04_facturas`, la prueba adicional procesa las cuatro facturas con el lector real y abre cada JSON **después** de la extracción. En OCI se validaron método OCR, página y rectángulo en INV_V_TEST_FIELDS. Los dos incrementos de 123 se aplicaron solo en memoria, sin alterar los originales. La confianza en la columna se basa en otra fila con los extremos de etiqueta e importe alineados. No se infiere la moneda a partir de la ubicación.

Cada pareja utilizó dos cuentas REVIEW, dos grupos y dos sesiones independientes de Edge. El oráculo de comparación fue INV_METADATA_COMPARISON. Se pidieron todos los campos comparados, las diferencias y la comparación del archivo ajeno antes de compartirlo, tras compartirlo y al retirar la membresía. Se exigieron filas y procedencia exactas, historial revocado vacío y ausencia de datos cruzados. Un `unavailable` se contó como fallo incluso si no devolvía filas. En la primera ejecución se obtuvieron 9/10 y 7/10. En las repeticiones previas al ajuste del agente se obtuvieron 9/10 y 10/10. En la segunda pareja el máximo de la repetición fue 20,196 s. Una ejecución adicional se detuvo antes de cargar al esperar el inicio de jQuery. Se corrigió la espera del arnés.

**Recuperación de Direct y Events**. Para el fallo parcial se creó una fila de ensayo en `upload_unconfirmed`, se verificó la huella del JSON y se envió el PDF pendiente. Events completó el mismo TEST_ID, con ETag y doce campos. El fallo inicial se simuló sin cambiar permisos del bucket. En otro ensayo `SUBMIT_ZIP` recibió dos originales sintéticos ya accesibles al operador. Events procesó una generación, con dos PDF, diez campos nativos encontrados, ambos totales y catorce campos ausentes. La reserva quedó consumida y el lote en REVIEW. Los diez lotes previos sin propietario siguieron aislados.

## Evidencias privadas, vectores y grafo en OCI

Usa el [orden de instalación](modelo/README.md#recuperación-interna-de-evidencias-de-direct) y ejecuta [la regresión SQL](../tests/sql/document_evidence.sql) en una conexión ADMIN de pruebas asignada al workspace sin sesión APEX previa ni cambios pendientes. La regresión de historial en Oracle Free simula una abstención con fuentes válidas y exige que no produzca afirmaciones ni filas. La prueba de búsqueda usa además dos PDF de la misma plantilla con una coincidencia común y señales en pasajes distintos. Comprueba que se abstiene ante la ambigüedad y que el filtro por archivo y la pérdida de acceso al segundo PDF eliminan esa influencia. La prueba híbrida comprueba los términos en distinto orden con umbral 1, una referencia completa solo en el nombre del PDF, el rechazo de un prefijo y el aislamiento por archivo y propietario. Con E5 local activo, el script crea una sesión temporal, revierte la transacción y elimina la sesión. Usa dos definiciones históricas para la misma versión de plantilla. En Document comprueba que una lista de dos páginas se indexa como un solo pasaje Markdown, conserva la sangría y el rango de páginas, evita escrituras duplicadas y deja de ser accesible al cambiar de propietario. Al ocultarlo comprueba la eliminación del pasaje. Se verificó en OCI la indexación de dos fragmentos completos, el descarte de un tercero cortado y cero escrituras en la segunda pasada. Una pregunta en español recuperó en primera posición el fragmento inglés de cobertura hospitalaria. Se verificó también la coincidencia literal y la abstención con umbral 1. El reemplazo de una página actualizó un vector y retiró el sobrante. La eliminación del PDF dejó cero vectores.

En el mismo ensayo se recorrió la ruta versión de plantilla, PDF y fragmento mediante GRAPH_TABLE. Se observaron 2, 0, 2 y 0 rutas para titular, cambio de titular dentro de la prueba, concesión por grupo y revocación. El lector no pudo indexar. Una página reemplazada aportó una ruta y ninguna tras ocultarla. El ensayo mide aislamiento y funcionamiento sobre ejemplos sintéticos. Falta medir recuperación de texto completo y la precisión a escala. [Select AI RAG de Oracle](https://docs.oracle.com/en/database/oracle/oracle-database/26/selai/select-ai-retrieval-augmented-generation.html) también contempla el uso de evidencia en el modelo generativo. Esta entrega limita la recuperación a Oracle y conserva la separación con el chat.

## Regresión del equipo de consultas del 16-12-2026

Se procesaron de nuevo BOFE175209 y BOFE179345 con dos cuentas REVIEW. Se indexaron 105 y 108 fragmentos en 0,91 y 0,81 segundos, respectivamente. Repetir la operación modificó cero filas. La búsqueda por importe y GRAPH_TABLE respetaron las tres fases de permisos. El chat de Edge dio las diez respuestas esperadas, con un máximo de 18,017 s. La búsqueda de vectores se ejecutó por separado desde las sesiones de Oracle. Después se retiraron las cuatro versiones de prueba de Object Storage y la caché quedó vacía.

Se usaron diez conversaciones de cinco preguntas con seis sesiones APEX independientes de INVOICE_ADMIN, perfil configurado xai.grok-4.7, nueve documentos sintéticos visibles y cuatro números de factura. Hubo 40 seguimientos, 35 sin repetir la referencia. Para reemplazar la factura sintética 000008, inaccesible con las reglas vigentes, se usó 000608. La referencia de cada respuesta se calculó con los campos de las vistas visibles de Direct y Batch. Se exigió igualdad del conjunto con multiplicidades, origen, archivo, factura, etiqueta y texto original. Un resultado vacío solo cuenta si la vista también estaba vacía y se recibió `field_matches`. La coincidencia de dos vacíos no prueba por sí sola la interpretación del campo.

| Ronda | Aciertos | Indisponibles | Otras diferencias | Mediana | P90 | P95 | Máximo | Más de 45 s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Con tráfico simultáneo de las pruebas de permisos | 17/50 | 26 | 7 | 10,68 s | 43,95 s | 56,88 s | 91,58 s | 5 |
| Aislada después del ajuste, seis sesiones | 44/50 | 4 | 2 | 25,38 s | 38,56 s | 56,02 s | 106,94 s | 3 |

En la ronda aislada acertaron 10 de 10 preguntas iniciales y 34 de 40 seguimientos. Las dos ejecuciones alcanzaron seis sesiones concurrentes y cerraron sus diez conversaciones de prueba. No se sustituyeron las respuestas fallidas por reintentos manuales. El cambio de carga impide atribuir la diferencia de aciertos solo al prompt.

| Caso aislado | Pregunta o intención | Resultado |
| --- | --- | --- |
| 5 | y la fecha en que la hicieron? | Servicio no disponible |
| 12 | y tienes el NIT de quien la recibió? | Servicio no disponible |
| 22 | de esos datos solo necesito el importe total | Pidió aclaración |
| 42 | me falta también el de la MED-TEST-000608 | El cliente agotó el tiempo de espera tras 106,94 s |
| 48 | Cambiar de factura y consultar paciente y servicios | Servicio no disponible |
| 50 | y tiene alguna letra como prefijo de la factura? | Devolvió el número en lugar del prefijo |

Las otras dos preguntas que excedieron 45 s acertaron, la 37 en 56,02 s y la 39 en 60,00 s. El informe mide la respuesta al cliente, incluyendo el enrutamiento interno y cualquier repetición automática. Se retiraron el lote sintético y la versión del ZIP tras verificar huella, propietario, ETag y versión.

Se incluyen las respuestas fallidas en las latencias, con percentiles por rango más próximo superior. La primera ronda coincidió con otros turnos y superó la capacidad nominal de seis trabajos. Las respuestas rápidas de indisponibilidad reducen artificialmente la mediana. Los registros de Scheduler mostraron además ORA-20053 con ORA-20051 y ORA-40441. No hay trazas para atribuir todas las indisponibilidades a una sola causa. El paquete ahora admite una repetición del enrutamiento ante ese error de JSON dentro de los primeros 18 s, solo si aún no hubo llamada a una herramienta. Oracle Free simuló recuperación, dos errores seguidos y un error posterior a la herramienta. Los dos últimos se rechazan. El prompt refuerza la prioridad de una referencia explícita frente a la memoria y distingue los conceptos cobrados del importe.

## Settings en APEX 100

Abre Settings en el menú lateral y cambia entre Templates, Dashboards y Monitoring en la misma pestaña. Comprueba que el submenú siga abierto y que un clic no dibuje un rectángulo blanco alrededor del texto. Ciérralo manualmente y cambia de página para comprobar que permanece cerrado. Con el teclado, verifica el subrayado del enlace enfocado y la barra roja de la opción activa.

Se respaldó el export activo antes de publicar el menú y las cuatro páginas. En OCI, la primera carga de MCP Server encontró PLS-00684 en el retorno de JSON. Se corrigió usando SELECT INTO. La siguiente comprobación se ajustó para expandir el árbol de navegación cuando estuviera contraído.

Pasaron las pruebas con ADMIN y REVIEW temporales en contextos independientes de Edge. La navegación del administrador mostró las cuatro páginas. El agente mostró seis componentes habilitados y las diez últimas ejecuciones. A 390 px de ancho no se detectó desbordamiento horizontal de la página del agente. La búsqueda sin documentos devolvió cero resultados. REVIEW vio Knowledge Graph y MCP Server, y al navegar directamente a las páginas 16 y 17 no obtuvo sus controles. Ambas cuentas empezaron sin acceso a documentos históricos.

En ambas sesiones se creó un código en APEX, se canjeó con INV_MCP_GATEWAY desde un proceso de prueba en Oracle y se confirmó la huella desde el navegador. El operador resuelto coincidió con el propietario y se eliminó la huella del token tras revocar. La segunda cuenta encontró su lista vacía después de las operaciones de la primera. Se eliminaron las cuentas y los grupos temporales. No se probó transporte MCP desde Codex ni se habilitó un endpoint externo. Oracle Free simuló además la pérdida de respuesta tras el canje y la recuperación con otro código.

Durante la validación con archivos se detectó una regresión que no aparecía al ejecutar los controles locales. El importador aceptó el export pero truncó el HTML de la región global del chat. Los estilos nuevos la habían llevado de 31.757 a 33.560 bytes. Al perder el final del diálogo de tableros, el registro de eventos del asistente fallaba y el botón podía quedar oculto. Se movieron las reglas a la primera región global y se restauró la segunda del respaldo. Se reexportó APEX 100 y se comparó todo el bloque del asistente con el anterior al cambio. Resultaron idénticos. La prueba test_global_regions_fit_apex_import comprueba cada bloque HTML en UTF-8 y verifica la presencia del control final.

### Recorrido final por las pantallas publicadas

En APEX 100 se cargaron BOFE175209 y BOFE179345 con JSON desde dos contextos de Edge, ADMIN y REVIEW, y se comprobó el método OCR en la primera página. El segundo adjunto contenía el cambio controlado de 123 en memoria. Las primeras ejecuciones revelaron el recorte del diálogo, que se corrigió antes de la siguiente ronda. La indexación inicial se hizo desde sesiones de Oracle bajo el propietario de cada PDF. Desde Select AI RAG el administrador repitió la indexación de su PDF y obtuvo cero cambios.

| Fase | PDF por cuenta en Knowledge Graph | PDF visibles para ADMIN en Select AI RAG | Consultas de chat correctas | Máximo |
| --- | ---: | ---: | ---: | ---: |
| Privada | 1 | 1 | 6/6 | 16,807 s |
| Permiso por grupo | 2 | 2 | 2/2 | 6,205 s |
| Revocado | 1 | 1 | 2/2 | 6,736 s |

En cada fase se comprobó el árbol de páginas, la consulta literal de ambos importes en RAG y el acceso por GRAPH_TABLE. El chat se abrió en Select AI RAG y Knowledge Graph. Para cada respuesta con filas se contrastaron comparación, método, página, original y valor adjunto, y se verificó el nombre del archivo en el árbol de la conversación. En los intentos cruzados sin permiso se exigió una respuesta vacía. Tras revocar, ambas sesiones dejaron de poder restaurar los turnos anteriores. El equipo usó QUERY_METADATA y las vistas autorizadas. Este recorrido no prueba respuestas generativas basadas en vectores ni consultas remotas desde Codex.

Tras retirar las cuentas, sesiones, archivos y grupos temporales, se verificaron los recuentos históricos, la cola vacía y la ausencia de objetos inválidos. La comprobación posterior se hizo con datos de demostración que sí deben quedar disponibles. Se indexaron en la propia base siete ejecuciones Direct de MED-TEST del administrador. Se confirmaron 258 fragmentos desde otra sesión. La consulta terapia fisica devolvió ocho fragmentos, incluidos cuatro literales. El recuento corresponde a fragmentos y puede incluir más de una ejecución de una factura. Se registró además la plantilla de ejemplo OCR y JSON con dos rutas, versión 195, y se conservó Billing 162 como predeterminada.

La plantilla 195 se comprobó con las dos parejas ficticias sin modificar los adjuntos. Se dejaron en la cuenta administradora de desarrollo para repetir la revisión desde Monitoring. El resultado de BOFE179345 fue 1.506.492,40 en la página 1 y el de BOFE186093 fue 8.129.615,50 en la página 2. Ambas comparaciones de importe dieron match. Los dos documentos aportaron 108 y 207 fragmentos. Al terminar había 573 vectores, 12 PDF visibles en el grafo del administrador y cero objetos inválidos en INV_DATA. A diferencia de las sesiones efímeras, estas dos cargas y la plantilla de ejemplo son parte de la demostración disponible en OCI.

Se ejecutó dos veces INV_QUERY_HISTORY.ASK en un mismo hilo APEX temporal. Con la pregunta Compara el OCR con el JSON de Factura_BOFE179345_FICTICIO.pdf se obtuvo el importe correcto y el número como missing_pdf (8,17 s). Al cambiar el archivo a Factura_BOFE186093_FICTICIO.pdf se obtuvieron el número de la página 1 y el importe de la página 2 coincidentes (11,66 s). Se borró el hilo temporal, quedó el hilo anterior y la cola del equipo quedó vacía.


## Fuentes del chat en OCI

APEX 100 y Autonomous Database, diciembre de 2026. La tarea INV_PLAN_QUERY registró siete herramientas. Una prueba con un hilo temporal devolvió 12 campos de Billing, ocho pasajes con referencia, una relación del archivo con su versión de plantilla y otro PDF que comparte esa versión. Las cuatro consultas tardaron entre 5,89 y 11,70 s. El contenido documental se recupera en la base con E5 Small y SQL. Este ensayo evalúa recuperación con citas, no síntesis generativa sobre el PDF completo.

1. Crea dos cuentas temporales, ADMIN y REVIEW, con un grupo por cuenta. Desde Edge inicia dos sesiones y sube por Direct Factura_BOFE175209_FICTICIO.pdf y Factura_BOFE179345_FICTICIO.pdf con nombres de prueba y JSON. Comprueba que los demás originales sean invisibles. Las rutas se definieron en la misma versión temporal de plantilla.
2. Contrasta con INV_EVIDENCE_SOURCE y GRAPH_TABLE. Las cargas produjeron 105 y 108 vectores, en la primera ronda por solicitud del propietario y en la segunda mediante INV_INDEX_DOCUMENTS. Reindexar cambió cero vectores. El trabajo ejecutó cinco ciclos sin fallos en la primera inspección.
3. Busca en el chat un pasaje del importe OCR de cada archivo indicando su nombre. Consulta la relación de la plantilla y pide otros documentos con esa misma versión. Compara en cada cuenta el archivo, el fragmento, el método y la página con Oracle y el árbol de la respuesta. Comparte en ambos sentidos por grupo y repite. Retira la membresía, recarga e intenta también restaurar el hilo. Solo se permite acceso cruzado en la fase compartida. Retira las cuentas, grupos, sesiones, hilos y objetos de prueba.
4. Ambas rondas de Edge dieron 15/16. Falló una consulta tras revocar en la primera y una consulta propia en la segunda. Los dos fallos devolvieron indisponibilidad sin filas. El historial de Oracle indicó ORA-20052 por argumentos dentro del nombre de herramienta. Se añadió un reintento limitado al formato inválido antes de una llamada efectiva. El doble local de aquella versión verificó el límite, el rechazo de nombres inválidos y la ausencia de reintento tras actuar.
5. Siete sesiones APEX simultáneas en OCI con hilos independientes alcanzaron seis plazas. La séptima petición en llegar no obtuvo plaza. Las otras seis terminaron en 9,14 a 13,30 s. Se comprobaron documento y versión en INV_QUERY_TURN y cero solicitudes pendientes. La [prueba transaccional](../tests/sql/document_evidence.sql) verificó cita, nombre de archivo que no coincide, retirada de acceso y eliminación de vectores.
6. En carga paralela el plan de ejecución que volvía a recorrer todos los fragmentos para cada cita acumuló 34.679.890 accesos lógicos para dos ejecuciones. La búsqueda vectorial registró 0,51 s acumulados en 17 ejecuciones. Se reutilizó la referencia del fragmento devuelta por la vista protegida y se verificó la arista de versión mediante GRAPH_TABLE. El código de recuperación tardó 1,594, 0,203 y 0,312 s en tres PDF de prueba, sin contar el planificador. Se repitió la prueba transaccional.

La tercera ejecución completa en Edge, después del ajuste de reintento, obtuvo 7/8 con permisos privados, 4/4 al compartir y 4/4 al revocar. Se verificaron otra vez los dos importes y sus cuadros de evidencia, 105 y 108 fragmentos automáticos, la reindexación sin cambios, el árbol lateral y el rechazo de ambos historiales. Falló una expansión de vecinos sin permisos cruzados. No hubo filas y no se contabilizó como una denegación correcta. El trabajo de Scheduler registró ORA-20053 y ORA-40441 tras 34 s. El ajuste acotado no elimina la indisponibilidad del enrutador. El verificador de Edge terminó con error porque exige 16/16.

### Cuatro series con seis sesiones

La primera pasada usó seis sesiones APEX independientes del mismo operador de pruebas en OCI y cuarenta hilos de cinco turnos. Se midió la llamada a INV_QUERY_HISTORY.ASK, incluidos lectura de la respuesta y commit, sin tiempo de renderizado. Se usaron preguntas en español sin comillas especiales. Son 200 turnos y 149 textos distintos. Se repiten instrucciones de seguimiento al cambiar de PDF. Las sesiones compartían el catálogo de pruebas. La validación cruzada de dos usuarios se hizo aparte en Edge. La consulta de citas cambió durante la ejecución tras detectar la latencia de los primeros dos PDF. No es una comparativa controlada de rendimiento.

| Serie | Aciertos | Mediana (s) | P90 | P95 | Máximo | Más de 45 s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Pasajes de PDF | 50/50 | 8,59 | 12,77 | 15,81 | 100,39 | 2 |
| Relaciones por versión | 49/50 | 6,48 | 10,05 | 10,73 | 12,13 | 0 |
| Metadatos JSON | 43/50 | 10,24 | 21,55 | 26,97 | 83,36 | 2 |
| Memoria y cambio de archivo | 50/50 | 8,09 | 14,81 | 15,78 | 17,13 | 0 |

Los percentiles usan rango más próximo superior. La recuperación exigía que el primer pasaje existiera en el índice autorizado con el mismo documento, página, ordinal y texto y que todas las filas fueran del archivo solicitado. Se buscaban palabras presentes en el texto. No se puntuó la relevancia de todos los resultados secundarios ni la síntesis. En relaciones se contrastó el conjunto de identificadores y versiones con los procesamientos terminados en Oracle. En memoria se cambiaron término, archivo y tipo de consulta, manteniendo 40 seguimientos en diez hilos. Los metadatos se contrastaron con valores publicados y estados de comparación por ruta. La serie usó dos JSON ficticios con las mismas dos rutas publicadas. Sigue pendiente la aceptación con estructuras variables.

Se registraron tres respuestas de indisponibilidad y cinco resultados de comparación incompletos. Al solicitar la comparación completa después de una sola ruta se heredaba la selección de campo previa. La [regresión](../tests/sql/metadata_comparison.sql) comprueba que la comparación vuelve a incluir las diez filas de la plantilla de prueba.

En la primera ronda se acertaron 192 de 200 preguntas. La mediana fue de 8,36 s, el P90 de 15,53 s, el P95 de 18,86 s y el máximo de 100,39 s. Cuatro superaron 45 s. Tras corregir la memoria de comparación se repitieron ocho hilos completos seleccionados por errores o lentitud, con seis sesiones. El [detalle por turno](pruebas-equipo-oci.csv) conserva los dos resultados sin reemplazar los fallos originales.

| Repetición | Aciertos | Mediana (s) | P90 | P95 | Máximo | Más de 45 s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Pasajes de PDF | 10/10 | 9,41 | 11,78 | 15,20 | 15,20 | 0 |
| Relaciones por versión | 5/5 | 5,53 | 6,94 | 6,94 | 6,94 | 0 |
| Metadatos JSON | 23/25 | 11,22 | 30,88 | 33,33 | 35,84 | 0 |
| Total | 38/40 | 9,65 | 16,53 | 30,88 | 35,84 | 0 |

Las comparaciones completas de los hilos repetidos coincidieron con Oracle. Fallaron dos turnos al pedir el número de factura del mismo JSON después de consultar un importe. El registro muestra que llegaron resultados de campos, pero no identifica la ruta que propuso el modelo. La repetición tiene una composición diferente y no mide el P95 de las 200 preguntas con la versión final.

En un diagnóstico posterior con dos sesiones se repitieron los dos hilos JSON de cinco turnos. Se verificaron las diez respuestas. Ambos seguimientos sobre el número seleccionaron la ruta correcta en 23,875 y 39,313 s. No se ha demostrado una corrección estable de la selección de ruta.

Se probó además un hilo de gráficos con la configuración desplegada. Se pidió un gráfico circular de ejecuciones por origen de los últimos 30 días y después el mismo gráfico de los últimos 7 y 3 días. Las tres respuestas conservaron la presentación circular y la agrupación por origen. Las cantidades coincidieron en los tres casos con INV_AI_MONITORING para el período autorizado. Los turnos tardaron 7,719 s, 14,031 s y 25,907 s. Se verificó la respuesta del equipo, sin medir el tiempo de dibujo.

### JSON con estructuras variables en OCI

Dos cuentas nuevas cargaron por Direct Processing dos PDF sintéticos y dos adjuntos sin rutas predefinidas en la plantilla. Un archivo contenía datos de entrega, canal y una lista de artículos con cantidades. El otro contenía taller, vehículo y una lista de técnicos. Se comprobaron la huella del adjunto y las rutas de INV_AI_METADATA, siete valores para una cuenta y seis para la otra.

Se usaron seis sesiones, diez hilos, 50 preguntas distintas y 40 seguimientos. Cada turno debía coincidir con el archivo autorizado y el multiconjunto exacto de rutas, posiciones del arreglo y valores en Oracle. El [registro sin valores](pruebas-json-variable.csv) sustituye el prefijo temporal de archivo por DOC. Hubo **46/50 aciertos**, 11,90 s de mediana, P90 de 16,34 s, P95 de 20,30 s, máximo de 34,31 s y cero consultas sobre 45 s. No se observaron archivos de la otra cuenta.

En los cuatro desaciertos se pidió ver artículos y se recibieron sus nombres y cantidades. La expectativa original admitía solo nombres. La pregunta permite ambas interpretaciones. Se mantiene la puntuación original. Para medir la selección de una sola propiedad conviene pedir el nombre de cada artículo explícitamente.

### Grupos y borradores en APEX

Un administrador de aplicación sin privilegios de administrador del workspace y un revisor iniciaron sesión en Edge con dos cuentas temporales. Se compartió un documento sintético con el grupo del revisor. El administrador abrió Groups con el teclado y vio un PDF y cero ZIP. El revisor amplió el chat con el teclado, consultó la tabla por tipo de carga y pulsó Agregar visualización en Monitoring. En el nuevo tablero había una tarjeta pendiente con la opción de guardar disponible. A 390 px no se detectó desplazamiento horizontal de la página.

Al retirar al revisor del grupo el contador de permisos pasó a cero. Tras recargar se mantuvo el tablero, desapareció el borrador y se deshabilitó Guardar. Al volver a añadir al revisor el contador volvió a uno y el borrador siguió ausente. Se verificaron estados y dimensiones en el DOM, sin capturas ni inspección visual de píxeles. La prueba no cubre un borrador creado y retenido exclusivamente en memoria dentro de la misma página.

El primer ensayo encontró que la falta del campo de contraseña nativo bloqueaba el listado. La [regresión de Users](../tests/test_apex_ui.py) prueba el formulario con y sin el campo de contraseña, los dos paneles con búsquedas independientes, los botones de alta, las etiquetas interiores, el grupo protegido Administrators, la edición, el estado de la cuenta y la confirmación de bajas. El [ensayo SQL](../tests/sql/mcp_devices.sql) comprueba el rechazo de cambios sin permisos, la conservación de grupos de usuarios inactivos y los bloqueos por dependencias. La administración de grupos queda disponible aunque falle el montaje del control de alta. La prueba pasó de nuevo al separar la región y al ensayar otra plantilla de etiqueta. Ninguna variante consiguió que el servidor incluyera el campo de contraseña para el administrador de aplicación de prueba. Se conservó la configuración original de la región con la comprobación del control. Los usuarios se crearon por APEX_UTIL con privilegios de administración del workspace. No se verificó el alta desde el botón de Users con una cuenta administradora del workspace.

### Codex con MCP administrado de Oracle

En desarrollo se habilitó MCP sobre Autonomous AI Database 26ai con carga transaccional. Se conservaron las restricciones de red y las demás herramientas configuradas. El [procedimiento de alta](modelo/README.md#mcp-administrado-de-oracle) usa una cuenta de base de datos por persona. La guía de APEX se comprobó en Chromium en cuatro tamaños, con y sin destino configurado. La prueba de integración usó Codex CLI en procesos efímeros, con la URL de OCI y un token temporal, sin modificar la configuración personal.

1. Crear dos operadores temporales con permiso REVIEW y dos cuentas de base de datos independientes. Ejecutar las concesiones y el registro de la guía. Comprobar por HTTPS que la única herramienta visible es `ASK_TEAM` y que recibe la pregunta y el equipo. Verificar que se rechaza el acceso directo al despachador.
2. Emitir y canjear un código para cada usuario. Antes de aprobar, las dos llamadas deben quedar denegadas. Comprobar la cuenta vinculada y aprobar cada huella con su propio operador.
3. Compartir un equipo alternativo con un grupo temporal que solo incluya al primer usuario. Consultar la lista con `TEAM='*'`, verificar el rechazo del segundo usuario y del equipo predeterminado sin concesión. Crear un chat con el alternativo y verificar que conserva su identidad al reabrirlo. Retirar al usuario del grupo. Verificar que el siguiente turno queda bloqueado y que MCP rechaza la consulta. Comprobar que el predeterminado no cambió.
4. Incorporar a ambos usuarios al grupo y compartir el equipo de prueba con él. Crear un registro sintético de documento privado del primer operador. Comparar la vista de acceso de cada sesión con la misma pregunta de conteo desde Codex en el paso 5 de **Query**. En la ronda completa se obtuvo un documento para el propietario y cero para el otro usuario. El historial de Oracle confirmó el equipo `INV_DOCUMENT_INTELLIGENCE`, la herramienta `INV_CHAT_SQL` y dos ejecuciones diferentes.
5. Revocar ambas vinculaciones y repetir las llamadas con los mismos tokens. Las dos quedaron denegadas. Retirar el registro y las cuentas temporales. Se comprobó también la consulta y revocación del conector local.

En rondas previas hubo indisponibilidad intermitente del equipo (`ORA-20053`). Una respuesta sin ejecución confirmada no acredita aislamiento ni equivale a cero documentos. Esta prueba cubre conteos SQL y revocación en desarrollo. No valida acceso al contenido de un PDF desde Codex ni otro tipo de carga de Autonomous Database.

### Conector privado de Codex en Windows

Ejecuta `.venv-mcp\Scripts\python.exe scripts\team_mcp\check_connector.py` desde la raíz después del paso 2 de MCP Server. Las pruebas locales comprueban la única herramienta, los parámetros, el aislamiento de conexión, los errores y un fallo al confirmar el canje. La prueba integrada utiliza el [flujo del tutorial](tutorial.md) con identidades y credenciales temporales en desarrollo.

En APEX 100 se probaron dos operadores REVIEW sin documentos asignados. Cada uno emitió un código y el conector lo canjeó por una credencial en Windows. Se comprobó el rechazo antes de aprobar, se aprobó la huella mediante la API de APEX y se consultó el equipo desde Codex CLI usando una configuración efímera con permiso para `ask_team`. Los dos conteos fueron cero. Una tercera ejecución usó el texto literal de **Ask in Codex**. El identificador `62F343B9-B856-D5E1-E063-A7E4000A0894` coincidió con el historial de `INV_DOCUMENT_INTELLIGENCE`. Tras revocar, el conector recibió una denegación. Se retiraron las cuentas, credenciales y concesiones temporales. La prueba cubre el transporte local y el conteo sin documentos. No acredita un endpoint público ni un resultado con documentos propios.

### Consultas de dispositivos en OCI

Dos operadores temporales, ADMIN y REVIEW, emitieron códigos propios en APEX y aprobaron en Edge la huella de su dispositivo. Cada uno vio solo su registro con actividad en UTC. La prueba canjeó los códigos con INV_MCP_GATEWAY y llamó a [INV_DEVICE_QUERY](../database/device_session.sql) en conexiones nuevas, con uno y dos documentos sintéticos respectivamente. Los conteos coincidieron con INV_ACCESS_FILES. Se comprobó que la respuesta no incluía SQL, la actividad avanzó y la sesión APEX temporal se cerró. Se bloqueó cada cuenta, se verificó el rechazo y se desbloqueó. Tras revocar en la interfaz se rechazó el mismo dispositivo en el mismo hilo con ORA-20052 y se comprobó que la huella del token se había retirado. Se eliminaron los usuarios, grupos y documentos efímeros.

Se repitió la vinculación en dos cuentas nuevas con cero y un PDF. Se obtuvieron sendas filas con 0 y 1 y volvieron a pasar las pruebas de bloqueo y revocación. El [contrato de conteo](../tests/sql/query_agent.sql) distingue el cero de un total general de los agrupamientos sin resultados.

En otra ejecución se crearon dos grupos, una plantilla temporal y dos dispositivos. Cada usuario cargó por Direct un PDF escaneado y un JSON de prueba. Se obtuvo una coincidencia de importe y una discrepancia intencional. En una primera tentativa se detuvo el verificador al intentar escribir dos fases con el mismo nombre de informe. Se repitió todo con ficheros independientes y cuentas nuevas.

Se acertaron **50/50** consultas de dispositivo en dos conexiones concurrentes, 18/18 antes de compartir, 16/16 con lectura por grupo y 16/16 después de retirar las membresías. Se contrastaron conteos, importe de la ruta JSON, citas del OCR y relaciones con la versión de plantilla. Se comprobaron los conjuntos de documentos accesibles mediante GRAPH_TABLE y la recuperación de fragmentos antes de cada fase. Los ocho intentos cruzados de la fase privada y los ocho tras retirar permisos devolvieron resultados vacíos. Los seguimientos propios recuperaron el archivo en otra sesión APEX temporal. La mediana fue 6,34 s, P90 de 13,30 s, P95 de 13,61 s y máximo de 17,69 s. Ninguna superó 45 s.

En el [registro](pruebas-dispositivos.csv) cada fase y operador reinicia la numeración de hilos. Se sustituyeron los nombres temporales por DOC y los importes literales por las etiquetas importe propio e importe ajeno. Se retiraron los usuarios y sus dispositivos. Se verificaron huellas, versiones y ETag antes de retirar los objetos de prueba.

La prueba recorre la API privada de base de datos. La publicación HTTPS, el almacén de credenciales y la ejecución desde Codex siguen pendientes.

## APEX y recuperación en OCI

El 17-12-2026 se comprobaron APEX 100 y la Function de desarrollo. La revisión en Edge se hizo mediante DOM, sin capturas.

1. Iniciar sesión con un administrador de aplicación. En Monitoring, comprobar que el estado, el buscador y su marcador de posición tienen peso 400. En Direct Processing, los dos controles midieron 456 px de ancho y empezaron en la misma coordenada vertical a 1627 px. A 390 px quedaron apilados.
2. Comprobar el [tipo de plantilla](tutorial.md#elegir-cómo-procesar-un-pdf) en Templates, en el editor y en Direct Processing. Cambiar **Source** y verificar que la etiqueta junto a **Applicability** se actualiza. En **Extraction (VLM)** comprobar que solo se configuran el modelo y las instrucciones. La vista previa predeterminada muestra tres títulos en español, cuatro reglas de lectura y el ejemplo JSON con `value` y `evidence`.
   En Select AI, comprobar que **Model** y el límite aparecen sin interruptor de activación. Con el perfil listo y activo, cambiar el límite, pulsar **Save** y cancelar. Abrir los ocho pasos de **Query** y desplazarse al último. A 1687 × 1149 y 1280 × 800, los paneles se reparten el ancho en proporción 60/40. A 390 × 844 se apilan. Verificar que la página no se desplaza en ninguno de los tres tamaños y que al reducir el movimiento la transición pasa de 250 ms a 0 ms.
3. Desde Users, vincular un revisor con cuenta APEX preexistente y comprobar el inicio de sesión. En una prueba separada se procesó un PDF sintético nativo y otro escaneado con dos propietarios. Solo se obtuvieron referencias propias en búsqueda y grafo, con uno y tres pasajes respectivamente. En Dashboards, borrar un tablero temporal con dos visualizaciones y comprobar que no queda ninguna de las dos ni sus instantáneas.
4. En RAG, comprobar el rechazo sin consentimiento. En una transacción de prueba, seleccionar `cohere.embed-v4.0` y validar con dos frases sintéticas en inglés de cobertura hospitalaria y mantenimiento de bombas. La indexación produjo dos vectores de 1536 dimensiones y cero cambios al repetirla. La consulta en español sobre cobertura hospitalaria devolvió primero el pasaje correcto. Revertir y comprobar E5 Small, 0,85 y 8 resultados. Ningún PDF real se envió a Cohere en esta prueba. Oracle publicó la [retirada de Embed v3](https://docs.oracle.com/en-us/iaas/releasenotes/generative-ai/cohere-embed-v3-retired.htm) y la [disponibilidad de Embed 4](https://docs.oracle.com/en-us/iaas/releasenotes/generative-ai/embed-4-regions.htm).
5. Para comprobar una limpieza de pruebas, consultar como INV_DATA los recuentos de INV_PROCESSING, INV_MONITORING, INV_DOCUMENT, INV_RESULT, INV_EVIDENCE_VECTOR, INV_COHERE_VECTOR, INV_DASHBOARD, INV_DASHBOARD_TILE e INV_DASHBOARD_TILE_SNAPSHOT. La depuración excepcional de desarrollo retiró 37 cargas ocultas, 10 lotes sin propietario y 6 versiones sin ruta. Se conservaron las cuentas, las conversaciones, los dispositivos y los originales de Object Storage. Solo se retiraron tres marcadores de carpeta vacíos tras verificar su ETag. Este procedimiento no cambia el comportamiento habitual de ocultar en Monitoring.

## Consola Query y corpus de prueba en OCI

### Invocación de herramientas en Select AI Agent · 20 de diciembre de 2026

El [rol candidato](modelo/rol-invocacion.md) separa la acción de sus argumentos y reserva el cierre para la respuesta final. Es una variante de prueba. El [instalador](../database/register_chat_team.sql) conserva el rol vigente. La huella SHA-256 del texto probado, con saltos LF y sin salto al final, es `44a4d639e0a8a40927c5780596040c7b20e5abdc7bae9f22861944e7c8a16367`.

Para reproducir la comparación, usar dos copias temporales del equipo con los mismos permisos, perfil, Task y herramientas. Variar solo el rol. Contrastar el nombre y el número de llamadas en el historial del propietario antes de retirar las copias. Distinguir el rechazo previo a la llamada de un error al generar la respuesta. Contar como invocación válida la ejecución verificada con herramienta autorizada y exigir la herramienta documental para las preguntas de contenido.

Con 19 PDF y umbral 0,84, el piloto de 32 preguntas con fallos previos pasó de 25 a 32 invocaciones válidas. En una nueva ejecución de 72 pares, las llamadas válidas pasaron de 61 a 71, los nombres nulos de 7 a 0 y las herramientas inválidas de 4 a 1. El nombre inválido restante incluía la etiqueta de entrada. La mediana por turno subió de 55,2 a 88,0 segundos.

La candidata resolvió 46 de 60 preguntas positivas frente a 40 de la referencia. En el caso 60 devolvió dos archivos para un identificador único, lo que redujo la precisión entre respuestas emitidas de 40/40 a 46/47. Conservar la versión activa hasta validar la identificación única, los errores residuales y la latencia en una muestra independiente.

### Selección de archivos y tiempos de Select AI Agent · 20 de diciembre de 2026

Las dos copias temporales usaron el [rol de invocación](modelo/rol-invocacion.md), los mismos permisos, perfiles y herramientas, 19 PDF, 782 fragmentos y umbral 0,84. A repitió la variante candidata del ensayo anterior. B cambió únicamente el [Task de selección](modelo/task-seleccion.md) (SHA-256 con saltos LF `114358a8e63165a949984a005ae44e57351a21d0274ed19bb1ff0cc69f8dfaaa`). Para identificar un archivo pide solo su nombre y conserva el identificador completo. Para preguntas puntuales sobre el contenido prioriza la búsqueda documental directa y exige evidencia del mismo archivo. La decisión sigue en el agente.

En el piloto de 14 fallos anteriores, las invocaciones válidas pasaron de 12 a 14, los aciertos de 7 a 9 y la mediana de 132,22 a 72,46 s. La comparación completa volvió a ejecutar las 72 preguntas por variante, incluido el piloto, alternando el orden de A y B.

| Medida | A | B |
|---|---:|---:|
| Invocaciones válidas en Oracle | 69/72 | 71/72 |
| Contratos resueltos | 14/20 | 19/20 |
| Reportes resueltos | 13/20 | 16/20 |
| Autorizaciones resueltas | 14/20 | 17/20 |
| Precisión entre respuestas emitidas y recibidas | 41/41 | 52/52 |
| Controles sin evidencia que pidieron aclaración | 10/12 | 12/12 |
| Mediana en 69 pares con tiempos de cliente | 77,80 s | 50,92 s |
| Percentil 95 en esos pares | 288,62 s | 125,61 s |

Los totales de aciertos incluyen todas las preguntas en el denominador. Se perdieron cuatro respuestas por desconexión en tres pares. Se verificaron las invocaciones con el historial de Oracle, sin repetirlas ni atribuirles aciertos. Excluir ambos lados de esos pares al comparar latencia. Entre los 52 pares positivos puntuables, A logró 39 aciertos y B logró 50. Los otros diez pares puntuables fueron controles. La comparación de respuestas puntuables excluye errores, por lo que debe revisarse junto con el total de fallos.

B resolvió los 15 identificadores con un único nombre sin datos adicionales. El caso 60 también se resolvió en A. El fallo anterior no se reprodujo. B mantuvo las 71 invocaciones válidas del ensayo previo y pasó de 12 a 16 reportes, aunque bajó de 18 a 17 autorizaciones respecto de ese ensayo. B tuvo un nombre nulo, dos errores de generación documental y dos respuestas perdidas por transporte. Se retiraron las copias de prueba. El instalador y el equipo activo siguen sin cambios. Antes de adoptar el Task, revisar el fallo de invocación en autorizaciones y probar una muestra independiente, incluidos seguimientos y agregaciones fuera de estas 72 preguntas.

### Reanudación de Select AI Agent y selección de un documento · 20 de diciembre de 2026

El piloto de desarrollo comparó dos roles con el mismo Task de selección, 19 PDF y un umbral de 0,84. Se repitieron las ocho preguntas positivas sin resolver en la campaña anterior. Ambas versiones acertaron las mismas tres preguntas y registraron siete invocaciones válidas. Cada una tuvo un nombre nulo, un fallo del lector y tres aclaraciones. No se alcanzó la condición para repetir la comparación generativa de 72 preguntas. No se instaló el rol experimental.

Se contrastó por separado el SQL de `inv_document_evidence.search` en el mismo índice y ámbito de acceso. La búsqueda directa de un documento pasa `p_single=>1`. Cuando hay una plantilla con mayor similitud media de los mejores pasajes de cada documento, se exige que solo un PDF cubra todos los términos presentes en esa plantilla, con más de un término y respaldo del mejor valor léxico o semántico global. La ruta léxica puede recuperar pasajes por debajo del umbral vectorial. Se conserva la búsqueda habitual en caso de empate, cifras en los términos, archivo explícito o falta de respaldo. La consulta general mantiene el parámetro desactivado por defecto.

Con bloques de solo lectura en Oracle se comprobó que el modo habitual conservaba la salida del paquete instalado para las 45 preguntas de contenido y los 12 controles negativos. La nueva selección cubrió las páginas de referencia de 45/45 preguntas frente a 41/45 y mantuvo vacíos los 12 controles. En los ocho casos del piloto la cobertura pasó de 4 a 8. Se usó el mismo conjunto para afinar la selección y comprobarla. Esta medida no permite inferir precisión de respuesta ni corrección de los errores del proveedor. Validar en un entorno aislado con el paquete de evidencias antes de compilar el agente que usa el nuevo parámetro y repetir el piloto completo antes de promoverlo.

### Selección documental con equipos aislados · 20 de diciembre de 2026

Se probó la búsqueda anterior (A) frente al modo de documento individual (B) en Oracle de desarrollo con el mismo [rol](modelo/rol-invocacion.md), [Task](modelo/task-seleccion.md), herramientas, perfil, permisos, 19 PDF, 782 fragmentos y umbral 0,84. El único cambio entre ramas fue la búsqueda al descubrir un documento. Las dos usaron la validación que rechaza un error del lector aunque incluya fuentes. La regresión de esa validación está en `tests/sql/query_history.sql`.

Para reproducir el ensayo, reservar cada turno antes de enviarlo, alternar el orden de las variantes, usar una conversación nueva y cotejar el historial del propietario antes de eliminar los equipos. En el esquema de desarrollo se usaron paquetes con nombres temporales, sin permisos nuevos sobre ellos, y equipos excluidos del selector. El adaptador solo aceptaba los dos equipos de prueba, una sesión administrativa con consentimiento y las herramientas personalizadas. Conservó la validación SQL, la autorización por sesión y la lectura con `inv_rag_generate`. No se ensayaron planes de equipo con herramientas nativas directas, MCP ni conversaciones de seguimiento.

El piloto pasó de 2/8 a 8/8 aciertos y de 7 a 8 invocaciones válidas. Se cumplieron los criterios de avance y se ejecutaron los 72 pares de nuevo. En esta segunda ejecución, los ocho casos del piloto dieron 3/8 y 7/8 respectivamente.

| Medida de la campaña completa | A | B |
|---|---:|---:|
| Reportes, incluidos 5 identificadores | 17/20 | 18/20 |
| Autorizaciones, incluidos 5 identificadores | 19/20 | 19/20 |
| Contratos, incluidos 5 identificadores | 19/20 | 20/20 |
| Contenido con documento, página y dato | 40/45 | 42/45 |
| Identificadores con archivo único | 15/15 | 15/15 |
| Aciertos sobre preguntas con respuesta | 55/60 | 57/60 |
| Precisión entre respuestas emitidas | 55/55 | 57/57 |
| Falsos positivos en controles | 0/12 | 0/12 |
| Invocaciones válidas | 72/72 | 69/72 |
| Errores técnicos | 1 | 3 |
| Mediana de los 72 turnos | 53,91 s | 46,16 s |
| Percentil 95 de los 72 turnos | 123,34 s | 147,16 s |

Las dos variantes pidieron aclaración en los 12 controles sin evidencia. En los 57 pares positivos sin errores en ninguna rama, A acertó 53 y B acertó 57. Contando los errores como fallos de la experiencia de usuario, B ganó cuatro respuestas y perdió dos. La diferencia neta fue de 3,33 puntos porcentuales en las 60 preguntas positivas. El conjunto sirvió para el ajuste y la comparación, así que falta validación independiente.

B ganó los casos 3, 15, 30 y 43. Perdió el 2 y el 41 por formato de la acción. En ambos se registró el nombre de la herramienta junto con la entrada y un delimitador de código. En el 39 fallaron ambas ramas, A por error del lector y B por nombre nulo. Las tres llamadas rechazadas en B fallaron antes de la búsqueda. No se puede atribuir ese fallo a la selección. El [rol candidato para separar las líneas de acción](modelo/rol-accion.md) se preparó aparte y solo se comprobó su formato local. La validación pendiente debe mantener fija la nueva selección y variar únicamente el rol.

Se comprobó el retiro de paquetes y registros temporales y la conservación del equipo original, permisos y corpus. No se recomienda activar B mientras haya pérdidas de invocación y empeore el tiempo de las respuestas más lentas.

### Rol de invocación con selección individual fija · 20 de diciembre de 2026

El ensayo aislado comparó [rol-invocacion.md](modelo/rol-invocacion.md) con [rol-accion.md](modelo/rol-accion.md). El segundo muestra la separación de la acción y sus argumentos en dos líneas y exige comprobar el nombre antes de llamar. Los equipos usaron el mismo [Task](modelo/task-seleccion.md), instrucciones de herramientas, perfil, proceso, permisos y búsqueda de un documento en ambas variantes. La comparación se hizo con los 19 PDF, 782 fragmentos, umbral 0,84 y máximo de ocho pasajes.

Se seleccionaron por su estado los tres fallos técnicos de la candidata de la campaña previa. En una nueva ejecución de cada par, ambos roles lograron tres respuestas respaldadas y tres invocaciones válidas. Cada turno tuvo una llamada documental con selección directa y fuente citada. No hubo desconexiones, aclaraciones ni errores. La mediana del turno fue de 157,98 s con el rol anterior y de 80,19 s con el nuevo. La mediana de la herramienta fue de 31,56 s y 34,58 s respectivamente.

El avance exigía más aciertos sin perder ninguno previo, sin reducir invocaciones válidas ni aumentar errores, y sin respuestas carentes de respaldo o fallos de transporte. El empate impidió abrir otra campaña de 72 pares. Los fallos previos de formato y nombre nulo no se reprodujeron con ninguno de los roles. La muestra no permite declarar una corrección estable ni atribuir el tiempo al rol. Se verificó el retiro de las copias y la conservación del equipo activo. Las instrucciones experimentales son archivos del proyecto y no se publicaron en la instalación de Oracle.

Para evaluar un fallo intermitente conviene fijar por adelantado el número de repeticiones, los límites de consumo y los controles. Comparar la frecuencia de fallos de ambos roles en los mismos casos y mantener separados los errores técnicos, las respuestas respaldadas y los controles sin evidencia.

### Estabilidad de la invocación con el plugin 0.4.0 · 20 de diciembre de 2026

La reproducción local de las 144 observaciones de la campaña de selección documental identificó tres fallos técnicos de B. Los casos 2 y 39 corresponden a reportes y el 41 a una autorización. En el historial previo hubo dos llamadas con delimitadores de código y una con nombre nulo. Las aclaraciones de los controles negativos quedaron fuera del piloto.

Se probaron tres variantes en equipos temporales con Select AI Agent real. Cada piloto volvió a ejecutar el [rol de referencia](modelo/rol-invocacion.md) y una variante en dos rondas por pregunta, primero A/B y después B/A. En cada par se conservaron el [Task de selección](modelo/task-seleccion.md), la búsqueda individual, las mismas herramientas, el perfil y los permisos. Se comprobaron los 19 PDF, 782 fragmentos, el umbral 0,84 y el límite de ocho pasajes. La rúbrica exigió llamada documental verificada, archivo correcto, páginas pertinentes y respuesta respaldada.

| Variante | Aciertos A | Aciertos B | Invocaciones verificadas B | Fallos de B |
| --- | ---: | ---: | ---: | --- |
| [Protocolo en prosa](modelo/rol-protocolo.md) | 6/6 | 5/6 | 5/6 | Caso 2 en la segunda ronda. Oracle registró un nombre nulo. |
| [Nombres registrados](modelo/rol-herramientas.md) | 6/6 | 4/6 | 4/6 | Casos 41 y 2. Una herramienta inválida y un error sin clasificar. |
| [Formato de dos líneas](modelo/rol-accion.md) | 6/6 | 6/6 | 6/6 | Ninguno. Empate en los seis pares. |

Para la variante de nombres registrados, el adaptador sustituyó `{registered_tools}` al crear el rol temporal. Obtuvo la finalidad del primer encabezado de cada instrucción y el nombre del registro verificado de la herramienta compartida. El marcador pertenece al adaptador del ensayo. No se debe enviar literalmente a Oracle.

Los tres errores de las dos primeras variantes ocurrieron antes de invocar una herramienta. La aplicación no devolvió identificador en esos turnos. Se contrastaron los totales con el historial del propietario por equipo temporal. La categoría de cada uno de los dos fallos de la segunda variante no se puede asignar individualmente con certeza.

El criterio para ampliar fue ganar aciertos frente a la referencia simultánea, sin perder aciertos ni invocaciones por caso y con una candidata estable, sin errores ni respuestas sin respaldo. La duración se midió por separado y los errores rápidos no se contabilizaron como mejoras. Ninguna variante cumplió el criterio. El rol de dos líneas empató en los cuatro pares de reportes y en los dos de autorización. La mediana de los turnos fue de 52,64 s en A y 88,54 s en B. Con solo seis turnos por variante, el percentil 95 observado corresponde al máximo, 115,05 s y 102,08 s respectivamente.

Se contabilizaron 36 turnos nuevos, 33 respuestas respaldadas y tres fallos técnicos. El historial confirmó una llamada por respuesta respaldada. El piloto no incluyó controles negativos y no permite estimar falsos positivos ni establecer que se hayan eliminado los fallos intermitentes. No se repitió la A/B de 72 preguntas ni se sustituyó el equipo activo. Se verificaron la retirada de los equipos y paquetes temporales y la conservación del inventario, los permisos y el corpus.

### Protocolo nativo y perfil de invocación · 20 de diciembre de 2026

Oracle describe el [ciclo ReAct de Select AI Agent](https://docs.oracle.com/en/database/oracle/oracle-database/26/selai/select-ai-agent1.html). En la base de desarrollo se inspeccionó la plantilla efectiva con `DBMS_CLOUD_AI_AGENT.SHOW_AGENT_PROMPT`. La plantilla pide un único nombre en `Action` y un objeto JSON de una línea dentro de un bloque de código en `Action Input`. También se observó una entrada de ejemplo con JSON en línea. Tanto el rol activo como el [rol de referencia A](modelo/rol-invocacion.md) prohíben los delimitadores de código. Esa contradicción es una hipótesis sobre el origen de los fallos. No demuestra cómo interpreta el analizador cada salida del modelo.

Se consultaron los [atributos de perfil](https://docs.oracle.com/en/cloud/paas/autonomous-database/serverless/adbsb/dbms-cloud-ai-package.html) en Oracle. El agente usa `INV_QUERY_AGENT` con OCI en `us-ashburn-1`, modelo `xai.grok-4.7`, temperatura 0, `conversation=false` y `max_tokens=400`. El límite corresponde a la generación del agente. No se observó evidencia de truncamiento que justificara aumentarlo. Se verificó la huella de los atributos efectivos durante los ensayos.

Cada piloto comparó una variante con una ejecución nueva de A. Solo cambió la sección de invocación del rol. Se mantuvieron el [Task de selección](modelo/task-seleccion.md), las herramientas compartidas dentro de cada par, la selección individual, los 19 PDF, los 782 fragmentos, el umbral 0,84 y el máximo de ocho pasajes. El plugin 0.4.0 seleccionó los tres fallos de la campaña anterior. Cada pregunta se ejecutó en orden A/B y después B/A. Para ampliar a 72 pares se exigieron más respuestas respaldadas, ninguna pérdida de aciertos o llamadas verificadas y resultados estables sin errores.

La [primera variante](modelo/rol-nativo.md) dejó el formato completo a Oracle. En el primer intento del reporte 2 faltó el identificador de ejecución en la respuesta. El único registro fallido sin emparejar en ese equipo mostró una herramienta inválida con delimitadores de código y cero llamadas. El segundo intento tuvo éxito. La [segunda variante](modelo/rol-nombre.md) separó explícitamente la línea del nombre de la entrada y dejó los delimitadores de los argumentos al protocolo nativo.

| Piloto | Aciertos de A | Aciertos de B | Fallo en el historial |
| --- | ---: | ---: | --- |
| Formato nativo completo | 6/6 | 5/6 | Herramienta inválida en B |
| Línea de nombre separada | 5/6 | 6/6 | Nombre nulo en A en la primera ronda del reporte 39 |

Solo el segundo piloto superó los criterios. Se ejecutaron de nuevo las 72 preguntas en ambos equipos, sin reutilizar turnos de los pilotos. Las preguntas por familia incluyen cinco búsquedas por identificador. Los errores cuentan como pérdidas y se separan de las respuestas sin respaldo.

| A/B completa | A · Dos líneas con JSON plano | B · Formato nativo para argumentos |
| --- | ---: | ---: |
| Reportes | 20/20 | 11/20 |
| Autorizaciones | 20/20 | 13/20 |
| Contratos | 20/20 | 16/20 |
| Contenido con archivo, página y dato | 45/45 | 31/45 |
| Identificador con archivo único | 15/15 | 9/15 |
| Aciertos en preguntas con respuesta | 60/60 | 40/60 |
| Precisión entre respuestas emitidas | 60/60 | 40/40 |
| Aclaraciones en controles sin evidencia | 12/12 | 9/12 |
| Falsos positivos observados en controles | 0 | 0 |
| Errores en controles | 0 | 3 |
| Turnos con invocación verificada | 72/72 | 49/72 |
| Errores técnicos totales | 0 | 23 |
| Mediana de los 72 turnos | 55,66 s | 23,94 s |
| Mediana en los 40 aciertos comunes | 58,62 s | 36,79 s |
| Percentil 95 en los 40 aciertos comunes | 157,80 s | 74,42 s |

Los controles con aclaración figuran como `clarify` en el adaptador del proyecto. Se informan por separado de `abstained` y de los errores. La precisión entre respuestas emitidas excluye los errores. En el conjunto positivo, B perdió 20 pares y no ganó ninguno. B acertó el reporte 2, pero volvió a fallar en el reporte 39 y la autorización 41. Los tiempos en pares acertados excluyen los rechazos rápidos. La latencia observada también depende del proveedor y del orden de ejecución.

En la A/B, los 23 registros fallidos de B carecían de llamadas a herramientas. El historial mostró 12 nombres nulos, 7 rechazos de herramienta con delimitadores de código y 4 rechazos con el nombre y la entrada unidos sin esos delimitadores. La aplicación no devolvió el identificador de ejecución al fallar. Se conciliaron los recuentos por equipo sin asignar un subtipo individual a cada pregunta por orden o por tiempo. No hay indicios de que el umbral de recuperación causara estos errores previos a la búsqueda.

**Decisión.** Conservar [el rol A](modelo/rol-invocacion.md) junto con [la selección individual](modelo/task-seleccion.md) como referencia experimental. No promover las dos variantes. A también tuvo un fallo en el segundo piloto, por lo que una campaña completa sin fallos no garantiza su eliminación. El conjunto se ha usado para ajustar y evaluar. Antes de promover el rol conviene comprobar su estabilidad en una muestra independiente. Se verificaron 168 turnos en total, el retiro de los recursos temporales y la conservación del equipo activo, los perfiles, el corpus y los permisos.

### Estabilidad de A y latencia · 20 de diciembre de 2026

Se conservó la combinación de [rol](modelo/rol-invocacion.md), [Task](modelo/task-seleccion.md), herramientas y selección individual de A. El plugin 0.4.0 verificó los nombres registrados y la revisión de las instrucciones. El perfil del agente y los permisos se contrastaron con el estado de Oracle. Se mantuvieron 19 PDF, 782 fragmentos, umbral 0,84 y ocho pasajes. El equipo temporal solo admitió A en vez de admitir también B. Esto modifica la huella del paquete de prueba respecto a la comparación anterior. La huella del paquete fue idéntica en las tres rondas de estabilidad.

Se enviaron las 72 preguntas por ronda en conversaciones independientes. En la segunda se invirtió el orden. La tercera volvió al orden inicial y redujo de tres a dos el máximo de consultas simultáneas. Las rondas se realizaron en momentos distintos y la carga del proveedor no se controló. Se midieron tiempos por turno y duración del intervalo entre la primera reserva y el último resultado local.

| Ronda | Simultáneas | Aciertos | Controles con aclaración | Turnos con llamada en Oracle | Mediana | P95 | Lote |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Primera | 3 | 60/60 | 12/12 | 72/72 | 56,65 s | 140,55 s | 37,1 min |
| Segunda | 3 | 56/60 | 12/12 | 71/72 | 59,44 s | 153,16 s | 47,8 min |
| Tercera | 2 | 56/60 | 12/12 | 69/72 | 47,18 s | 126,72 s | 50,3 min |

Se verificaron 216 turnos distintos y las mismas entradas de tarea en las tres rondas. Hubo 172 aciertos en 180 consultas positivas, sin respuestas incorrectas entre las emitidas. Se obtuvieron 56/60 en reportes, 59/60 en autorizaciones y 57/60 en contratos. Los 36 controles pidieron aclaración. Los tiempos por turno incluyen los errores con duración conocida y excluyen las tres entregas interrumpidas. El tiempo del lote incluye la interrupción y la reanudación.

En la segunda ronda se interrumpió la conexión del evaluador. Las tres consultas que estaban en curso, 44, 45 y 46, tenían una llamada y estado satisfactorio en Oracle. No se recibió el contenido y no se les otorgó un acierto. Se conciliaron las entradas exactas del historial con las reservas y se reanudaron las 43 pendientes. No se repitieron consultas ya enviadas. La comparación de inventario al cerrar la sesión recuperada incluyó inicialmente los objetos temporales que ya se habían retirado. Se comprobó por separado la configuración activa contra la huella congelada antes de la interrupción, los permisos, el corpus y la ausencia de recursos de prueba.

El caso 10 devolvió una respuesta respaldada en la primera ronda y falló en la segunda con la misma entrada. La aplicación recibió `ORA-20053` y el historial de tarea indicó `ORA-20052` por nombre nulo sin llamadas. [Oracle describe el ciclo del agente](https://docs.oracle.com/en/database/oracle/oracle-database/26/selai/select-ai-agent-concepts.html). La evidencia sitúa el error antes de ejecutar la herramienta. No se dispone de la salida sin procesar del proveedor para distinguir un nombre omitido por el modelo de un problema de interpretación en el framework.

En la tercera ronda los casos 12, 46 y 47 registraron el mismo error de nombre nulo. La herramienta se ejecutó en el caso 16 pero el lector falló. En total, 212/216 turnos llegaron a ejecutar una herramienta. Los cuatro nombres nulos quedaron registrados sin llamadas. El perfil, los nombres de herramienta y las entradas se mantuvieron fijos.

En los 209 turnos con duración de servidor y de cliente, aproximadamente el 99,5 % del tiempo medido de la llamada transcurrió en Oracle. La mediana de la diferencia fue de 0,31 a 0,32 s por ronda. La apertura de sesiones y las comprobaciones entre turnos se contabilizan en el lote aparte de la duración individual. En Oracle, la espera acumulada antes de invocar la herramienta representó entre el 58 % y el 61 % del tiempo del equipo, contando los tiempos de los turnos fallidos en el denominador. En la tercera ronda el caso 29 tardó 363,08 s, con 346,02 s antes de la invocación y 14,47 s dentro de la herramienta.

En los 68 pares resueltos correctamente tanto en la primera como en la tercera ronda, la mediana bajó de 57,63 a 47,20 s. Solo 37 fueron más rápidos, incluidos 19 de 43 pares de contenido. Al reducir la concurrencia aumentó la duración del lote y hubo cuatro aciertos menos. No se cambió el paralelismo predeterminado. Para atribuir los fallos se necesitan métricas de generación y análisis del nombre asociadas al identificador de ejecución, sin registrar preguntas, argumentos ni pasajes.

**Prueba de latencia independiente.** El [cambio experimental de lectura](modelo/tool-lectura-breve.md) conservó A salvo por la instrucción de la herramienta documental. En descubrimiento por contenido, la búsqueda y el lector utilizan la pregunta original. Se pidió al modelo copiarla y omitir instrucciones redundantes. El historial del chat puede conservar la pregunta generada, por lo que tampoco se debe extender el cambio a seguimientos sin probarlos.

Se probaron dos veces ocho casos seleccionados a partir de los fallos y controles. El primer pase obtuvo siete aciertos y una aclaración correcta. En el segundo hubo tres aciertos, una aclaración, tres nombres nulos y un error del lector. Solo dos preguntas de contenido tuvieron aciertos en todos los pases de ambas configuraciones. La mediana en ese subconjunto pasó de 47,91 a 47,87 segundos. La pérdida de fiabilidad impidió ampliar el piloto. La variante se descartó y se conservó A como referencia experimental, sin modificar el equipo activo.

### Recarga del 18-12-2026

En desarrollo se retiraron las ejecuciones visibles y ocultas y sus datos derivados. Se verificó que las tablas de vectores estaban vacías y quedó una definición por cada una de las cinco plantillas activas. La carpeta de prueba de esta ejecución contenía 19 PDF con sus 19 JSON, sin ZIP ni soportes separados. Se usó Direct Processing desde una sesión APEX.

- Los cinco contratos, cinco reportes de accidente, cinco autorizaciones y cuatro facturas completaron la extracción. Las huellas SHA-256 de los 19 JSON coincidieron con los archivos de entrada. El grafo de documentos devolvió 19 relaciones con plantillas. El de evidencia devolvió 1.189 relaciones con fragmentos en 30 páginas. Se verificó la correspondencia por documento, página, fragmento y huella con los vectores activos. La cola quedó vacía.
- Los cuatro totales de factura leídos por OCR coincidieron con el importe de los JSON. Quedaron pendientes de revisión tres CUFE, tres fechas de expedición y un año. No se aprobaron valores automáticamente.
- En una conversación temporal, el chat devolvió los cinco nombres de contrato y el conteo de cinco en la repregunta. Para el contrato terminado en 0311 se verificó la solicitud de consentimiento, la respuesta de 60 días de preaviso y la cita de la página 2. Las respuestas se cotejaron con el identificador de ejecución del equipo. Se eliminó la conversación de prueba. Esta comprobación no permite identificar la causa de un fallo anterior sin identificador de ejecución.

### Pruebas del 17-12-2026

El 17-12-2026 se probaron en Edge sobre APEX 100 las 10 comprobaciones de Select AI, 5 de Select AI RAG y 6 de Select AI Agent. Se verificó que el botón de ejecución devuelve una tabla, un valor o un estado vacío debajo de la consulta. Oracle rechazó el acceso sin sesión, con el rol REVIEW o con una clave ajena al catálogo. La llamada solo admite el identificador de una consulta de lectura definida en INV_AI_CONSOLE.

En 1687 × 1149 y 1280 × 800 se midió la proporción 60/40. A 390 × 844 los paneles se apilaron. Se abrió el último paso con el panel desplazado, se comprobó que entraba en la zona visible y que la página exterior seguía inmóvil. También se verificaron el estado mixto de apertura y la reducción de movimiento.

- Direct Processing recibió 26 PDF y 19 JSON de prueba. Se comprobaron las huellas SHA-256 de los adjuntos. Se registraron cinco contratos, cinco autorizaciones, cinco reportes, cuatro facturas y siete soportes. Una notificación de PDF se reenvió tras comprobar su contenido y su estado en cola. La comprobación final mostró 26 documentos, 39 páginas y 1467 fragmentos con vectores locales.
- Los cuatro totales OCR coinciden con los importes declarados. Se corrigieron tres fechas con la posición del campo y la fecha de generación. Se confirmó un año propuesto por el modelo a partir de dos lecturas. Quedaron tres CUFE ambiguos en revisión. Un documento completado puede tener campos ausentes.
- Se consultó el chat con sesiones APEX a través de su proceso PL/SQL, capturando la respuesta en una variable. Desde otra sesión se recuperaron las fuentes de pasajes, plantillas y grafo. Se verificaron dos tableros privados con cuatro visualizaciones cada uno y el total de 9.931.848,90 COP contra los adjuntos. Los resultados son instantáneas del momento de guardado.

El ciclo de diagnóstico incluyó 50 preguntas en 12 conversaciones durante los ajustes. Hubo 43 respuestas con filas, 5 solicitudes de aclaración y 2 fallos de disponibilidad. Una de las 43 devolvió el conteo anterior al pedir el mismo gráfico después de un fallo. De los tiempos medidos con una décima de segundo de resolución, dos superaron 45 segundos (86,5 y 46,3) y uno se registró en 45,0. La prueba no mide la precisión de una versión fija. En otra sesión se recuperaron los 48 turnos guardados y se contrastaron 26 citas con sus fragmentos y 29 valores con sus JSON. Una cita fiel al original puede ser irrelevante para la pregunta.

El ajuste de INV_QUERY permite listar un campo de una plantilla sin indicar número de factura. Se comprobó que la consulta de importes por archivo devolviera las cuatro facturas autorizadas. El catálogo también incluye las plantillas sin campos. En el último despliegue se repitieron siete preguntas en dos conversaciones. Al cambiar entre Contracts, Authorizations y Accident Reports se obtuvieron cinco documentos de cada una. El gráfico por estado conservó las barras al limitar a 30 días y el formato circular al pasar a 7 días tras cambiar de vista. Los siete turnos tardaron entre 3,5 y 10,5 segundos.

### Visor 3D, Query y separación de tablas

En APEX 100, una cuenta temporal con acceso de lectura a dos PDF ficticios vio únicamente esos archivos en Knowledge Graph. Se verificaron los controles de zoom, encuadre, centrado, pausa, filtros y vista ampliada. Al cambiar de PDF, el visor pasó de cuatro nodos y tres relaciones a cinco nodos y cuatro relaciones. A 390 px de ancho no hubo desplazamiento horizontal de la página. Se revocó el acceso y se retiró la cuenta al terminar.

En una sesión nueva, **Run** mostró la fila del perfil `INV_QUERY_AGENT` con estado `ENABLED` antes y después de ejecutar la comprobación de registro de Select AI RAG. Ambos botones mostraron el icono verde y el tooltip **Run**. También se comprobó que **Refresh** actualiza el panel de Select AI Agent. El error de perfil reportado no se reprodujo.

La regresión de Edge comprobó al menos 12 px entre una tabla con barras horizontal y vertical y la fecha de actualización. También verificó el centrado de los gráficos al ampliar la tarjeta.
