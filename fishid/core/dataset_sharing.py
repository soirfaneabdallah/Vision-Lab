"""Privacy-aware dataset selection and transfer helpers for Vision Lab."""
from __future__ import annotations

import hashlib
import json
import os
import re
import smtplib
import ssl
import urllib.parse

import requests
import zipfile
from email.message import EmailMessage
from pathlib import Path, PurePosixPath


def list_shareable_files(archive_path: str) -> list[dict]:
    """List archive members that can be individually reviewed before sharing."""
    from fishid.core.dataset_builder import inspect_dataset_archive

    inspect_dataset_archive(archive_path)
    entries = []
    with zipfile.ZipFile(archive_path, "r") as package:
        for info in package.infolist():
            if info.is_dir() or info.filename == "manifest.json":
                continue
            name = info.filename
            if name.startswith("images/"):
                category = "images"
            elif name.startswith("labels/") or name in {"data.yaml", "annotations.json"}:
                category = "annotations"
            elif name == "README.md":
                category = "documentation"
            else:
                category = "other"
            entries.append({
                "path": name, "size": info.file_size, "category": category,
                "selected_by_default": category in {"images", "annotations", "documentation"},
            })
    return entries


def create_selected_share_archive(
    source_archive: str,
    destination_archive: str,
    selected_paths: list[str],
    include_model_predictions: bool = False,
    include_research_metadata: bool = True,
) -> dict:
    """Create and verify a new archive; the original archive is never changed."""
    from fishid.core.dataset_builder import inspect_dataset_archive

    selected = {str(item) for item in selected_paths}
    if not selected:
        raise ValueError("Sélection vide : choisissez au moins un fichier.")
    source, target = Path(source_archive), Path(destination_archive)
    if source.resolve() == target.resolve():
        raise ValueError("L'archive filtrée doit être différente de l'archive source.")
    target.parent.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(source, "r") as package:
        manifest = inspect_dataset_archive(str(source))
        available = {
            info.filename for info in package.infolist()
            if not info.is_dir() and info.filename != "manifest.json"
        }
        if selected - available:
            raise ValueError("La sélection contient des fichiers absents du paquet source.")
        payloads = {name: package.read(name) for name in sorted(selected)}
        # Every archive member, including annotations.json, is optional at file level.
        if not include_model_predictions and "annotations.json" in payloads:
            try:
                rows = json.loads(payloads["annotations.json"].decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ValueError("Le fichier d'annotations est illisible.") from exc
            if not isinstance(rows, list):
                raise ValueError("Le format des annotations est invalide.")
            for row in rows:
                if isinstance(row, dict):
                    row.pop("model_prediction", None)
            payloads["annotations.json"] = json.dumps(
                rows, ensure_ascii=False, indent=2
            ).encode("utf-8")
            if "README.md" in payloads:
                readme = payloads["README.md"].decode("utf-8")
                readme = readme.replace(
                    "- Original model outputs are retained in annotations.json for provenance.",
                    "- Raw model predictions were excluded from this shared package.",
                )
                payloads["README.md"] = readme.encode("utf-8")

        if not include_research_metadata:
            manifest["research_metadata"] = {}
            manifest["project"] = ""
            if "README.md" in payloads:
                readme_lines = payloads["README.md"].decode("utf-8").splitlines()
                readme_lines = [
                    "- Project: Not disclosed." if line.startswith("- Project:") else
                    "- Research metadata: excluded from this shared package."
                    if line.startswith("- Research metadata:") else line
                    for line in readme_lines
                ]
                payloads["README.md"] = ("\\n".join(readme_lines) + "\\n").encode("utf-8")
        hashes = {
            name: hashlib.sha256(content).hexdigest()
            for name, content in payloads.items()
        }
        manifest["files_sha256"] = hashes
        manifest["share_selection"] = {
            "selected_file_count": len(payloads),
            "model_predictions_included": bool(include_model_predictions and "annotations.json" in payloads),
            "research_metadata_included": bool(include_research_metadata),
        }
        manifest["model_predictions_preserved"] = bool(include_model_predictions and "annotations.json" in payloads)

    for name in payloads:
        safe = PurePosixPath(name)
        if safe.is_absolute() or ".." in safe.parts or "\\" in name:
            raise ValueError("Chemin dangereux détecté dans la sélection.")
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as output:
        for name, content in payloads.items():
            output.writestr(name, content)
        output.writestr(
            "manifest.json",
            json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"),
        )
    verified = inspect_dataset_archive(str(target))
    verified["share_archive"] = str(target)
    verified["shared_files"] = sorted(payloads)
    return verified


def _github_request(url: str, token: str, method: str = "GET", data: bytes | None = None,
                    content_type: str = "application/vnd.github+json"):
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "Vision-Lab-Dataset-Sharing",
        "Content-Type": content_type,
    }
    try:
        response = requests.request(method, url, headers=headers, data=data, timeout=90)
        if response.status_code == 404:
            raise FileNotFoundError("Dépôt ou release GitHub introuvable, ou accès refusé.")
        response.raise_for_status()
        return response.json() if response.content else {}
    except requests.RequestException as exc:
        status = getattr(getattr(exc, "response", None), "status_code", None)
        detail = ""
        if getattr(exc, "response", None) is not None:
            detail = exc.response.text[:1000]
        raise RuntimeError(
            f"GitHub a refusé l'opération{f' (HTTP {status})' if status else ''} : "
            f"{detail or str(exc)}"
        ) from exc


