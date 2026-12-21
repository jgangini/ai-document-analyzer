# Document Intelligence · plan maestro

Este registro reúne el trabajo de AI Document Analyzer con Oracle AI Database 26ai. Marca una tarea con [x] al verificarla, añade la evidencia a la fase y deja [ ] para el trabajo pendiente. Usa **En curso** o **Bloqueada** junto al título de fase con el motivo y el siguiente paso. Al retomar, revisa primero el estado de Git y las evidencias de la última sesión. El DDL de [INV_DATA](../database/schema.sql) es la referencia del modelo físico.

**Estado actual** · El chat de APEX 100 en desarrollo utiliza [SQL_TOOL y RAG_TOOL](#agente-nativo--alcance-del-18-12-2026). El grafo recupera páginas para preguntas documentales y la aplicación comprueba las fuentes. La [guía de Settings](tutorial.md#herramientas-de-documentos-en-settings) describe los permisos. El MCP administrado permite consultar al equipo desde Codex en desarrollo. Quedan pendientes las relaciones conceptuales y la auditoría de la conexión.

**Alcance de desarrollo actualizado el 16-12-2026**. Se puede limpiar y volver a procesar el corpus de desarrollo. Quedan retirados los requisitos de migración y convivencia con lectores anteriores. Las validaciones históricas se conservan como evidencia. Antes de repetir una carga, verificar el original, su propietario y los permisos. Conservar un punto de recuperación para la versión de desarrollo.

**Revisión del 17-12-2026** · 118 verificaciones registradas y 39 abiertas. Los recuentos incluyen pruebas históricas y tareas de distinto alcance. No representan un porcentaje de funcionalidad disponible.

| Fase | Verificadas | Abiertas | Siguiente comprobación |
| --- | ---: | ---: | --- |
| 0 · Diagnóstico y preparación | 9 | 1 | Preparar aceptación aislada y aprobar el alcance de ORDS. |
| 1 · Arquitectura y modelo | 2 | 3 | Completar el modelo de entidades y los diagramas. |
| 2 · Usuarios, grupos y dispositivos | 7 | 1 | Sincronizar bajas APEX con INV_OPERATOR. |
| 3 · Autorización documental | 10 | 1 | Verificar administración, tableros y autorización MCP. |
| 4 · Templates y clasificación | 2 | 3 | Clasificar por contenido y comprobar documentos diversos. |
| 5 · Direct Processing | 8 | 2 | Validar VLM autorizado y reintentos en la interfaz. |
| 6 · Select AI | 3 | 1 | Resolver desviaciones y repetir las conversaciones de Billing. |
| 7 · Select AI + JSON | 6 | 0 | Integración operativa. La ronda de 50 preguntas pertenece a aceptación. |
| 8 · Embeddings | 5 | 3 | Comparar proveedores y comprobar el cambio de índice sin perder cobertura. |
| 9 · Select AI RAG | 5 | 1 | Calibrar límites, solapamiento y cobertura de páginas. |
| 10 · Knowledge Graph y memoria | 3 | 4 | Extraer conceptos y medir el efecto de expandir relaciones. |
| 11 · Select AI Agent | 4 | 1 | Medir recuperación y latencia con documentos extensos. |
| 12 · Interfaz APEX | 6 | 3 | Completar auditoría, navegación a fuentes y validación de teclado. |
| 13 · MCP y Codex | 9 | 1 | Completar la auditoría de las consultas externas. |
| 14 · Aceptación en OCI | 13 | 4 | Confirmar precisión de JSON, MCP, seguridad y escala. |
| 15 · Calidad, seguridad y documentación | 17 | 5 | Validar el despliegue integrado, documentación y recuperación. |
| 16 · Despliegue | 13 | 2 | Ensayar la recuperación completa y comprobar APEX y Codex juntos. |

## 0. Diagnóstico y preparación · En curso

- [x] Identificar APEX 100, la cuenta Oracle APEX Accounts, INV_OPERATOR y las rutas separadas de Direct y Batch.
- [x] Verificar en OCI la versión 23.26.4.1.0 y las API de agentes, índices vectoriales y carga ONNX. El inventario consultado de INV_DATA tenía cero modelos ONNX.
- [x] Revisar permisos y límites de identidad. APEX autentica usuarios, INV_OPERATOR guarda rol y estado, y el MCP administrado de Autonomous requiere identidad de base o federada.
- [x] Registrar la línea base local, ejecutar preflight, pruebas del instalador y prueba Oracle Free de Select AI.
- [x] Comprobar en OCI mediante DBA_TAB_PRIVS que ADMIN puede otorgar EXECUTE sobre SYS.DBMS_CRYPTO al esquema propietario.
- [x] Consultar el diccionario desde INV_DATA en OCI. Hay un perfil activo y cero modelos en USER_MINING_MODELS. Se confirmó EXECUTE sobre DBMS_CLOUD_AI, DBMS_VECTOR, DBMS_VECTOR_CHAIN, DBMS_DATA_MINING y ORDS. No se observó EXECUTE directo o público para DBMS_CLOUD_AI_AGENT ni privilegios de creación de grafos o modelos en SESSION_PRIVS. La consulta a USER_CLOUD_AI_AGENTS devolvió ORA-00942, sin confirmar el número de agentes.
- [x] Conceder y verificar en OCI los [tres privilegios adicionales](../database/document_capabilities.sql) exclusivamente a INV_DATA, sin delegación. DBMS_VECTOR ya tiene EXECUTE público en esta base. No se concedieron roles ni privilegios sobre directorios.
- [x] Probar en OCI un recorrido de grafo, una importación ONNX y la ejecución de un equipo con una herramienta acotada. Se usaron recursos de prueba en INVOICES. No se habilitaron ORDS ni MCP.
- [x] Evaluar coste y permisos de exposición antes de publicar ORDS. [Inventario de OCI, presupuesto por volumen y límites](modelo/README.md#alcance-y-coste-de-la-publicación-de-mcp). Falta medir tokens y consumo facturado.
- [ ] Preparar respaldo, procedimiento de recuperación y entorno OCI de aceptación aislado antes de una instalación limpia.

Evidencia inicial · HEAD 1b19a557 con cambios locales anteriores. Sentrux 6364, dos reglas aprobadas. 24 pruebas de despliegue y 55 subpruebas. Oracle Free verificó contratos de consulta, conversaciones, tableros y 5.000 PDF sintéticos.

## 1. Arquitectura y modelo · En curso

- [x] Unificar la referencia de documento y versión para Direct y Batch conservando IDs, revisión, generación y plantilla histórica. Oracle Free comprobó la vista interna `INV_ACCESS_FILES` y la consulta de campos en ambas fuentes.
- [ ] Modelar originales, metadatos JSON, rutas y tipos, fragmentos, páginas, entidades, relaciones y evidencias.
- [ ] Definir índices, retención, trazas y versiones de modelos. Publicar únicamente generaciones completas.
- [x] Documentar la [reejecución desde originales y la recuperación](modelo/README.md#alta-y-reprocesamiento-en-desarrollo) de la instalación limpia.
- [ ] Actualizar el diccionario y crear los diagramas conceptual y físico editables con Diagram Design. Verificar ambos en Browser.

## 2. Usuarios, grupos y dispositivos · En curso

- [x] Conservar INV_OPERATOR como registro de operadores y APEX como autoridad de autenticación.
- [x] Crear grupos y gestionar miembros desde PL/SQL con acceso de administrador. Exigir cuentas activas para altas y admitir bajas de cuentas inactivas.
- [x] Implementar códigos de vinculación de cinco minutos, canje único, confirmación por el propietario, caducidad y revocación por dispositivo en Oracle.
- [x] Vincular dispositivos a operadores activos y retirar el acceso al desactivar una cuenta en INV_OPERATOR, incluso después de reactivarla.
- [ ] Sincronizar el bloqueo o baja de cuentas en APEX con el registro de operadores antes de habilitar credenciales externas.
- [x] Crear grupos y gestionar membresías desde Settings → Users. Comprobar altas y bajas con respuestas simuladas en Edge y permisos reales en Oracle Free.
- [x] Mostrar en Settings → Users → Groups → Effective permissions el total de PDF y ZIP completos y las vías de acceso. Oracle Free comprobó el solapamiento y la denegación a REVIEW. Edge comprobó la actualización de los totales con respuestas simuladas y después con [dos cuentas en OCI](testing.md#grupos-y-borradores-en-apex).
- [x] Mostrar dispositivos y última actividad únicamente al propietario. [Verificación de dos cuentas](testing.md#consultas-de-dispositivos-en-oci).

Evidencia · [Modelo](modelo/README.md) · [Administración](../database/users.sql) · [Vinculación](../database/mcp_devices.sql) · [Regresión SQL](../tests/sql/mcp_devices.sql). Se adoptó una vigencia inicial de 90 días desde la confirmación para la credencial del dispositivo. El código de instalación caduca a los cinco minutos aunque ya se haya canjeado.

## 3. Autorización documental · En curso

- [x] Permitir lectura al propietario y a usuarios o grupos autorizados por documento, lote, versión de plantilla o carpeta. Separar los permisos de administración de la lectura documental.
- [x] Resolver la identidad en Oracle desde el contexto APEX y denegar sesiones ausentes. Usar las vistas autorizadas para consultas por plantillas y campos.
- [x] Conservar el actor de Direct, comprobar clave y SHA-256 antes de asociar un ZIP y aislar lotes sin propietario. Probar revisiones fuera de orden, consumo único de reserva y asignación explícita auditada en Oracle Free.
- [x] Aplicar la política antes de contar y devolver importes, campos, originales y vistas previas. Bloquear descarga del ZIP completo al compartir un miembro.
- [x] Verificar que quitar una membresía invalida la conversación y la captura del tablero en la sesión existente. Reincorporar al usuario no restaura resultados antiguos.
- [x] Implementar Share para PDF de Direct y miembros de Batch y Assign batch en Users. Probar en Edge con respuestas simuladas el alta, la retirada y el restablecimiento de la confirmación al seleccionar otro lote. Comprobar en Oracle Free autorización, auditoría y rechazo de reasignaciones.
- [x] Validar en OCI dos operadores REVIEW y dos grupos. Se probaron permisos y bajas con los paquetes de APEX, dos sesiones de navegador, navegación atrás y adelante, la captura de un tablero y el rechazo de una respuesta antigua para fijar en un tablero. [Matriz y resultados](testing.md#aceptación-de-permisos-en-oci--16-12-2026).
- [ ] Probar visualmente la administración de grupos y los borradores sin guardar en la interfaz del tablero en OCI. [En Edge se comprobó por DOM](testing.md#grupos-y-borradores-en-apex) la apertura con teclado, los contadores 1 → 0 → 1, el borrador desde Monitoring y su retirada. Falta la revisión visual.
- [x] Inventariar las filas históricas en OCI. El 16-12-2026 la consulta de solo lectura encontró 10 filas en INV_BATCH sin columna de propietario y 35 en INV_PDF_TEST con actores registrados. No se leyeron contenidos.
- [x] Resolver los diez lotes históricos sin propietario. Se retiraron de la base de desarrollo en la limpieza solicitada el 17-12, sin asignarlos a una cuenta. La comprobación de propiedad sigue vigente para nuevas cargas.
- [x] Integrar la identidad del dispositivo y comprobar permisos en el equipo desde la API privada de MCP, recuperación vectorial y grafo. [Dos operadores con lectura por grupo y posterior revocación](testing.md#consultas-de-dispositivos-en-oci). La fase 13 mantiene pendiente la conexión externa.

Evidencia · [Política de lectura](../database/document_access.sql) y [prueba de acceso](../tests/sql/document_access.sql). Los derechos se suman. Retirar uno conserva cualquier otra vía autorizada. El cambio de permisos invalida conservadoramente los resultados anteriores de ese operador porque las respuestas almacenadas aún no registran todos los documentos utilizados.

## 4. Templates y clasificación · En curso

- [x] Guardar la ruta y el tipo JSON en cada campo sin trasladar la configuración de publicación al extractor. Validar la importación, la edición y el borrado de la ruta en Edge con APEX simulado.

- [ ] Añadir tipo, descripción, instrucciones de clasificación, carpeta, extracción, RAG y grafo por plantilla versionada.
- [x] Admitir plantillas sin campos con Segment document y conservar Required y Optional en Extract fields. Se verificaron texto nativo y OCR con dos identidades.
- [ ] Clasificar automáticamente por contenido y catálogo. Permitir elección manual y revisión de casos ambiguos.
- [ ] Validar facturas, pólizas, manuales y contratos con rutas configurables bajo source/documents/ y la ruta existente de Billing.

## 5. Direct Processing · En curso

- [x] Aceptar un PDF y un JSON opcional para cualquier plantilla. Verificar extensión, tamaño, UTF-8, objetos o arreglos, claves únicas y límites de estructura. Pruebas de Edge con el proceso simulado y de Oracle Free con los paquetes reales.
- [x] Conservar originales, procedencia, versión de plantilla y asociación por TEST_ID en Oracle y Object Storage. Verificar SHA-256 de los cuatro objetos de la prueba. [Modelo y recuperación de errores](modelo/README.md#metadatos-json-de-direct-processing).
- [x] Procesar en OCI las facturas escaneadas BOFE175209 y BOFE179345 con sus metadatos. Comprobar que la ausencia de lectura válida se distinga de una diferencia de valor.
- [x] Asociar importes OCR en columnas separadas y páginas giradas. [Cuatro totales correctos en OCI](testing.md#importes-ocr-en-columnas-y-páginas-giradas), dos coincidencias y dos diferencias de 123 en copias de prueba. Se comprobó el método, la página y la presencia del rectángulo de evidencia.
- [x] Conciliar en OCI un envío parcial simulado. Con el JSON verificado y `upload_unconfirmed`, el evento tardío del PDF completó la misma fila, con ETag y doce campos.
- [x] Integrar lectura nativa, OCR y respaldo VLM configurable. [Pruebas de visión](../tests/test_vision.py), [ubicación en el visor](../tests/test_preview_geometry.py) y [escaneos](../tests/test_ocr_amounts.py). En esta ronda OCI se comprobaron importes nativos y OCR.
- [ ] Acreditar una recuperación VLM en OCI con su evidencia y revisión manual cuando se autorice el envío al proveedor configurado.
- [ ] Mostrar progreso, errores y revisión en Direct Processing y Monitoring. Reintentar sin duplicar documentos ni resultados.
- [x] Probar PDF con y sin JSON y errores parciales de ambos PUT en Oracle Free. La prueba de Edge cubrió el envío sin adjunto y el adjunto en el último fragmento.
- [x] Repetir el recorrido por Events en OCI. El ZIP sintético de dos PDF entró por `INV_UPLOAD.SUBMIT_ZIP`. La generación 1 consumió la reserva, conservó al autor y produjo dos totales nativos. Estado REVIEW por campos faltantes.

## 6. Select AI · En curso

- [x] Renombrar AI Assistant en Settings a Select AI y conservar el alias QUERY-SETTINGS. Verificar el guardado con confirmación en Edge. El chat flotante conserva AI Assistant.
- [x] Ampliar las vistas y comentarios de ejecuciones, plantillas e importes. [INV_QUERY](../database/query_agent.sql) usa TEMPLATE_CONTEXT, las rutas JSON autorizadas y USER_TAB_COMMENTS para preparar el contexto. Se verificaron también las plantillas sin campos visibles para el usuario y el listado de importes por archivo de una plantilla.
- [x] Verificar planes validados y consultas parametrizadas con [Oracle Free](../tests/sql/query_agent.sql). La [regresión de Edge](../tests/test_apex_ui.py) verifica mensajes y columnas del chat en español y fechas dd-mm-yyyy HH:mm:ss.
- [ ] Verificar preguntas naturales por servicios, importes y seguimientos al cambiar de documento o período. Conservar el formato del gráfico.

## 7. Select AI + JSON · Integrado

- [x] Conservar JSON nativo, calcular la guía con JSON_DATAGUIDE por versión visible y proporcionar al modelo rutas y tipos autorizados.
- [x] Administrar desde Templates las rutas publicables, equivalencias y tipos esperados. Guardado por versión, validación en Oracle y [guía de configuración](tutorial.md#comparar-la-extracción-con-datos-del-json).
- [x] Consultar objetos y arreglos mediante SQL/JSON y JSON_TABLE respetando los permisos de cada documento. Comprobar seguimiento sin repetir el PDF y rutas indexadas en APEX.
- [x] Combinar campos del PDF y del JSON por documento en Oracle Free. Distinguir la fuente en el chat y mostrar las rutas indexadas en OCI.
- [x] Incorporar la página de extracción en el chat y señalar discrepancias y valores ausentes. [Verificación en OCI](testing.md#rutas-de-templates-y-comparación-con-ocr) de la página 1, la coincidencia, la diferencia y el total sin lectura válida.
- [x] Probar en Oracle Free dos documentos de una misma plantilla con raíz de objeto y de arreglo, tipos variables y nuevas claves. Verificar que los valores y las claves privadas quedan fuera del contexto.

## 8. Embeddings · En curso

- [x] Verificar los dos ZIP de Oracle contra el MD5 multiparte del origen y el CRC de sus entradas ONNX. Ambos incluyen LICENSE_ATTRIBUTION.txt con licencia MIT de Microsoft. Registrar revisiones y SHA-256 de los modelos en el [cargador](../scripts/load_document_model.py).
- [x] Comprobar importación y dimensiones de ambas revisiones en OCI. Se conservó Small en INV_DATA y se retiró Base después de cada ensayo.
- [x] Probar recuperación local entre español e inglés. Small acertó 4/4 y Base 3/4 en dos ejecuciones por modelo. Base confundió la vigencia de una póliza con una garantía. [Evidencia y procedimiento](testing.md#select-ai-agent-grafo-y-onnx-en-oci--16-12-2026).
- [ ] Medir precisión, latencia, memoria y coste en un corpus representativo. Investigar la confusión de Base antes de considerar su activación.
- [x] Ofrecer E5 Small local por defecto y Cohere Embed 4 de OCI Generative AI en el selector. Se verificó el modelo desde la base en Ashburn.
- [ ] Registrar proveedor, modelo, dimensiones y versión. Reindexar por separado y cambiar de índice tras verificarlo.
- [x] Distinguir destinos durante el ensayo. VECTOR_EMBEDDING usa el modelo local y RUN_TEAM usa el perfil del proveedor OCI. Solo se enviaron la solicitud sintética y el contexto de control de la prueba del agente.
- [ ] Verificar destinos y consentimiento de la configuración final antes de enviar contenido documental a un proveedor.

## 9. Select AI RAG · En curso

- [x] Instalar en INV_DATA la [recuperación privada de fragmentos](../database/document_evidence.sql) con E5 Small, consulta literal y similitud coseno. Verificar proveniencia, actualización incremental, abstención, sesión vacía y eliminación en [OCI](testing.md#evidencias-privadas-vectores-y-grafo-en-oci).
- [x] Integrar el índice con la publicación de Direct, el chat y la instalación opcional en OCI. [Procedimiento](modelo/README.md) y [pruebas de los dos PDF](testing.md#fuentes-del-chat-en-oci). El aprovisionamiento automático de Deploy Studio queda en la fase 15.

- [ ] Configurar perfil, rutas autorizadas, fragmentación, solapamiento, umbral y máximo de resultados.
- [x] Indexar texto nativo y OCR con referencias a documento, versión y página. Combinar recuperación semántica y literal. Verificado en Direct sobre los fragmentos íntegros del visor. [Alcance y pruebas](testing.md#fuentes-del-chat-en-oci).
- [x] Mostrar fuentes verificables y estado de indexación. Propagar reemplazos, bajas y cambios de acceso. Settings muestra pendientes y fallos de la cola de Direct. Se verificaron citas y acceso por grupos en [Edge](testing.md#fuentes-del-chat-en-oci) y reemplazo, ocultación y baja en la [prueba de Oracle](../tests/sql/document_evidence.sql).
- [x] Validar recuperación incremental, idempotencia y abstención en el índice de fragmentos Direct. Los ensayos sintéticos cubren el reemplazo. Dos PDF con OCR dieron 105 y 108 fragmentos y cero cambios al repetir.

## 10. Knowledge Graph y memoria · En curso

- [x] Recorrer dos aristas entre la versión, el PDF y sus fragmentos con [INV_EVIDENCE_GRAPH](../database/evidence_graph.sql). [Prueba OCI](../tests/sql/document_evidence.sql) de reemplazo, ocultación y pérdida de acceso sin copiar permisos al grafo.

- [ ] Extraer entidades, conceptos, descripciones, alias y relaciones dirigidas sin depender del dominio. Conservar confianza y evidencia.
- [x] Crear [INV_DOCUMENT_GRAPH](../database/document_graph.sql) con un salto del PDF visible a la versión de extracción. En OCI, GRAPH_TABLE devolvió 1, 2, 1 y 0 documentos al consultar como propietario, recibir una lectura por grupo, perderla y desactivarse. El ensayo usó una sesión APEX de prueba y una transacción revertida. Oracle Free verificó también miembros de ZIP.
- [ ] Extender las relaciones a conceptos y evidencias. Limitar saltos y resultados y volver a validar permisos por nodo y relación al añadir cada ruta.
- [ ] Ordenar evidencias híbridas, resolver duplicados y distinguir contradicciones y sustituciones entre versiones.
- [x] Usar el historial de Oracle para el seguimiento en el hilo autorizado. [Decisión y límites](modelo/README.md#memoria-del-equipo).
- [ ] Medir precisión y latencia con y sin expansión del grafo sobre el mismo corpus.

## 11. Select AI Agent · En curso

- [x] Enrutar las preguntas con Select AI y generar SQL con una lista de objetos restringida.
- [x] Verificar conteo y seguimiento con los cinco nombres de archivo de prueba.
- [x] Integrar el grafo de evidencias con la herramienta nativa RAG_TOOL y exigir permiso por consulta.
- [x] Rechazar comparaciones con documentos sin fuente y validar las citas frente a los originales.
- [ ] Medir precisión de recuperación y latencia con archivos de más páginas.

### Agente nativo · alcance del 18-12-2026

El chat ejecuta mediante DBMS_CLOUD_AI_AGENT.RUN_TEAM el equipo fijado al crear la conversación. Cada turno valida su disponibilidad y el acceso del operador. La memoria solo usa turnos del mismo equipo dentro del hilo. El agente usa la pregunta, los tipos visibles y el contexto del hilo para elegir INV_CHAT_SQL o INV_CHAT_GRAPH_RAG. Si no usa ninguna herramienta, el chat solicita una aclaración. SQL_TOOL genera una propuesta con showsql. El validador de [INV_NATIVE_AGENT](../database/native_agent.sql) reconstruye una consulta de una sola vista autorizada y admite una nueva propuesta si la primera no cumple. El chat muestra hasta 50 filas.

Para contenido documental, si el usuario aporta un nombre o identificador de archivo y hay una sola coincidencia visible, INV_CHAT_GRAPH_RAG puede resolverla directamente. Las selecciones que requieren filtros usan SQL_TOOL antes de recuperar pasajes. INV_DOCUMENT_EVIDENCE encuentra páginas pertinentes. GRAPH_TABLE recorre los fragmentos relacionados en INV_EVIDENCE_GRAPH bajo los permisos del operador. Para resúmenes se expande el documento. RAG_TOOL trabaja sobre esas páginas y devuelve referencias que Oracle resuelve a archivo y página. Esta implementación de GraphRAG usa SQL/PGQ y Select AI RAG. No instala DBMS_AI_GRAPHRAG ni infiere relaciones semánticas entre documentos.

[Instalación](modelo/README.md#agente-nativo-en-autonomous) · [Resultados de los cinco contratos](testing.md#contratos-con-select-ai-rag). Ante un fallo se informa que la consulta está indisponible. Solo existe una ruta de ejecución del asistente.

## 12. Interfaz APEX · En curso

- [x] Comprobar en [APEX 100](testing.md#apex-y-recuperación-en-oci) el árbol de Team → Agent → Task → siete herramientas, sus rutas y la guía Query de Select AI RAG. Verificar los controles de Monitoring, plantillas, Direct, Extraction, Users y la eliminación de tableros.

- [x] Publicar en APEX 100 y comprobar con dos roles las entradas de Settings para [Select AI RAG, Select AI Agent, Knowledge Graph y MCP Server](tutorial.md#herramientas-de-documentos-en-settings). Las dos primeras requieren ADMIN. Las demás admiten REVIEW. Se conservan los controles de grupos y permisos en Users.
- [ ] Completar Audit y verificar las pantallas de gestión de permisos con identidades de prueba en OCI.
- [x] Reutilizar controles y colores de APEX en las cuatro páginas. Contrastar las fuentes APEXLang de HTML, JavaScript y procesos con el export mediante [pruebas de despliegue](../tests/test_deployment.py). La revisión fue por DOM y medidas de diseño.
- [x] Incorporar el panel derecho Query a Select AI, con el perfil, modelo guardado y ejemplos de SQL para perfiles, permisos e importes. Verificar en Edge la disposición lateral y el ajuste a 320 px.
- [x] Ampliar Query con los pasos del equipo, herramientas, privilegios, tiempos y diagnóstico sin secretos. Se verificaron en APEX 100 las 21 comprobaciones de lectura de Select AI, Select AI RAG y Select AI Agent con resultados en el panel, etiquetas de objetos Oracle y desplazamiento al abrir el último paso.
- [x] Mostrar el grafo 3D de documentos autorizados junto al chat, resaltar las relaciones de cada respuesta y conservar el detalle desplegable de fuentes. Confirmar los PDF del resultado con dos usuarios en el [recorrido final](testing.md#recorrido-final-por-las-pantallas-publicadas).
- [ ] Permitir recorrer conceptos relacionados y abrir la página de evidencia desde el grafo.
- [ ] Verificar teclado, diseño adaptable, cambios de modo, tablas y tableros en Browser.

## 13. MCP y Codex · En curso

La [guía de MCP Server](tutorial.md#herramientas-de-documentos-en-settings) describe la conexión directa al servidor administrado de Oracle. La cuenta de base de datos es individual. El operador aprueba la vinculación y puede revocarla en APEX. El conector privado para Windows sigue disponible como alternativa.

- [x] Verificar emisión, canje, aprobación, resolución del operador y revocación en Oracle Free. Rechazar sesiones inválidas, huellas incorrectas y aprobaciones de terceros.
- [x] Verificar vencimiento y canje concurrente. [Dos sesiones SQL*Plus](../scripts/prove_select_ai.py) presentaron el mismo código sintético y solo una pudo canjearlo.
- [x] Emitir código en APEX 100, canjearlo usando la API interna, aprobar la huella en Edge y revocar el dispositivo con ADMIN y REVIEW. Cada cuenta vio solo su propio registro. [Prueba y límites](testing.md#settings-en-apex-100).
- [x] Probar la primera consulta autorizada y su rechazo al revocar el dispositivo durante una conversación. [Prueba de la interfaz interna](testing.md#consultas-de-dispositivos-en-oci) con dos usuarios.
- [x] Habilitar el [MCP administrado](modelo/README.md#mcp-administrado-de-oracle) en desarrollo con las restricciones de red existentes. Usar SQLcl para vincular la cuenta y evitar un servicio ORDS adicional.
- [x] Implementar el conector local de Codex para Windows, resguardo de la credencial y comprobación de conexión.
- [x] Añadir comandos y un prompt de instalación copiable con el equipo elegido en Settings → MCP Server para usuarios habilitados, confirmación del dispositivo y revocación. Mantener la configuración global bajo administración.
- [x] Exponer solo la consulta del equipo por stdio. Verificar descubrimiento y consulta real desde Codex con dos usuarios.
- [ ] Completar la auditoría de identidad, dispositivo, resultado y duración antes de extender el servicio fuera de desarrollo.
- [x] Simular en [Oracle Free](../tests/sql/mcp_devices.sql) la pérdida de respuesta tras el canje, cancelar el registro pendiente y volver a vincular con un nuevo código. Se rechazaron el código y la credencial inicial.

## 14. Aceptación en OCI · En curso

- [x] Verificar denegación sin sesión y sin permisos, permisos superpuestos, acceso a originales y visibilidad parcial del ZIP con dos operadores REVIEW. Validar en dos contextos de Edge el inicio de sesión, Monitoring, navegación al PDF compartido y rechazo de campos del PDF privado.

- [x] Verificar en OCI la ruta INV_QUERY_HISTORY con dos operadores y dos grupos. Diez consultas de conteo y campos dieron los resultados esperados en sesiones APEX de base de datos antes de aislar la ejecución de RUN_TEAM. A conservó 5 PDF por su permiso individual y B pasó de 4 a 2. Se rechazaron ambos hilos cruzados y los hilos anteriores a la revocación.
- [x] Comprobar en APEX 100 el conteo y el seguimiento con los cinco contratos, además de las [citas documentales](testing.md#contratos-con-select-ai-rag).
- [x] Ejecutar [50 preguntas de Billing](testing.md#regresión-del-equipo-de-consultas-del-16-12-2026) con seis sesiones. En la ronda aislada acertaron 44 de 50, incluidos 34 de 40 seguimientos. Tres tardaron más de 45 s.
- [ ] Resolver los fallos de disponibilidad, la ambigüedad del importe y la selección del prefijo. Repetir las diez conversaciones y comparar con la misma carga.
- [x] Verificar [JSON de Direct Processing en OCI](testing.md#json-de-direct-processing-y-select-ai-agent) con dos operadores, dos grupos y nueve preguntas desde Edge. Cuatro intentos cruzados sin acceso devolvieron cero filas, los dos hilos quedaron invalidados al revocar y las nueve llamadas quedaron registradas en QUERY_METADATA.
- [x] Repetir los nueve casos con el formulario final v17 y dos cuentas nuevas. Mediana de 8,300 s y máximo de 11,265 s. Cero consultas por encima de 45 s en ambas rondas.
- [x] Probar las comparaciones en APEX 100 con dos usuarios y dos grupos. La ronda final verificó 10 de 10 consultas, máximo 26,722 s, cuatro denegaciones sin filas y dos historiales invalidados. [Resultados e intentos previos](testing.md#rutas-de-templates-y-comparación-con-ocr).
- [x] 50 preguntas de JSON variable. [Dos esquemas, seis sesiones y dos cuentas](testing.md#json-con-estructuras-variables-en-oci). 46/50, cuatro preguntas ambiguas y ninguna sobre 45 s. No alcanza la meta del 95 %. El ensayo anterior de rutas iguales obtuvo 43/50.
- [x] Validar las respuestas generativas y las citas de los [cinco contratos](testing.md#contratos-con-select-ai-rag). Falta medir precisión sobre otros tipos documentales.
- [x] 50 preguntas de relaciones entre documentos por versión de plantilla. 49/50 en la [serie inicial](testing.md#cuatro-series-con-seis-sesiones).
- [x] 50 preguntas de memoria y cambios de contexto. 50/50, incluidos 40 seguimientos, en la [serie inicial](testing.md#cuatro-series-con-seis-sesiones).
- [ ] 50 preguntas combinadas y desde MCP. [50/50 en la API privada](testing.md#consultas-de-dispositivos-en-oci) con dos dispositivos y dos operadores. Falta la ejecución desde un cliente MCP por el transporte publicado.
- [x] Usar seis sesiones paralelas y lenguaje natural en las [cuatro series del chat](testing.md#cuatro-series-con-seis-sesiones). Contrastar con Oracle y registrar por separado primer intento y reintentos, precisión, mediana, P90, P95, máximo y casos de más de 45 s.
- [x] Contrastar Select AI y Oracle con permisos individuales y de grupo. Antes de retirar membresías se contaron 5 y 4 PDF. Después A conservó 5 por el permiso individual y B pasó a 2. Al reingresar, B recuperó 4 sin recuperar el historial revocado.
- [ ] Verificar inyección desde documentos, revocación de sesiones y evidencias en los nuevos canales.
- [ ] Comparar 100, 1.000 y 10.000 documentos sintéticos, coste, consumo, modelos y efecto del grafo antes de ampliar capacidad.

Metas de aceptación · precisión ≥ 95 %, P95 inferior a 45 s, cero accesos cruzados, cero duplicados por reproceso y evidencia verificable para todas las respuestas documentales.

## 15. Calidad, seguridad y documentación · En curso

- [x] Revisar con Thermos el extractor de importes. Corregir la confusión con cabeceras, los valores en competencia y los umbrales de proximidad al girar. Pasaron 149 pruebas, 163 subpruebas y se omitieron 9 en Windows.

- [x] Compilar los paquetes sobre esquema limpio, repetir el DDL y probar la actualización desde el esquema anterior de tablas en singular en Oracle Free. Pasaron 25 pruebas del instalador y 55 subpruebas.
- [ ] Probar instalación limpia integrada, regresiones y recuperación de fallos en el entorno de aceptación.
- [ ] Actualizar instalación de Deploy Studio, tutorial, modelo y arquitectura.
- [ ] Documentar configuración de agentes, herramientas, ONNX, RAG y conexión desde Codex.
- [x] Revisar la primera entrega con Thermos. Corregir delimitadores de paquetes en el instalador y revalidar al administrador al obtener el bloqueo de acceso. Repetir [pruebas de despliegue](../tests/test_deployment.py) y regresiones locales.
- [x] Revisar la autorización con Thermos. Corregir y probar la invalidación de resultados al ocultar, la importación tras revocar y la asignación del ZIP cuando llega antes otra revisión de la misma clave.
- [x] Ejecutar las [pruebas locales](testing.md) de esta entrega. Oracle Free aprobó instalación y actualización desde el esquema anterior. Python registró 137 pruebas y 117 subpruebas aprobadas, con 9 omitidas por requerir shell POSIX. La prueba del chat ahora espera el final de la transición de conversaciones. Un fallo intermitente de foco en la cabecera no se reprodujo en la ejecución final.
- [ ] Repetir Thermos sobre las siguientes entregas y resolver hallazgos antes de publicarlas. En esta ronda se revisaron la recuperación de fragmentos y el grafo del chat. Se corrigieron permisos del trabajo, aislamiento de los filtros de seguimiento y referencias de plantilla. La revisión no cubre el transporte MCP. Las dos revisiones independientes de la recuperación detectaron filtros heredados, privilegios del trabajo de indexación y referencias de plantilla sin PDF. No se midió ahorro de tiempo ni de tokens.
- [x] Ejecutar postflight de la primera entrega. Graphify actualizó el grafo y la wiki. Sentrux aprobó ambas reglas y el control de regresiones, con puntuación de 6364 a 6366 y cero ciclos.
- [x] Ejecutar postflight de autorización. Graphify actualizó el grafo y la wiki. Sentrux pasó ambas reglas, de 6366 a 6367 y cero ciclos. Los archivos APEXLang no están cubiertos por Graphify. Las pruebas de controles y las regresiones SQL se ejecutan por separado.
- [x] Validar la integración del equipo en Oracle Free con dobles de proveedor y Scheduler. Pasaron los contratos SQL y la regresión de 5.000 documentos. La suite Python pasó 142 pruebas y 127 subpruebas, con 9 omitidas.
- [x] Validar metadatos en Oracle Free sobre una instalación limpia y dos esquemas históricos con y sin configuración de extracción. Verificar que la migración conserva los documentos sin inventar adjuntos y que el equipo rechaza una ruta incompatible. La suite Python pasó 142 pruebas y 127 subpruebas, con 9 omitidas.
- [x] Ejecutar postflight de JSON. Separar la gestión del adjunto de la transferencia del PDF tras el aviso de complejidad. Graphify actualizó el grafo y 76 artículos. Sentrux aprobó las dos reglas y pasó de 6367 a 6373, sin ciclos.
- [x] Comprobar [las comparaciones](../tests/sql/metadata_comparison.sql) en Oracle Free con 10 filas, seis resultados, rutas privadas y revocación. Pasaron las dos migraciones y la suite con 143 pruebas y 127 subpruebas, con 9 omitidas.
- [x] Separar la validación de pasos JSON y la presentación de comparaciones tras detectar otra función compleja. Sentrux pasó de 6373 a 6377 sin ciclos.
- [x] Actualizar Graphify y verificar Sentrux tras el cambio de importes y evidencias. Pasaron las dos reglas y el control de regresiones, de 6377 a 6382, sin ciclos. La cobertura del análisis estático excluye los archivos sin seguimiento.
- [x] Repetir los controles tras publicar las cuatro páginas de Settings. Graphify actualizó el mapa y la wiki con cobertura parcial de SQL y APEXLang. Sentrux pasó las dos reglas y el control de regresiones de 6377 a 6385 sobre 105 archivos registrados. Edge y Python dieron 151 pruebas y 167 subpruebas aprobadas, 9 omitidas. Se validó además la instalación limpia en Oracle Free.
- [ ] Repetir los controles de arquitectura en las siguientes entregas. En la integración actual del chat se ejecutaron Graphify y la exportación de la wiki. Sentrux comprobó las dos reglas y mantuvo 6385 y cero ciclos en 105 archivos registrados. El análisis no cubre los archivos sin seguimiento y Graphify omitió APEXLang. La suite local pasó 151 pruebas y 170 subpruebas, con 9 omitidas. Pasaron también las regresiones de Oracle Free. [Validaciones de dispositivos y APEX](testing.md#consultas-de-dispositivos-en-oci).
- [x] Validar permisos efectivos en Oracle Free sobre instalación limpia y migración con vistas anteriores y un lote sin asignar. Python registró 137 pruebas y 117 subpruebas aprobadas y 9 omitidas en Windows.
- [x] Ejecutar postflight de permisos efectivos. Graphify actualizó el grafo y 64 artículos de la wiki. Sentrux aprobó ambas reglas y el control de regresiones, 6367 antes y después, sin ciclos.
- [x] Validar capacidades opcionales en Oracle Free y OCI. Tras corregir la espera de foco en la prueba de Edge, la suite completa pasó con 141 pruebas, 125 subpruebas y 9 omitidas. Graphify actualizó el grafo y la wiki. Sentrux aprobó ambas reglas y el control de regresiones sin ciclos (6367). El ensayo externo de precisión de Base se registra aparte en la fase 8.

## 16. Despliegue · En curso

- [x] Dejar una [demostración reproducible en OCI](testing.md#recorrido-final-por-las-pantallas-publicadas) tras la limpieza. Siete ejecuciones sintéticas de MED-TEST y dos escaneos ficticios del administrador aportan 573 fragmentos locales. La plantilla de ejemplo 195 mantiene su propia carpeta. Billing 162 sigue siendo la predeterminada.

- [x] Instalar [INV_AI_CONSOLE](../database/ai_console.sql) y publicar las páginas 16 a 19 con autorización en APEX y en Oracle. Verificar en dos contextos de Edge las rutas y los roles. El módulo de recuperación y el modelo local se instalaron en OCI de forma separada al instalador base.

- [x] Activar `ocr-899831e6d025` en la Function. Comprobar [cuatro escaneos, un ZIP y recuperación por Events](testing.md#importes-ocr-en-columnas-y-páginas-giradas). Desplegar el módulo privado de evidencias y su grafo.

- [x] Desplegar mapeos y comparaciones en INV_DATA y APEX 100 tras respaldo y ensayo temporal. Validar el export con editor v14 y visor v19, la concesión de lectura de la vista protegida, los cinco cuerpos de paquete y Billing activa en su versión original. Confirmar recuentos históricos, cero objetos inválidos y retirada de usuarios, grupos, sesiones, plantillas y archivos de prueba con verificación SHA-256.

- [x] Respaldar APEX y 34 definiciones de INV_DATA, ensayar la importación temporal y retirarla. Migrar INV_DATA, instalar APEX 100 y activar la Function con digest `sha256:f83deefcc95e…`. Sin objetos inválidos ni conexiones proxy residuales. La prueba de integración sin lote real devolvió el estado esperado. Se conservaron 35 cargas directas, 10 lotes, 317 documentos de lote, 3.793 resultados y dos tableros.

- [x] Retirar cuentas, sesiones, grupos y documentos sintéticos de las dos ejecuciones. Confirmar los recuentos originales, cero lecturas sin sesión y cero permisos de INV_APEX sobre las tablas de INV_DATA.
- [x] Confirmar después del ensayo de capacidades que solo INV_DATA recibió los tres permisos previstos. Se conservaron los recuentos históricos y quedaron cero objetos inválidos, proxies de INV_DATA y componentes temporales del equipo. El grafo de versiones y el modelo Small permanecen instalados. No se modificaron APEX, la Function ni el perfil del chat durante esta fase.
- [x] Respaldar el cuerpo de INV_QUERY y contrastarlo con la fuente antes de activar el equipo. Ensayar con una copia temporal en OCI. Actualizar solo el cuerpo del paquete de chat y verificar su compilación.
- [x] Verificar en OCI los cuerpos de INV_QUERY e INV_NATIVE_AGENT contra la fuente. Retirar operadores, sesiones, grupos y datos de prueba. Confirmar recuentos históricos, cola vacía, cero objetos inválidos en INV_DATA y ausencia de permisos directos sobre los objetos de enrutamiento.
- [x] Respaldar y ensayar el export de APEX antes del cambio de JSON. Actualizar APEX 100, INV_DATA y la lista de herramientas sin nuevos permisos. Confirmar los cuatro cuerpos de paquete, cola vacía, cero objetos inválidos y cuentas y archivos de prueba retirados.
- [x] Confirmar en OCI las 18 llamadas a QUERY_METADATA de las dos rondas, la retirada de las ocho versiones sintéticas de Object Storage tras comprobar su SHA-256 y la ausencia de cuentas, sesiones y solicitudes de prueba pendientes.
- [ ] Probar la recuperación y repetir el despliegue progresivo para las fases pendientes.
- [x] Verificar en APEX 100 con dos cuentas temporales la carga de PDF y JSON, la reindexación, el cambio de permisos de lectura en Knowledge Graph y Select AI RAG y diez turnos correctos del chat. Tras el fallo de importación, restaurar el diálogo del respaldo y comparar el bloque reexportado.
- [ ] Verificar extremo a extremo con identidades reales de prueba desde APEX y Codex antes de publicar.
- [x] Entregar el balance por fase con [pruebas, límites y pendientes](testing.md#settings-en-apex-100). La aceptación integral de los canales externos permanece abierta.

## Referencias

- [Identidad APEX](https://docs.oracle.com/en/database/oracle/apex/26.1/aeadm/managing-users-in-a-workspace.html) · [MCP administrado](https://docs.oracle.com/en-us/iaas/autonomous-database-serverless/doc/use-mcp-server.html) · [ORDS](https://docs.oracle.com/en/database/oracle/oracle-rest-data-services/26.3/orddg/ORDS-reference.html) · [Codex MCP](https://learn.chatgpt.com/docs/extend/mcp)
- [Select AI Agent](https://docs.oracle.com/en-us/iaas/autonomous-database-serverless/doc/dbms-cloud-ai-agent-package.html) · [JSON](https://docs.oracle.com/en/database/oracle/oracle-database/26/adjsn/) · [Select AI RAG](https://docs.oracle.com/en-us/iaas/autonomous-database-serverless/doc/select-ai-retrieval-augmented-generation.html) · [ONNX](https://docs.oracle.com/en/database/oracle/oracle-database/26/vecse/import-pretrained-models-onnx-format-vector-generation-database.html)
- [Property Graph](https://docs.oracle.com/en/database/oracle/property-graph/) · [Oracle AI Agent Memory](https://blogs.oracle.com/developers/whats-new-in-oracle-ai-agent-memory-graph-aware-retrieval-image-memory-and-enterprise-controls)
