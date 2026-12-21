"""Build a private Codex configuration for one temporary Oracle MCP reader."""
from datetime import datetime, timedelta, timezone
import getpass
import io
import json
from pathlib import Path
import re
import sys
import urllib.request
import zipfile

ENDPOINT = re.compile(
    r"https://dataaccess\.adb\.[a-z0-9-]+\.oraclecloudapps\.com"
    r"/adb/mcp/v1/databases/ocid1\.autonomousdatabase\.[a-z0-9.-]+",
    re.ASCII | re.IGNORECASE,
)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def issue(url, username, password):
    """Use the OCI MCP URL for the same database and never forward credentials."""
    if not ENDPOINT.fullmatch(url) or not re.fullmatch(r"MCP_[A-Z0-9_]+", username):
        raise ValueError("Expected the OCI public MCP URL and an individual MCP_ reader")
    endpoint = url.replace("/mcp/", "/auth/") + "/token"
    payload = {"grant_type": "password", "username": username, "password": password}
    request = urllib.request.Request(endpoint, data=json.dumps(payload).encode(),
                                     headers={"Content-Type": "application/json"})
    start = datetime.now(timezone.utc)
    with urllib.request.build_opener(NoRedirect()).open(request, timeout=30) as response:
        data = json.load(response)
    token = data["access_token"]
    lifetime = min(int(data.get("expires_in", 3600)), 3600)
    if lifetime <= 0 or not re.fullmatch(r"[a-zA-Z0-9._~+/-]+=*", token):
        raise ValueError("Invalid token response")
    expires = (start + timedelta(seconds=lifetime)).strftime("%Y-%m-%d %H:%M UTC")
    config = (
        '[mcp_servers.document_team]\n'
        f'url = "{url}"\n'
        f'http_headers = {{ Authorization = "Bearer {token}" }}\n'
    )
    guide = f"""# Oracle Database MCP · document_team

Configuración privada para Codex de escritorio. Válida como máximo hasta {expires}.
El TOML contiene un token Bearer. No lo imprimas ni muestres el archivo en el chat.

Para instalar, incorpora la sección de document_team.toml en el config.toml
del usuario mediante una lectura local que no imprima los valores. Conserva
el resto de la configuración. Si ya existe document_team para la misma base
de Oracle (incluida su URL de registro /r/...), sustituye la sección completa
y sus opciones de autenticación anteriores. Ante otro destino, detente.

El servidor usa HTTPS y la cabecera Authorization incluida. No requiere
login OAuth en el navegador, copiar claves, ejecutar un cliente ni instalar
programas. Comprueba qué herramientas nativas están disponibles en este chat.
Distingue el registro local de una respuesta verificada del servidor.
Al terminar, retira la sección temporal y elimina el ZIP.
"""
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("README.md", guide)
        archive.writestr("document_team.toml", config)
    return stream.getvalue(), expires


def save(path, package):
    # Never overwrite an existing package or put the credential in a shared temp file.
    import os
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
        f.write(package)


if __name__ == "__main__":
    if len(sys.argv) != 4 or not sys.stdin.isatty():
        sys.exit("Usage: python oracle_package.py OCI_MCP_URL MCP_READER PRIVATE_OUTPUT.zip")
    url, reader, output = sys.argv[1:]
    path = Path(output).resolve()
    if path.suffix.lower() != ".zip" or path.is_relative_to(Path(__file__).resolve().parents[2]):
        sys.exit("Select a private ZIP path outside this repository")
    try:
        package, expires = issue(url, reader, getpass.getpass("Oracle reader password: "))
        save(path, package)
    except (OSError, ValueError, KeyError, TypeError):
        sys.exit("Package not issued. Check the reader, OCI URL and destination.")
    print("Private Oracle MCP configuration valid at most until", expires)
