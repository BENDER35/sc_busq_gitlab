#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gitlab_fetch.py — busca y descarga proyectos de GitLab.

Permite buscar repositorios y descargar:
  * el código fuente (archivo tar.gz/zip o git clone)
  * las releases (código fuente de la release y assets adjuntos)

Solo usa la biblioteca estándar de Python (no requiere pip).
Funciona con gitlab.com o cualquier instancia autohospedada.

Ejemplos:
    ./gitlab_fetch.py
    ./gitlab_fetch.py -s "nextcloud"
    ./gitlab_fetch.py -s "nextcloud" --list
    ./gitlab_fetch.py --project grupo/repo --mode source --ref main
    ./gitlab_fetch.py --project grupo/repo --mode source --method git
    ./gitlab_fetch.py --project grupo/repo --mode releases --release latest --assets all
    ./gitlab_fetch.py --project https://gitlab.ejemplo.com/grupo/repo --mode releases --list

Para repos privados define GITLAB_TOKEN (o usa --token):
    export GITLAB_TOKEN="glpat-..."
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

VERSION = "1.0"
DEFAULT_HOST = "gitlab.com"
RETRY_STATUS = {429, 500, 502, 503, 504}
CHUNK_SIZE = 128 * 1024
ARCHIVE_FORMATS = ("tar.gz", "zip")

_MULTI_EXTS = (".tar.gz", ".tar.bz2", ".tar.xz", ".tar.zst", ".tgz")
_SINGLE_EXTS = {
    ".zip", ".deb", ".rpm", ".apk", ".exe", ".msi", ".dmg", ".pkg", ".jar",
    ".war", ".pdf", ".txt", ".json", ".yml", ".yaml", ".sh", ".py", ".sig",
    ".asc", ".sha256", ".sha512", ".img", ".iso", ".appimage", ".gz", ".7z",
    ".zst", ".bin", ".run", ".flatpak", ".snap",
}


# ---------------------------------------------------------------------------
# Utilidades generales
# ---------------------------------------------------------------------------

class GitLabError(RuntimeError):
    """Error controlado del script."""


def human_size(num):
    try:
        num = float(num)
    except (TypeError, ValueError):
        return "?"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if num < 1024 or unit == "TB":
            if unit == "B":
                return f"{int(num)} {unit}"
            return f"{num:.1f} {unit}"
        num /= 1024.0


def short_date(value):
    return (value or "")[:10]


def one_line(text, width=90):
    text = " ".join((text or "").split())
    if len(text) > width:
        text = text[: width - 3].rstrip() + "..."
    return text


def sanitize_filename(name, fallback="archivo"):
    """Convierte un nombre arbitrario en un nombre de archivo seguro."""
    name = urllib.parse.unquote(str(name or ""))
    name = re.sub(r'[\x00-\x1f\x7f/\\:*?"<>|]', "_", name)
    name = re.sub(r"\s+", " ", name).strip(" .")
    if not name:
        name = fallback
    if len(name) > 150:
        stem, ext = split_ext(name)
        if ext and len(ext) <= 12:
            name = stem[: 150 - len(ext)] + ext
        else:
            name = name[:150].rstrip(" .")
    return name or fallback


def split_ext(filename):
    """Separa 'algo.tar.gz' en ('algo', '.tar.gz')."""
    lower = filename.lower()
    for ext in _MULTI_EXTS:
        if lower.endswith(ext):
            return filename[: -len(ext)], filename[-len(ext):]
    path = Path(filename)
    return path.stem, path.suffix


def filename_for_link(link):
    """Nombre de archivo para un asset de release."""
    name = sanitize_filename(link.get("name") or "asset", "asset")
    lower = name.lower()
    if lower.endswith(_MULTI_EXTS) or Path(lower).suffix in _SINGLE_EXTS:
        return name
    url_path = urllib.parse.unquote(urllib.parse.urlsplit(link.get("url") or "").path)
    base = os.path.basename(url_path)
    if base:
        low_base = base.lower()
        for ext in _MULTI_EXTS:
            if low_base.endswith(ext):
                return name + ext
        ext = Path(base).suffix
        if ext and len(ext) <= 12:
            return name + ext.lower()
    return name


def unique_dest(dest, used):
    """Evita colisiones entre assets de una misma release."""
    dest = Path(dest)
    if dest not in used:
        used.add(dest)
        return dest
    stem, ext = split_ext(dest.name)
    counter = 2
    while True:
        candidate = dest.with_name(f"{stem}-{counter}{ext}")
        if candidate not in used:
            used.add(candidate)
            return candidate
        counter += 1


def same_host(base, url):
    target = urllib.parse.urljoin(base.rstrip("/") + "/", url)
    return urllib.parse.urlsplit(base).netloc.lower() == urllib.parse.urlsplit(target).netloc.lower()


