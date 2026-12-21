# Diagramas de AI Document Analyzer

- [Arquitectura OCI](oci.html) muestra los servicios regionales, DocVLM y Select AI. Descarga el HTML para abrir el diagrama interactivo en un navegador.
- [Modelo de datos](../modelo/README.md) explica las tablas de `INV_DATA` y enlaza con el diagrama interactivo y el DDL.

El diagrama separa la extracción en OCI Functions de las consultas en Oracle Database. La vista de IA ilustra el modelo inicial del perfil. La activación del equipo requiere completar el [registro en Oracle](../modelo/README.md).

![OCI Functions y Oracle Autonomous AI Database conectan con OCI Generative AI por dos flujos distintos](../assets/oci-invoice-extractor-architecture.png)

## Del despliegue a la primera factura

| Etapa | Qué hace |
| --- | --- |
| Preparación | El worker de Deploy Studio valida las entradas y publica en OCIR la imagen asociada a la release. |
| Infraestructura | OCI Resource Manager construye el plan y aprovisiona la Function. La red, el bucket, Oracle Autonomous AI Database, Vault y las políticas IAM se crean o se reutilizan según el formulario. |
| Instalación | El hook instala los esquemas y la aplicación APEX. Invoca la Function con una consulta de solo lectura y habilita la regla de Events si la respuesta confirma acceso a la base. |
| Ingesta | Object Storage conserva los ZIP y los PDF directos. OCI Events activa la Function, que extrae los campos y escribe los resultados mediante `INV_FN`. Logging registra las invocaciones. |
| Autorización | Oracle comprueba la sesión y el operador activo antes de consultar documentos y resultados. Las [vistas de acceso](../../database/document_access.sql) aplican propiedad, permisos individuales y grupos. El ZIP permanece aislado hasta verificar la reserva de carga o asignar un propietario. |
| Revisión | APEX presenta la evidencia a los lectores autorizados. El propietario puede confirmar o corregir los campos que requieren revisión. `INV_DATA` conserva el valor extraído y las decisiones del operador. |

El bucket, Vault o la base reutilizados siguen bajo control de su propietario. Los datos de acceso del instalador y de la Function se gestionan por separado del usuario final de APEX. [Terraform](../../terraform) · [Instalador](../../deploy/hooks/post_apply.py) · [Modelo](../modelo/inv-data.html)

## OCI Generative AI

**Oracle Autonomous AI Database** es el nombre oficial del servicio. El proyecto usa **Oracle Autonomous AI Transaction Processing**, la carga transaccional, con 26ai y el esquema `INV_DATA`. [Anuncio oficial de Oracle](https://docs.oracle.com/en-us/iaas/releasenotes/autonomous-database-serverless/2025-10-oracle-autonomous-ai-database.htm) · [Terraform](../../terraform/database.tf)

La Function intenta primero leer el texto nativo del PDF y usa RapidOCR cuando hace falta. Si un campo obligatorio queda ausente o inválido y el respaldo visual está habilitado, envía al servicio regional hasta tres páginas renderizadas y las definiciones de los campos que debe buscar. La Function valida los valores y la evidencia devueltos antes de guardarlos como sugerencias. APEX los presenta para revisión humana. [Worker](../../extractor/worker.py) · [Respaldo visual](../../extractor/vision.py) · [OCI Generative AI](https://docs.oracle.com/en-us/iaas/Content/generative-ai/home.htm)

**Extraction (VLM)** guarda el modelo y las instrucciones de DocVLM. El modelo autorizado se usa automáticamente si faltan campos obligatorios o son inválidos. La Function combina el prompt con los campos requeridos de la versión de plantilla que procesa. Habilitar DocVLM requiere elegir un modelo admitido y conceder a la identidad de la Function acceso a inferencia. [Configuración](../../database/api.sql) · [Composición del prompt](../../extractor/vision.py)

**AI Assistant** llama al [agente nativo](../../database/native_agent.sql) de Oracle Autonomous AI Database. El equipo configurado ejecuta `DBMS_CLOUD_AI_AGENT.RUN_TEAM`. La tarea distingue consultas de datos estructurados y lectura documental. La base limita el acceso a los documentos de la sesión y comprueba las referencias antes de devolverlas a APEX. [Instrucciones de instalación](../../database/register_chat_team.sql) · [Pruebas de invocación](../testing.md#evaluación-del-equipo-activo-en-apex)

**Select AI query profile** permite preparar Grok en Ashburn, Chicago y Phoenix. Si eliges omitirlo al reinstalar, la aplicación desactiva el agente y Terraform retira la política si el stack la administra. Si reutilizas IAM, concede únicamente acceso de chat al modelo para la identidad de esa base. **APEX operator account provisioning** permite designar al administrador inicial de un workspace nuevo. En un workspace reutilizado, selecciona un administrador existente. Los demás roles de la aplicación conservan el acceso que les corresponde. [Manifiesto de Deploy Studio](../../terraform/deploy-studio.json) · [Requisitos de alta en APEX](https://docs.oracle.com/en/database/oracle/apex/26.1/aeapi/CREATE_USER-Procedure.html)

## Regenerar

Desde la raíz del repositorio, asignar a `$archify` la carpeta de la skill Archify 3.4.0 y ejecutar:

```powershell
uv run --locked python docs/arquitectura/render_architecture.py $archify --out-dir build/archify/arquitectura-revision
uv run --locked python docs/arquitectura/render_architecture.py $archify --erd --out-dir build/archify/modelo-revision
```

Usar una carpeta de evidencia nueva cuando cambie un diagrama. Para la vista previa, ejecutar `archify visual-check` sobre el HTML, encuadrar el lienzo y la leyenda de la captura oscura y guardar el PNG en `docs/assets/oci-invoice-extractor-architecture.png`.

El generador de arquitectura prepara una copia temporal de Archify y carga solo los contornos SVG de `assets/`. Los iconos son blancos en el tema oscuro y usan tinta oscura en el tema claro para conservar el contraste. Los derechos de los iconos pertenecen a Oracle. [Toolkit de Oracle](https://docs.oracle.com/en-us/iaas/Content/General/Reference/graphicsfordiagrams.htm) · [Aviso de los recursos](assets/licenses/oci-NOTICE.txt)

Los visores HTML usan la plantilla de [Archify](https://github.com/tt-a1i/archify) con el tema oscuro inicial y el enlace de incidencias sin las opciones de correo. La vista de arquitectura incorpora los contornos de OCI. Consulta el [aviso de autoría](assets/licenses/archify-NOTICE.txt), la [licencia Apache 2.0](assets/licenses/archify-LICENSE.txt) y la [licencia MIT histórica](assets/licenses/archify-LICENSE-MIT.txt) del visor.