def publish_dataset_github_release(
    archive_path: str, repository: str, release_tag: str, token: str,
    release_name: str | None = None, prerelease: bool = False,
) -> dict:
    """Publish a ZIP as a GitHub Release asset; never writes dataset files to git history."""
    repo = repository.strip()
    tag = release_tag.strip()
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        raise ValueError("Dépôt invalide. Format attendu : propriétaire/ dépôt.")
    if not tag or len(tag) > 100 or any(ch.isspace() for ch in tag):
        raise ValueError("Indiquez un tag de release valide, sans espace.")
    if not token or not token.strip():
        raise ValueError("Jeton GitHub absent. Configurez VISION_LAB_GITHUB_TOKEN.")
    path = Path(archive_path)
    if not path.is_file():
        raise FileNotFoundError("Archive à publier introuvable.")
    size = path.stat().st_size
    if size > 2 * 1024 * 1024 * 1024:
        raise ValueError("GitHub Releases ne peut pas recevoir cette archive (> 2 Gio).")
    api = f"https://api.github.com/repos/{repo}"
    try:
        release = _github_request(f"{api}/releases/tags/{urllib.parse.quote(tag, safe='')}", token)
    except FileNotFoundError:
        payload = json.dumps({
            "tag_name": tag,
            "name": release_name or tag,
            "draft": False,
            "prerelease": bool(prerelease),
        }).encode("utf-8")
        release = _github_request(f"{api}/releases", token, "POST", payload)
    filename = path.name
    if any(asset.get("name") == filename for asset in release.get("assets", [])):
        raise ValueError(
            f"La release contient déjà un fichier nommé {filename}. "
            "Choisissez un autre tag ou renommez l'archive."
        )
    upload_template = release.get("upload_url", "").split("{", 1)[0]
    if not upload_template:
        raise RuntimeError("GitHub n'a pas fourni d'URL de téléversement.")
    upload_url = upload_template + "?" + urllib.parse.urlencode({"name": filename})
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "Vision-Lab-Dataset-Sharing",
        "Content-Type": "application/zip",
    }
    try:
        # requests streams the file handle; a multi-gigabyte ZIP is not copied into RAM.
        with path.open("rb") as stream:
            response = requests.post(upload_url, headers=headers, data=stream, timeout=(30, 900))
        response.raise_for_status()
        asset = response.json()
    except requests.RequestException as exc:
        status = getattr(getattr(exc, "response", None), "status_code", None)
        detail = getattr(getattr(exc, "response", None), "text", "")[:1000]
        raise RuntimeError(
            f"Échec du téléversement GitHub{f' (HTTP {status})' if status else ''} : "
            f"{detail or str(exc)}"
        ) from exc
    return {
        "release_url": release.get("html_url", ""),
        "download_url": asset.get("browser_download_url", ""),
        "asset_name": asset.get("name", filename),
        "size": size,
        "repository": repo,
    }


def send_dataset_email(
    archive_path: str, recipient: str, smtp_host: str, smtp_port: int,
    username: str, password: str, sender: str = "", use_tls: bool = True,
    max_attachment_mb: float = 20.0, subject: str = "Dataset Vision Lab",
    body: str = "Veuillez trouver ci-joint le paquet de dataset Vision Lab.",
) -> dict:
    """Send a ZIP attachment through an explicitly configured SMTP server."""
    recipient = recipient.strip()
    sender = (sender or username).strip()
    if not 1 <= int(smtp_port) <= 65535:
        raise ValueError("Port SMTP invalide (valeur attendue : 1 à 65535).")
    email_pattern = r"^[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+$"
    if not re.fullmatch(email_pattern, recipient) or not re.fullmatch(email_pattern, sender):
        raise ValueError("Adresse e-mail de l'expéditeur ou du destinataire invalide.")
    if not smtp_host or not username or not password:
        raise ValueError(
            "Configuration SMTP incomplète : définissez VISION_LAB_SMTP_HOST, "
            "VISION_LAB_SMTP_USER et VISION_LAB_SMTP_PASSWORD."
        )
    path = Path(archive_path)
    if not path.is_file():
        raise FileNotFoundError("Archive à envoyer introuvable.")
    size = path.stat().st_size
    limit = max(1.0, float(max_attachment_mb)) * 1024 * 1024
    # SMTP encodes attachments in base64 (roughly +33%); estimate the message
    # attachment size before opening a connection to avoid provider-side rejects.
    encoded_size = ((size + 2) // 3) * 4 + 4096
    if encoded_size > limit:
        raise ValueError(
            f"Archive trop volumineuse ({size / 1048576:.1f} Mio ; "
            f"environ {encoded_size / 1048576:.1f} Mio après encodage MIME). "
            f"Limite configurée : {limit / 1048576:.1f} Mio. "
            "Utilisez plutôt une release GitHub adaptée."
        )
    message = EmailMessage()
    message["From"], message["To"] = sender, recipient
    message["Subject"] = subject.strip() or "Dataset Vision Lab"
    message.set_content(body)
    message.add_attachment(
        path.read_bytes(), maintype="application", subtype="zip", filename=path.name
    )
    context = ssl.create_default_context()
    try:
        if int(smtp_port) == 465:
            with smtplib.SMTP_SSL(smtp_host, int(smtp_port), context=context, timeout=45) as server:
                server.login(username, password)
                server.send_message(message)
        else:
            with smtplib.SMTP(smtp_host, int(smtp_port), timeout=45) as server:
                server.ehlo()
                if use_tls:
                    server.starttls(context=context)
                    server.ehlo()
                server.login(username, password)
                server.send_message(message)
    except (OSError, smtplib.SMTPException) as exc:
        raise RuntimeError(f"Échec de l'envoi SMTP : {exc}") from exc
    return {"recipient": recipient, "sender": sender, "size": size, "filename": path.name}