def format_http_error(exc):
    """Mensaje legible a partir de un HTTPError de la API de GitLab."""
    try:
        body = exc.read().decode("utf-8", "replace")
    except Exception:
        body = ""

    detail = ""
    try:
        data = json.loads(body)
        message = data.get("message") or data.get("error") or data.get("error_description")
        if isinstance(message, dict):
            parts = []
            for key, value in message.items():
                if isinstance(value, list):
                    value = ", ".join(str(v) for v in value)
                parts.append(f"{key}: {value}")
            detail = "; ".join(parts)
        elif isinstance(message, list):
            detail = "; ".join(str(v) for v in message)
        elif message:
            detail = str(message)
    except (ValueError, AttributeError):
        detail = body.strip().splitlines()[0][:300] if body.strip() else ""

    hints = {
        401: "token ausente, inválido o caducado",
        403: "permisos insuficientes",
        404: "no existe o no tienes acceso; ¿repo privado sin token?",
    }
    text = f"HTTP {exc.code}"
    if exc.code in hints:
        text += f" ({hints[exc.code]})"
    if detail:
        text += f": {detail}"
    return text


def retry_delay(exc, attempt):
    try:
        value = exc.headers.get("Retry-After") if exc.headers else None
        if value is not None:
            return min(max(float(value), 1.0), 30.0)
    except (TypeError, ValueError):
        pass
    return min(2 ** attempt, 10)


def project_output_dir(root, project):
    """directorio_salida/namespace/subgrupo/proyecto (sin rutas peligrosas)."""
    path = project.get("path_with_namespace") or project.get("path") or str(project.get("id", "proyecto"))
    parts = [sanitize_filename(p, "proyecto") for p in str(path).split("/") if p and p not in (".", "..")]
    return Path(root).joinpath(*parts) if parts else Path(root) / "proyecto"


def archive_url(gl, project, ref, fmt):
    project_id = urllib.parse.quote(str(project["id"]), safe="")
    url = f"{gl.api_url}/projects/{project_id}/repository/archive.{fmt}"
    if ref:
        url += "?" + urllib.parse.urlencode({"sha": ref})
    return url


# ---------------------------------------------------------------------------
# Cliente de la API de GitLab
# ---------------------------------------------------------------------------

class SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """No reenvía el token cuando la redirección va a otro host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is None:
            return None
        old_host = urllib.parse.urlsplit(req.full_url).netloc.lower()
        new_host = urllib.parse.urlsplit(newurl).netloc.lower()
        if old_host != new_host:
            for container in (new.headers, new.unredirected_hdrs):
                for key in [k for k in container if k.lower() in ("private-token", "authorization")]:
                    del container[key]
        return new


class GitLab:
    def __init__(self, host=DEFAULT_HOST, token=None, timeout=60.0, insecure=False):
        host = (host or DEFAULT_HOST).strip()
        if "://" not in host:
            host = "https://" + host
        parts = urllib.parse.urlsplit(host)
        if not parts.netloc:
            raise GitLabError(f"Host no válido: {host}")
        self.base = f"{parts.scheme}://{parts.netloc}{parts.path.rstrip('/')}"
        self.api_url = self.base + "/api/v4"
        self.hostname = parts.netloc.lower()
        self.token = token.strip() if token else None
        self.timeout = timeout

        context = ssl.create_default_context()
        if insecure:
            context.check_hostname = False
            context.verify_mode = ssl.CERT_NONE
        self.opener = urllib.request.build_opener(
            SafeRedirectHandler(),
            urllib.request.HTTPSHandler(context=context),
        )

    def make_request(self, url, params=None, token=True, accept="application/json", method="GET", data=None):
        if params:
            query = urllib.parse.urlencode(params, doseq=True)
            url = f"{url}{'&' if '?' in url else '?'}{query}"
        headers = {"User-Agent": f"gitlab-fetch/{VERSION}", "Accept": accept}
        if token and self.token:
            headers["PRIVATE-TOKEN"] = self.token
        return urllib.request.Request(url, data=data, headers=headers, method=method)

    def api_get(self, path, params=None, retries=3):
        url = path if path.startswith(("http://", "https://")) else self.api_url + path
        for attempt in range(1, retries + 1):
            try:
                request = self.make_request(url, params)
                with self.opener.open(request, timeout=self.timeout) as response:
                    body = response.read()
                    headers = response.headers
                try:
                    return json.loads(body.decode("utf-8")), headers
                except ValueError as exc:
                    raise GitLabError(f"Respuesta no válida de {url}: {exc}") from None
            except urllib.error.HTTPError as exc:
                if exc.code in RETRY_STATUS and attempt < retries:
                    delay = retry_delay(exc, attempt)
                    print(f"  Reintentando en {delay:.0f}s (HTTP {exc.code})...", file=sys.stderr)
                    time.sleep(delay)
                    continue
                raise GitLabError(format_http_error(exc)) from None
            except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as exc:
                if attempt < retries:
                    delay = min(2 ** attempt, 10)
                    print(f"  Error de red, reintentando en {delay}s...", file=sys.stderr)
                    time.sleep(delay)
                    continue
                reason = getattr(exc, "reason", exc)
                raise GitLabError(f"No se pudo conectar con {self.base}: {reason}") from None
        raise GitLabError(f"No se pudo completar la petición a {url}")


def search_projects(gl, query, limit=20):
    results = []
    page = 1
    while len(results) < limit and page <= 10:
        params = {
            "search": query,
            "order_by": "last_activity_at",
            "sort": "desc",
            # Se pide una página completa y se recorta en local: la API de
            # gitlab.com ha devuelto HTTP 500 con per_page muy pequeños.
            "per_page": 100,
            "page": page,
        }
        data, headers = gl.api_get("/projects", params)
        if not isinstance(data, list) or not data:
            break
        results.extend(data)
        next_page = headers.get("X-Next-Page")
        if not next_page:
            break
        page = int(next_page)
    return results[:limit]


def get_releases(gl, project_id):
    pid = urllib.parse.quote(str(project_id), safe="")
    data, _ = gl.api_get(f"/projects/{pid}/releases", {"per_page": 100})
    releases = data if isinstance(data, list) else []
    releases.sort(key=lambda r: r.get("released_at") or r.get("created_at") or "", reverse=True)
    return releases


def get_tags(gl, project_id):
    pid = urllib.parse.quote(str(project_id), safe="")
    data, _ = gl.api_get(f"/projects/{pid}/repository/tags", {"per_page": 100})
    return data if isinstance(data, list) else []


def show_projects(projects):
    for index, project in enumerate(projects, 1):
        path = project.get("path_with_namespace") or project.get("name") or "?"
        stars = project.get("star_count", 0)
        forks = project.get("forks_count", 0)
        activity = short_date(project.get("last_activity_at"))
        print(f"  [{index:>2}] {path}")
        meta = f"       estrellas: {stars}  ·  forks: {forks}  ·  última actividad: {activity or '?'}"
        if project.get("archived"):
            meta += "  ·  ARCHIVADO"
        print(meta)
        description = one_line(project.get("description"))
        if description:
            print(f"       {description}")


def show_releases(releases):
    for index, release in enumerate(releases, 1):
        tag = release.get("tag_name") or "?"
        name = one_line(release.get("name") or "", 55)
        date = short_date(release.get("released_at") or release.get("created_at"))
        links = (release.get("assets") or {}).get("links") or []
        sources = (release.get("assets") or {}).get("sources") or []
        extra = f"{len(links)} asset(s), {len(sources)} fuente(s)"
        print(f"  [{index:>2}] {tag:<20} {date:<12} {extra}")
        if name:
            print(f"       {name}")


def show_links(links):
    for index, link in enumerate(links, 1):
        name = link.get("name") or "asset"
        link_type = link.get("link_type") or "other"
        url = one_line(link.get("url") or "", 80)
        print(f"  [{index:>2}] {name}  ({link_type})")
        if url:
            print(f"       {url}")


# ---------------------------------------------------------------------------
# Descargas
# ---------------------------------------------------------------------------

def download_file(gl, url, dest, force=False, use_token=None):
    """Descarga url en dest con progreso, reintentos y token solo en el host de GitLab."""
    dest = Path(dest)
    absolute = urllib.parse.urljoin(gl.base.rstrip("/") + "/", url)
    if use_token is None:
        use_token = same_host(gl.base, absolute)

    if dest.exists() and not force:
        print(f"  Ya existe: {dest} (usa --force para sobrescribir)")
        return dest

    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    if tmp.exists():
        tmp.unlink()
    print(f"  Descargando {dest.name} ...")

    for attempt in range(1, 4):
        try:
            request = gl.make_request(absolute, token=use_token, accept="*/*")
            done = 0
            with gl.opener.open(request, timeout=gl.timeout) as response:
                total = int(response.headers.get("Content-Length") or 0)
                last_update = 0.0
                with open(tmp, "wb") as handle:
                    while True:
                        chunk = response.read(CHUNK_SIZE)
                        if not chunk:
                            break
                        handle.write(chunk)
                        done += len(chunk)
                        now = time.monotonic()
                        if total and sys.stdout.isatty():
                            percent = done * 100.0 / total
                            print(
                                f"\r  {percent:5.1f}%  ({human_size(done)} / {human_size(total)})",
                                end="",
                                flush=True,
                            )
                        elif now - last_update >= 3:
                            extra = f" / {human_size(total)}" if total else ""
                            print(f"  {human_size(done)}{extra}", flush=True)
                            last_update = now
                if sys.stdout.isatty() and total:
                    print()
            if total and done < total:
                tmp.unlink()
                if attempt < 3:
                    print(
                        f"  Descarga incompleta ({human_size(done)} de {human_size(total)}); reintentando...",
                        file=sys.stderr,
                    )
                    time.sleep(2 ** attempt)
                    continue
                raise GitLabError(
                    f"descarga incompleta de {absolute}: {human_size(done)} de {human_size(total)}"
                )
            tmp.replace(dest)
            print(f"  Guardado: {dest} ({human_size(done)})")
            return dest
        except urllib.error.HTTPError as exc:
            if tmp.exists():
                tmp.unlink()
            if exc.code in RETRY_STATUS and attempt < 3:
                delay = retry_delay(exc, attempt)
                print(f"  Reintentando en {delay:.0f}s (HTTP {exc.code})...", file=sys.stderr)
                time.sleep(delay)
                continue
            raise GitLabError(format_http_error(exc)) from None
        except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as exc:
            if tmp.exists():
                tmp.unlink()
            if attempt < 3:
                delay = min(2 ** attempt, 10)
                print(f"  Error de red, reintentando en {delay}s...", file=sys.stderr)
                time.sleep(delay)
                continue
            reason = getattr(exc, "reason", exc)
            raise GitLabError(f"Error al descargar {absolute}: {reason}") from None

    raise GitLabError(f"No se pudo completar la descarga de {absolute}")


def download_source_archive(gl, project, ref, fmt, outdir, force=False, extract=False):
    label = project.get("path_with_namespace") or project.get("name") or "proyecto"
    ref = ref or project.get("default_branch") or "main"
    url = archive_url(gl, project, ref, fmt)
    slug = sanitize_filename(project.get("path") or project.get("name") or "proyecto", "proyecto")
    filename = f"{slug}-{sanitize_filename(ref, 'ref')}.{fmt}"
    dest = Path(outdir) / filename
    print(f"Código fuente: {label} @ {ref} ({fmt})")
    dest = download_file(gl, url, dest, force=force)
    if extract:
        extract_archive(dest, force=force)
    return dest


def download_release_source(gl, project, release, fmt, outdir, force=False, extract=False):
    tag = release.get("tag_name") or "release"
    sources = (release.get("assets") or {}).get("sources") or []
    url = next((s.get("url") for s in sources if s.get("format") == fmt and s.get("url")), None)
    if not url:
        url = archive_url(gl, project, tag, fmt)
    slug = sanitize_filename(project.get("path") or project.get("name") or "proyecto", "proyecto")
    filename = f"{slug}-{sanitize_filename(tag, 'release')}.{fmt}"
    dest = Path(outdir) / filename
    print(f"Fuentes de la release {tag} ({fmt})")
    dest = download_file(gl, url, dest, force=force)
    if extract:
        extract_archive(dest, force=force)
    return dest


def extract_archive(path, force=False):
    """Extrae tar.gz/zip junto al archivo y elimina el directorio raíz sobrante."""
    path = Path(path)
    base, ext = split_ext(path.name)
    if ext not in (".tar.gz", ".tgz", ".tar.bz2", ".tar.xz", ".zip"):
        print("  (formato no reconocido; no se extrae)")
        return None
    target = path.parent / base
    if target.exists() and not force:
        print(f"  Ya existe la carpeta: {target}")
        return target

    staging = path.parent / (base + ".extract")
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)

    try:
        if ext == ".zip":
            import zipfile

            with zipfile.ZipFile(path) as archive:
                safe_extract_zip(archive, staging)
        else:
            import tarfile

            with tarfile.open(path, "r:*") as archive:
                safe_extract_tar(archive, staging)

        entries = list(staging.iterdir())
        if len(entries) == 1 and entries[0].is_dir():
            if target.exists() and force:
                shutil.rmtree(target)
            entries[0].replace(target)
            staging.rmdir()
        else:
            if target.exists() and force:
                shutil.rmtree(target)
            staging.replace(target)
        print(f"  Extraído en: {target}")
        return target
    finally:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)


def safe_extract_zip(archive, dest):
    import zipfile

    if not isinstance(archive, zipfile.ZipFile):
        raise GitLabError("Archivo zip no válido")
    dest = Path(dest).resolve()
    for info in archive.infolist():
        target = (dest / info.filename).resolve()
        if target != dest and not str(target).startswith(str(dest) + os.sep):
            raise GitLabError(f"Ruta insegura dentro del zip: {info.filename}")
    archive.extractall(dest)


def safe_extract_tar(archive, dest):
    dest = Path(dest).resolve()
    for member in archive.getmembers():
        target = (dest / member.name).resolve()
        if target != dest and not str(target).startswith(str(dest) + os.sep):
            raise GitLabError(f"Ruta insegura dentro del tar: {member.name}")
    try:
        archive.extractall(dest, filter="data")
    except TypeError:  # Python < 3.12
        archive.extractall(dest)


def inject_token(url, token):
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https"):
        return url
    userinfo = "oauth2:" + urllib.parse.quote(token, safe="")
    netloc = f"{userinfo}@{parts.hostname}"
    if parts.port:
        netloc += f":{parts.port}"
    return urllib.parse.urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))


def git_clone(gl, project, ref, outroot, force=False):
    git = shutil.which("git")
    if not git:
        raise GitLabError("git no está instalado; usa --method archive")

    url = project.get("http_url_to_repo")
    if not url:
        raise GitLabError("el proyecto no expone http_url_to_repo")
    if gl.token:
        url = inject_token(url, gl.token)

    label = project.get("path_with_namespace") or project.get("name") or "proyecto"
    dest = project_output_dir(outroot, project) / "git"
    if dest.exists():
        if not force:
            print(f"  Ya existe: {dest} (usa --force para volver a clonar)")
            return dest
        shutil.rmtree(dest)

    dest.parent.mkdir(parents=True, exist_ok=True)
    command = [git, "clone", "--depth", "1"]
    if ref:
        command += ["--branch", ref]
    command += [url, str(dest)]

    print(f"git clone: {label}" + (f" @ {ref}" if ref else ""))
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    try:
        result = subprocess.run(command, env=env)
    except OSError as exc:
        raise GitLabError(f"no se pudo ejecutar git: {exc}") from None
    if result.returncode != 0:
        raise GitLabError("git clone falló (revisa la rama/tag, el token y la conexión)")
    print(f"  Clonado en: {dest}")
    return dest


# ---------------------------------------------------------------------------
# Descarga de releases (compartida entre CLI e interactivo)
# ---------------------------------------------------------------------------

def filter_links(links, names):
    if not names:
        return links
    wanted = {name.lower() for name in names}
    selected = [link for link in links if (link.get("name") or "").lower() in wanted]
    if not selected:
        available = ", ".join(link.get("name") or "?" for link in links)
        raise GitLabError(
            "ningún asset coincide con --asset-name. Disponibles: " + (available or "(ninguno)")
        )
    return selected


def download_release(gl, project, release, args, links=None):
    tag = release.get("tag_name") or "release"
    outdir = project_output_dir(args.output, project) / "releases" / sanitize_filename(tag, "release")
    print(f"\nRelease: {tag}" + (f" — {release.get('name')}" if release.get("name") else ""))

    if args.assets in ("source", "all"):
        download_release_source(
            gl, project, release, args.format, outdir,
            force=args.force, extract=args.extract,
        )

    if args.assets in ("links", "all"):
        links = filter_links(links if links is not None else (release.get("assets") or {}).get("links") or [], args.asset_name)
        if not links:
            print("  La release no tiene assets adjuntos.")
        else:
            used = set()
            for link in links:
                url = link.get("url")
                if not url:
                    continue
                dest = unique_dest(outdir / filename_for_link(link), used)
                download_file(gl, url, dest, force=args.force)


# ---------------------------------------------------------------------------
# Modo interactivo
# ---------------------------------------------------------------------------

def ask(prompt_text, default=""):
    try:
        value = input(prompt_text).strip()
    except EOFError:
        print()
        raise KeyboardInterrupt
    return value or default


def ask_choice(prompt_text, choices, default):
    while True:
        value = ask(prompt_text, default).lower()
        if value in choices:
            return choices[value]
        print("  Opción no válida.")


def parse_selection(text, count):
    """Convierte '1,3-5' o 'a' en índices base 0."""
    text = (text or "").strip().lower().replace(" ", "")
    if not text:
        return []
    if text in ("a", "all", "todos", "*"):
        return list(range(count))

    chosen = []
    for part in text.split(","):
        if not part:
            continue
        if "-" in part:
            try:
                start_text, end_text = part.split("-", 1)
                start, end = int(start_text), int(end_text)
            except ValueError:
                raise ValueError(f"'{part}' no es un rango válido") from None
            if start > end:
                start, end = end, start
            indexes = range(start, end + 1)
        else:
            try:
                indexes = [int(part)]
            except ValueError:
                raise ValueError(f"'{part}' no es un número") from None
        for index in indexes:
            if not 1 <= index <= count:
                raise ValueError(f"{index} está fuera de rango (1-{count})")
            if index - 1 not in chosen:
                chosen.append(index - 1)
    if not chosen:
        raise ValueError("no se seleccionó nada")
    return chosen


def source_interactive(gl, project, args):
    default_ref = project.get("default_branch") or "main"
    ref = ask(f"Rama o tag [{default_ref}]: ", default_ref)
    method = ask_choice(
        "Método [1] Archivo comprimido  [2] git clone [1]: ",
        {"1": "archive", "2": "git"},
        "1",
    )
    if method == "git":
        git_clone(gl, project, ref, args.output, force=args.force)
        return
    fmt = ask_choice("Formato [1] tar.gz  [2] zip [1]: ", {"1": "tar.gz", "2": "zip"}, "1")
    download_source_archive(
        gl, project, ref, fmt,
        project_output_dir(args.output, project) / "source",
        force=args.force, extract=args.extract,
    )


def tags_interactive(gl, project, args):
    tags = get_tags(gl, project["id"])
    if not tags:
        print("Este proyecto no tiene tags ni releases.")
        return
    print("\nTags disponibles:")
    for index, tag in enumerate(tags[:30], 1):
        commit = tag.get("commit") or {}
        date = short_date(commit.get("committed_date") or commit.get("created_at"))
        print(f"  [{index:>2}] {tag.get('name')}" + (f"  ({date})" if date else ""))
    selection = ask("Tag (nº o nombre, Enter=cancelar): ")
    if not selection:
        return
    tag = None
    if selection.isdigit() and 1 <= int(selection) <= min(len(tags), 30):
        tag = tags[int(selection) - 1].get("name")
    else:
        tag = selection
    if not tag:
        return
    fmt = ask_choice("Formato [1] tar.gz  [2] zip [1]: ", {"1": "tar.gz", "2": "zip"}, "1")
    download_source_archive(
        gl, project, tag, fmt,
        project_output_dir(args.output, project) / "source",
        force=args.force, extract=args.extract,
    )


def release_interactive(gl, project, release, args):
    tag = release.get("tag_name") or "release"
    links = (release.get("assets") or {}).get("links") or []
    print(f"\nRelease seleccionada: {tag}" + (f" — {release.get('name')}" if release.get("name") else ""))
    if release.get("description"):
        print(f"  {one_line(release['description'], 110)}")

    what = ask_choice(
        "¿Qué descargar? [1] Fuentes  [2] Assets  [3] Todo [1]: ",
        {"1": "source", "2": "links", "3": "all"},
        "1",
    )
    outdir = project_output_dir(args.output, project) / "releases" / sanitize_filename(tag, "release")

    if what in ("source", "all"):
        fmt = ask_choice("Formato [1] tar.gz  [2] zip [1]: ", {"1": "tar.gz", "2": "zip"}, "1")
        download_release_source(
            gl, project, release, fmt, outdir,
            force=args.force, extract=args.extract,
        )

    if what in ("links", "all"):
        if not links:
            print("  La release no tiene assets adjuntos.")
            return
        show_links(links)
        selection = ask("Assets (nº separados por coma, 'a'=todos, Enter=ninguno): ")
        if not selection.strip():
            return
        try:
            indexes = parse_selection(selection, len(links))
        except ValueError as exc:
            print(f"  Selección no válida: {exc}")
            return
        used = set()
        for index in indexes:
            link = links[index]
            if not link.get("url"):
                continue
            dest = unique_dest(outdir / filename_for_link(link), used)
            download_file(gl, link["url"], dest, force=args.force)


def releases_interactive(gl, project, args):
    try:
        releases = get_releases(gl, project["id"])
    except GitLabError as exc:
        print(f"  Error al obtener releases: {exc}")
        return
    if not releases:
        print("\nEste proyecto no tiene releases publicadas.")
        answer = ask_choice("¿Buscar en los tags? [1] Sí  [2] No [1]: ", {"1": "yes", "2": "no"}, "1")
        if answer == "yes":
            tags_interactive(gl, project, args)
        return

    print("\nReleases disponibles:")
    show_releases(releases)
    selection = ask("Elige release (nº, Enter=la más reciente): ", "1")
    release = None
    try:
        if selection.isdigit():
            index = int(selection)
            if not 1 <= index <= len(releases):
                raise ValueError
            release = releases[index - 1]
        else:
            matches = [r for r in releases if r.get("tag_name") == selection]
            if not matches:
                raise ValueError
            release = matches[0]
    except ValueError:
        print("  Selección no válida.")
        return
    release_interactive(gl, project, release, args)


def handle_project(gl, project, args):
    title = project.get("path_with_namespace") or project.get("name") or "proyecto"
    print(f"\n=== {title} ===")
    if project.get("web_url"):
        print(project["web_url"])
    description = one_line(project.get("description"), 110)
    if description:
        print(description)
    if project.get("archived"):
        print("AVISO: el proyecto está archivado.")

    mode = ask_choice(
        "¿Qué quieres descargar? [1] Código fuente  [2] Releases  [3] Ambos [1]: ",
        {"1": "source", "2": "releases", "3": "both"},
        "1",
    )
    if mode in ("source", "both"):
        source_interactive(gl, project, args)
    if mode in ("releases", "both"):
        releases_interactive(gl, project, args)


# ---------------------------------------------------------------------------
# CLI (sin interacción)
# ---------------------------------------------------------------------------

_CLIENTS = {}


def get_client(host, args):
    host = (host or DEFAULT_HOST).strip()
    if "://" not in host:
        host = "https://" + host
    parts = urllib.parse.urlsplit(host)
    normalized = f"{parts.scheme}://{parts.netloc}{parts.path.rstrip('/')}"
    key = (normalized, args.token, args.timeout, args.insecure)
    if key not in _CLIENTS:
        _CLIENTS[key] = GitLab(
            normalized,
            token=args.token,
            timeout=args.timeout,
            insecure=args.insecure,
        )
    return _CLIENTS[key]


def resolve_project(reference, args):
    reference = reference.strip()
    host = args.host
    if reference.startswith(("http://", "https://")):
        parts = urllib.parse.urlsplit(reference)
        host = f"{parts.scheme}://{parts.netloc}"
        path = parts.path
    else:
        path = reference

    path = path.split("/-/")[0].strip("/")
    if path.endswith(".git"):
        path = path[:-4]
    path = path.strip("/")
    if not path:
        raise GitLabError(f"proyecto no válido: {reference}")

    gl = get_client(host, args)
    quoted = urllib.parse.quote(path, safe="")
    project, _ = gl.api_get(f"/projects/{quoted}")
    if not isinstance(project, dict) or "id" not in project:
        raise GitLabError(f"respuesta inesperada al resolver {path}")
    return gl, project


def run_source_cli(gl, project, args):
    ref = args.ref or project.get("default_branch")
    if args.method == "git":
        return git_clone(gl, project, ref, args.output, force=args.force)
    return download_source_archive(
        gl, project, ref, args.format,
        project_output_dir(args.output, project) / "source",
        force=args.force, extract=args.extract,
    )


def run_releases_cli(gl, project, args):
    releases = get_releases(gl, project["id"])
    project_path = project.get("path_with_namespace") or project.get("name") or "proyecto"

    if args.json:
        print(json.dumps(releases, ensure_ascii=False, indent=2, default=str))
        return 0
    if not releases:
        print(f"{project_path} no tiene releases publicadas.")
        return 1
    if args.list:
        print(f"\nReleases de {project_path} ({len(releases)}):")
        show_releases(releases)
        return 0

    wanted = (args.release or "latest").strip()
    if wanted.lower() in ("latest", "ultima", "última"):
        release = releases[0]
    else:
        matches = [r for r in releases if r.get("tag_name") == wanted or r.get("name") == wanted]
        if not matches:
            available = ", ".join(str(r.get("tag_name") or "?") for r in releases[:15])
            raise GitLabError(f"release '{wanted}' no encontrada. Disponibles: {available}")
        release = matches[0]

    download_release(gl, project, release, args)
    return 0


def perform(gl, project, args):
    if args.mode == "source":
        run_source_cli(gl, project, args)
    elif args.mode == "releases":
        run_releases_cli(gl, project, args)
    else:
        if not sys.stdin.isatty():
            raise GitLabError("en modo no interactivo indica --mode source|releases")
        handle_project(gl, project, args)


def select_and_perform(gl, projects, args):
    selection = ask("\nSelecciona proyectos (nº, 1,3-5, 'a'=todos, Enter=salir): ")
    if not selection.strip():
        return
    try:
        indexes = parse_selection(selection, len(projects))
    except ValueError as exc:
        print(f"Selección no válida: {exc}")
        return
    for index in indexes:
        try:
            perform(gl, projects[index], args)
        except GitLabError as exc:
            print(f"  Error: {exc}", file=sys.stderr)


def run_search(args):
    gl = get_client(args.host, args)
    projects = search_projects(gl, args.search, args.limit)
    if args.json:
        print(json.dumps(projects, ensure_ascii=False, indent=2, default=str))
        return 0
    if not projects:
        print(f"Sin resultados para «{args.search}» en {gl.base}.")
        return 1
    print(f"\n{len(projects)} resultado(s) para «{args.search}» en {gl.base}:\n")
    show_projects(projects)
    if args.list or not sys.stdin.isatty():
        return 0
    select_and_perform(gl, projects, args)
    return 0


def interactive_mode(args):
    gl = get_client(args.host, args)
    print("gitlab_fetch — buscador y descargador de repositorios GitLab")
    print(f"Instancia: {gl.base}")
    if gl.token:
        print("Autenticación: token configurado")
    else:
        print("Autenticación: anónima (solo repositorios públicos)")
    print("Consejo: para repos privados exporta GITLAB_TOKEN (ver --help).")

    query = args.search
    while True:
        if query is None:
            query = ask("\nBuscar proyectos (Enter para salir): ")
        if not query:
            break
        try:
            projects = search_projects(gl, query, args.limit)
        except GitLabError as exc:
            print(f"Error: {exc}")
            query = None
            continue
        if not projects:
            print("Sin resultados.")
            query = None
            continue
        print(f"\n{len(projects)} resultado(s) para «{query}»:\n")
        show_projects(projects)
        select_and_perform(gl, projects, args)
        query = None
    return 0


def run_projects(args):
    exit_code = 0
    for reference in args.project:
        try:
            gl, project = resolve_project(reference, args)
            perform(gl, project, args)
        except GitLabError as exc:
            print(f"Error con «{reference}»: {exc}", file=sys.stderr)
            exit_code = 1
    return exit_code


# ---------------------------------------------------------------------------
# Argumentos y arranque
# ---------------------------------------------------------------------------

def build_parser():
    epilog = """\
