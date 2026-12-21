# Plan de Select AI y Settings en AI Document Analyzer

Objetivo de esta fase: implementar y verificar en local. La activación en Autonomous Database y las pruebas de despliegue se reservan para una fase posterior.

## Punto de partida verificado

- [x] Confirmar que la aplicación usa APEXLang 26.1 y que Deploy Studio aplica los scripts de base e importa `apex/f100.sql`. Se mantendrán sincronizados el árbol APEXLang y el export SQL. [Versión APEXLang](../apex/app/.apex/apexlang.json) · [Instalador](../deploy/hooks/post_apply.py)
- [x] Trazar el guardado del modelo desde `SAVE_VISION_SETTINGS` hasta `INV_EXTRACTION_SETTING`. El flujo ya contempla un modelo que sale del catálogo. El síntoma también puede deberse a un fallo de guardado, a un export distinto del código editable o a una lectura de otro entorno. Falta reproducirlo para identificar la causa. [Settings](../apex/app/pages/p00010-settings.apx) · [API](../database/api.sql)
- [x] Inventariar el esquema actual. Monitoring y Direct Processing usan rutas de persistencia distintas. Templates y Template fields usan `INV_TEMPLATE` e `INV_FIELD`. `INV_SETTINGS` guarda datos de la instalación y `INV_EXTRACTION_SETTING` guarda la selección de extracción. [DDL actual](../database/schema.sql)
- [x] Verificar el identificador `xai.grok-4.7` y su disponibilidad documentada como modelo bajo demanda en OCI, incluido Ashburn. Oracle muestra el patrón Select AI con Grok, pero su ejemplo usa Grok 4.3. La inferencia con 4.7 y la identidad del despliegue queda por comprobar. OCI reenvía las solicitudes a infraestructura de xAI. [Modelo](https://docs.oracle.com/en-us/iaas/Content/generative-ai/x-ai-grok-4-7.htm) · [Regiones y procesamiento](https://docs.oracle.com/en-us/iaas/Content/generative-ai/xai-grok-regions.htm) · [Ejemplos Select AI](https://docs.oracle.com/en/database/oracle/oracle-database/26/selai/use-select-ai-ai-providers.html)
- [x] Consultar el grafo existente y revisar los scripts de Sentrux. El proyecto tiene una línea base y un gate estructural. Todavía carece de reglas locales de Sentrux. [Preflight](../scripts/arch-preflight.ps1) · [Postflight](../scripts/arch-postflight.ps1)

## 1. Corregir Settings de extracción

- [x] Reproducir la pérdida de la selección con un catálogo caído. Separar ambas lecturas. Chromium comprueba confirmación, recarga y error del catálogo. Oracle Free confirma que se conserva el modelo al entrar en otra sesión.
- [x] Cambiar el título a **Extraction Settings**. Mantener controles separados para modelo, activación de DocVLM e instrucciones, con estados de carga y error.
- [x] Guardar preferencias en una sola operación. Cubrir confirmación externa, cancelación, prompt vacío, tildes, varias líneas y rechazo de una actualización inválida sin cambiar el modelo.
- [x] Combinar las instrucciones con los campos de la versión de plantilla. Conservar evidencia y validación. Oracle Free comprueba el prompt registrado al reabrir un ZIP, reclamar un PDF y registrar una ejecución posterior.
- [x] Sincronizar los callbacks del árbol APEXLang y el export SQL.

## 2. Homologar el modelo de datos

| Módulo | Tabla | Grano |
| --- | --- | --- |
| Monitoring | `INV_MONITORING` | Una revisión de archivo ZIP. La vista de consultas agrega los PDF directos visibles para el usuario. |
| Direct Processing | `INV_PROCESSING` | Una extracción directa por PDF. `INV_RUN` conserva la extracción de lotes por documento y generación. |
| Templates | `INV_TEMPLATES` | Una versión de plantilla. |
| Template fields | `INV_TEMPLATE_FIELDS` | Un campo por versión y clave. |
| Settings | `INV_SETTINGS` | Instalación. Las preferencias y los prompts viven en `INV_EXTRACTION_SETTING` e `INV_QUERY_SETTING`. |
| Users | `INV_OPERATOR` | Acceso y rol de una cuenta APEX. |

- [x] Inventariar claves, restricciones, índices y escritores. Documentar los datos canónicos, cachés, proyecciones y evidencia histórica.
- [x] Homologar los nombres físicos mediante renombres reejecutables. Preservar claves compuestas, versiones, resultados y decisiones. Verificar instalación limpia, actualización desde la última release y reejecución en Oracle Free.
- [x] Añadir comentarios de negocio en Oracle. Actualizar el diccionario, el ERD y la arquitectura en tema oscuro. Ambos HTML pasan las comprobaciones automatizadas de Archify. [Modelo](modelo/README.md) · [Arquitectura](arquitectura/README.md)
- [x] Probar las vistas de consulta sobre los datos canónicos. Comparten los estados de Monitoring, aíslan los PDF directos por usuario y agrupan importes por moneda.
- [x] Medir el conteo de Monitoring con 5.000 PDF sintéticos. Oracle Free mantuvo el aislamiento de usuarios y el plan incluyó un `INDEX RANGE SCAN` de `INV_TEST_ACTOR_IX` en el acceso directo.

## 3. Preparar Select AI y el Agente de Consultas

- [x] Preparar un perfil opcional con OCI, `xai.grok-4.7`, identidad de recursos, región explícita y una lista cerrada de vistas. Incluir sus comentarios de negocio en el prompt de interpretación. [Atributos del perfil](https://docs.oracle.com/en-us/iaas/autonomous-database-serverless/doc/dbms-cloud-ai-package.html)
- [x] Autorizar en Oracle por usuario y rol. APEX usa el paquete y recibe resultados acotados. El modelo devuelve filtros estructurados y Oracle ejecuta consultas fijas de solo lectura. El proveedor recibe pregunta, instrucciones, glosario y filtros anteriores. Las filas y la evidencia permanecen en Oracle y APEX.
- [x] Usar `DBMS_CLOUD_AI.GENERATE` con perfil y acción explícitos. Verificar con un proveedor simulado que el prefijo `SELECT AI` en la pregunta no altere la acción. La activación exige confirmación administrativa.
- [x] Aislar la memoria por identidad, rol y sesión APEX. Conservar los últimos filtros validados con expiración y reinicio. Verificar que una solicitud en curso no reponga filtros borrados.
- [x] Mostrar resultados y filtros en el chat, con estados de carga, vacío, error y ambigüedad.
- [x] Mostrar totales y conteos agrupados como barras, pastel o tabla. Exponer el `SELECT` parametrizado que sustenta cada respuesta. El modelo propone filtros y una presentación, y el paquete elige la sentencia entre tres consultas definidas en el código.
- [x] Probar preguntas sintéticas en español sobre conteos, estados, períodos, origen, importes por moneda y continuidad de sesión.
- [ ] Completar el corpus de aceptación con plantillas, generaciones, abstenciones y concurrencia bajo carga. Medir precisión y latencia con Grok real y establecer el umbral de aceptación.

## 4. Ordenar el menú de APEX y agregar usuarios

- [x] Crear **Settings → Extraction, Query Agent, Users**. Agregar acceso al chat para operadores autorizados y un prompt configurable para el agente.
- [x] Agregar un botón flotante para abrir el chat en las páginas autorizadas. La vista previa de Browser usa los controles de la aplicación y respuestas sintéticas.
- [x] Concentrar **AI Assistant** en el botón flotante. Permitir ampliar el panel al área de trabajo, minimizarlo y recuperar hasta 20 interacciones de la colección de la sesión APEX, limitadas al usuario y a su nivel de acceso.
- [x] Usar Monitoring como referencia para la tabla de usuarios, búsqueda, estados y acciones. Mantener autenticación nativa de APEX y acceso en `INV_OPERATOR`.
- [x] Exigir roles de administrador de la aplicación y del workspace para crear cuentas. Usar contraseña por petición con cambio inicial. Proteger al último administrador y comprobar la desactivación. El alta puede habilitarse al designar un administrador inicial en Deploy Studio.
- [x] Validar APEXLang 26.1 en SQLcl. Comprobar paridad del export con los bloques JavaScript, CSS, HTML y PL/SQL de las páginas nuevas y actualizadas.
- [ ] Verificar la importación real del export, el alta nativa y el cambio inicial de contraseña en APEX.
- [ ] Verificar la colección del historial en APEX con dos ventanas de la misma sesión, otra sesión aislada y un reinicio mientras una consulta está pendiente.

## 5. Preparar Deploy Studio y cerrar la revisión local

- [x] Ejecutar preflight y gate Sentrux. Aplicar las dos reglas de separación entre la Function y el instalador. Comparar la candidata completa con la última release. Regenerar el grafo y la wiki de Graphify.
- [x] Integrar orden de SQL, migraciones, permisos de consulta y perfil opcional. Validar el manifiesto con el contrato local del portal y la política IAM con Terraform simulado. La modalidad de IAM reutilizado conserva sus políticas externas.
- [x] Pasar la suite de Python y Chromium, Oracle Free y Terraform con proveedor simulado. Los fixtures usan datos sintéticos.
- [x] Revisar la candidata local de publicación. La comprobación de 140 archivos cubrió credenciales y referencias al cliente.
- [x] Completar dos revisiones Thermo. Corregir el alta inicial de usuarios, la salida del compartimento, los estados incoherentes, la configuración de reintentos y el reinicio concurrente del chat.
- [ ] Verificar el ciclo de instalación, reintento y retirada desde Deploy Studio en un entorno autorizado. Incluye perfil regional, permisos efectivos, tiempos máximos de consulta e inferencia sintética de Grok 4.7.
- [ ] Comprobar la imagen de release cuando se construya el siguiente artefacto publicable.

| Evidencia local | Resultado |
| --- | --- |
| Python y Chromium | 123 pruebas aprobadas, 9 omitidas y 108 subpruebas aprobadas |
| SQLcl 26.1.2 | Árbol APEXLang válido |
| Oracle Free | Instalación limpia, actualización, reejecución, persistencia, permisos y proveedor simulado |
| Terraform y contrato de Deploy Studio | 27 pruebas aprobadas con proveedor simulado. Contrato del portal válido en local |
| Sentrux | 2 reglas aprobadas y gate sin degradación, de 6354 a 6356 |
| Graphify | Grafo y wiki regenerados |
| Archify | ERD y arquitectura oscuros aprobados en la validación automatizada |

El navegador integrado bloqueó la apertura interactiva de los HTML locales. Los enlaces de procedencia de Archify corresponden al snapshot local de esta revisión.

La aceptación pendiente requiere el entorno previsto. Esta fase no aplicó cambios en OCI ni publicó una release.

## Publicación de Dashboards y pruebas del asistente

En el entorno SURA se respaldó la aplicación 100 y se importaron de forma selectiva las páginas y componentes de Dashboards y Query Agent. Las vistas de consulta se adaptaron a los nombres de tabla de la instalación existente. Los tableros **Prueba · Ejecuciones** y **Prueba · Calidad** se guardaron con diez visualizaciones cada uno. La revisión en navegador verificó la selección tras recargar, el desplazamiento vertical y la ausencia de la barra horizontal.

El proveedor del chat quedó inicialmente desactivado hasta confirmar el acceso de la base a Grok 4.7 en OCI Ashburn. Se guardó una versión inicial de las instrucciones en español y se verificó que la interfaz conserva la consulta con tildes, signos, paréntesis y emoji cuando el proveedor está desactivado.

Cuando el perfil esté habilitado, compara los filtros y agregados devueltos por las consultas operativas con los del tablero. Repite los casos afectados después de cada edición de las instrucciones en Settings → Query Agent.

| Pregunta en español | Resultado esperado |
| --- | --- |
| ¿Cuántas ejecuciones se completaron en los últimos 30 días? 📊 | Conteo de ejecuciones, estado completado y ventana de 30 días. |
| ¿Y en los últimos 7 días? | Mismos filtros en la misma conversación con ventana de 7 días. |
| Muéstrame los PDF directos por «estado» (últimos 30 días), en pastel. | Origen Direct, agrupación por estado y gráfico de pastel. |
| Cuenta los documentos procesados de lotes ZIP por estado, en una tabla. | Conteo de documentos, origen Batch, agrupación por estado y tabla. |
| ¿Cuánto sumó qa_amount en los últimos 30 días? ($ / €) | Importe agrupado por moneda. Si no hay filas, muestra un resultado vacío. |
| ¿Cuántas ejecuciones quedaron pendientes? | Solicita aclarar qué estado significa «pendientes». |
| ¿? ! @ # % $ € 📊 | Solicita una pregunta operativa sin inventar filtros. |

### Pruebas en APEX con Grok 4.7

El 12 de diciembre de 2026 se habilitó Select AI con el perfil de **Grok 4.7** en INVOICES y se activó el asistente en Settings. Se cargaron cinco PDF sueltos y el ZIP de cien documentos de la carpeta de pruebas. Los cinco PDF finalizaron y el ZIP registró los cien documentos con estado de revisión. El PDF rasterizado requirió volver a procesar la versión original que ya estaba en el almacenamiento.

| Caso comprobado | Resultado |
| --- | --- |
| ¿Cuántas ejecuciones se completaron en los últimos 30 días? 📊 | 20, confirmado en Oracle. |
| ¿Y en los últimos 7 días? | Conservó el estado completado, cambió el período a 7 días y devolvió 20, confirmado en Oracle. |
| Muéstrame los PDF directos por «estado» (últimos 30 días), en pastel. | El prompt inicial eligió documentos. El refinamiento eligió ejecuciones y presentó el gráfico de pastel. |
| ¿Y en tabla? | Conservó la métrica, el origen, la agrupación y el período al cambiar la presentación a tabla. |
| ¿Cuántos documentos contienen los lotes ZIP en revisión? (#) | 100, confirmado en Oracle. |
| ¿? ! @ # % $ € 📊 | Pidió una consulta operativa. |
| Refresh en ambos tableros de prueba | Diez visualizaciones actualizadas por tablero. |

El prompt guardado distingue ejecuciones de documentos y pide cambiar solo el filtro o el formato indicado en cada seguimiento. La prueba monetaria se realizó posteriormente con autorización explícita. Los archivos de miles de facturas quedaron fuera de esta ejecución. La carga admite hasta 48 MiB por ZIP y el procesador admite hasta 1.000 entradas por archivo.

### Verificación de importes por moneda

En APEX se probó el total del campo \`valor_total_factura\` por moneda usando «$ y €» como ejemplos y un seguimiento que redujo el período de 30 a 7 días. Las dos respuestas mostraron COP y coincidieron exactamente con los totales de Oracle sobre seis filas elegibles. Las preguntas que pedían «solo €» o «solo $» solicitaron aclaración. El prompt guardado distingue ejemplos de símbolos, filtros por moneda y conversiones.