ejemplos:
  %(prog)s                                     modo interactivo
  %(prog)s -s "nextcloud"                      buscar y elegir qué descargar
  %(prog)s -s "nextcloud" --list               solo listar resultados
  %(prog)s -s "nextcloud" --json               resultados en JSON (para scripts)
  %(prog)s --project grupo/repo --mode source --ref main
  %(prog)s --project grupo/repo --mode source --method git
  %(prog)s --project grupo/repo --mode releases --list
  %(prog)s --project grupo/repo --mode releases --release v1.2.3 --assets all
  %(prog)s --project grupo/repo --mode releases --assets links --asset-name app.deb
  %(prog)s --project https://gitlab.otro.host/grupo/repo --mode releases --list

autenticación:
  Para repos privados define GITLAB_TOKEN (preferible) o usa --token.
  El token solo se envía al host de GitLab indicado; nunca a assets externos
  ni a redirecciones hacia otros dominios.

estructura de salida (por defecto ./downloads):
  <grupo>/<proyecto>/source/<proyecto>-<ref>.tar.gz
  <grupo>/<proyecto>/releases/<tag>/<archivo>
  <grupo>/<proyecto>/git/                    (con --method git)
"""
    parser = argparse.ArgumentParser(
        prog="gitlab_fetch.py",
        description="Busca repositorios en GitLab y descarga su código fuente o sus releases.",
        epilog=epilog,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--host",
        default=os.environ.get("GITLAB_HOST", DEFAULT_HOST),
        metavar="HOST",
        help=f"instancia de GitLab (por defecto: {DEFAULT_HOST}; env: GITLAB_HOST)",
    )
    parser.add_argument(
        "--token",
        default=os.environ.get("GITLAB_TOKEN") or os.environ.get("GITLAB_PRIVATE_TOKEN"),
        metavar="TOKEN",
        help="token personal para repos privados (mejor usa la variable GITLAB_TOKEN)",
    )
    parser.add_argument(
        "-s", "--search",
        metavar="TEXTO",
        help="busca proyectos por nombre/descripción y permite elegir cuáles descargar",
    )
    parser.add_argument(
        "--project",
        action="append",
        metavar="GRUPO/REPO|URL",
        help="proyecto a descargar; se puede repetir o separar por comas",
    )
    parser.add_argument(
        "--mode",
        choices=("source", "releases"),
        help="qué descargar: código fuente o releases (si se omite, se pregunta)",
    )
    parser.add_argument(
        "--ref",
        metavar="RAMA|TAG",
        help="rama o tag para --mode source (por defecto, la rama principal)",
    )
    parser.add_argument(
        "--format",
        choices=ARCHIVE_FORMATS,
        default="tar.gz",
        help="formato del archivo fuente (por defecto: tar.gz)",
    )
    parser.add_argument(
        "--method",
        choices=("archive", "git"),
        default="archive",
        help="método para el código fuente: archivo comprimido o git clone (por defecto: archive)",
    )
    parser.add_argument(
        "--release",
        default="latest",
        metavar="TAG",
        help="release a descargar, o 'latest' (por defecto: latest)",
    )
    parser.add_argument(
        "--assets",
        choices=("all", "source", "links"),
        default="all",
        help="qué bajar de la release: fuentes, assets o todo (por defecto: all)",
    )
    parser.add_argument(
        "--asset-name",
        action="append",
        metavar="NOMBRE",
        help="descargar solo los assets con ese nombre (se puede repetir)",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="solo listar resultados/releases, sin descargar",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="imprimir resultados o releases en JSON y salir",
    )
    parser.add_argument(
        "--extract",
        action="store_true",
        help="extraer el archivo descargado (tar.gz/zip)",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="sobrescribir archivos/carpetas existentes",
    )
    parser.add_argument(
        "-o", "--output",
        default="downloads",
        metavar="DIR",
        help="carpeta de destino (por defecto: ./downloads)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=20,
        metavar="N",
        help="número máximo de resultados de búsqueda (por defecto: 20)",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=60.0,
        metavar="SEG",
        help="timeout de red en segundos (por defecto: 60)",
    )
    parser.add_argument(
        "--insecure",
        action="store_true",
        help="no verificar el certificado TLS (instancias con certificado autofirmado)",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {VERSION}",
    )
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.limit < 1:
        parser.error("--limit debe ser mayor que 0")
    args.output = Path(args.output).expanduser()

    if args.project:
        references = []
        for item in args.project:
            references.extend(part.strip() for part in item.split(",") if part.strip())
        args.project = references

    try:
        if args.project:
            return run_projects(args)
        if args.search:
            return run_search(args)
        if not sys.stdin.isatty():
            parser.print_help(sys.stderr)
            print("\nError: usa --search o --project.", file=sys.stderr)
            return 2
        return interactive_mode(args)
    except GitLabError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nCancelado.")
        sys.exit(130)
    except BrokenPipeError:
        sys.exit(0)
