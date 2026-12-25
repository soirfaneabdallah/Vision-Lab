
"""Téléchargement sécurisé des modèles Vision Lab.

Le téléchargement est effectué dans un fichier temporaire situé sur le
même volume que le fichier final. Le fichier existant n'est remplacé
qu'après réception complète et validation du SHA-256.

Cette version gère un fichier par opération. L'installation transactionnelle
des modèles multi-fichiers sera ajoutée dans le gestionnaire d'installation.
"""

from __future__ import annotations

import hashlib
import logging
import os
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request

from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import QThread, Signal

from fishid.core.model_sources.base_source import ResolvedArtifact

logger = logging.getLogger(__name__)


class ModelDownloadError(Exception):
    """Erreur pendant le téléchargement ou l'installation d'un modèle."""


class DownloadCancelled(ModelDownloadError):
    """Téléchargement annulé par l'utilisateur."""


class _HTTPSRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Empêche une redirection HTTPS vers HTTP."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parsed = urllib.parse.urlparse(newurl)

        if parsed.scheme.lower() != "https":
            raise ModelDownloadError(
                "Redirection refusée : la destination n'utilise pas HTTPS."
            )

        return super().redirect_request(req, fp, code, msg, headers, newurl)


class ModelDownloader:
    """Télécharge et installe un fichier de modèle après validation."""

    DEFAULT_CHUNK_SIZE = 1024 * 1024
    DEFAULT_TIMEOUT = 30
    DEFAULT_MAX_DOWNLOAD_BYTES = 20 * 1024 * 1024 * 1024

    def __init__(
        self,
        models_dir: str | Path,
        chunk_size: int = DEFAULT_CHUNK_SIZE,
        timeout: int = DEFAULT_TIMEOUT,
        max_download_bytes: int = DEFAULT_MAX_DOWNLOAD_BYTES,
    ) -> None:
        self.models_dir = Path(models_dir).expanduser().resolve()
        self.chunk_size = max(4096, int(chunk_size))
        self.timeout = max(1, int(timeout))
        self.max_download_bytes = max(1, int(max_download_bytes))

        self.models_dir.mkdir(parents=True, exist_ok=True)

        self._opener = urllib.request.build_opener(
            _HTTPSRedirectHandler()
        )

    # --------------------------------------------------------------
    # Validation
    # --------------------------------------------------------------

    @staticmethod
    def _validate_artifact(artifact: ResolvedArtifact) -> None:
        if not isinstance(artifact, ResolvedArtifact):
            raise ModelDownloadError("Ressource de téléchargement invalide.")

        filename = artifact.filename

        if (
            not isinstance(filename, str)
            or not filename.strip()
            or filename in {".", ".."}
            or Path(filename).name != filename
            or "/" in filename
            or "\\" in filename
            or "\x00" in filename
        ):
            raise ModelDownloadError("Nom de fichier dangereux.")

        if not artifact.is_remote:
            raise ModelDownloadError(
                "Cette ressource est locale : aucun téléchargement nécessaire."
            )

        parsed = urllib.parse.urlparse(artifact.location)

        if parsed.scheme.lower() != "https" or not parsed.netloc:
            raise ModelDownloadError(
                "Le téléchargement exige une URL HTTPS valide."
            )

        if parsed.username or parsed.password:
            raise ModelDownloadError(
                "Les identifiants intégrés dans l'URL sont interdits."
            )

        checksum = artifact.sha256

        if not checksum:
            raise ModelDownloadError(
                "Téléchargement refusé : SHA-256 absent du catalogue."
            )

        if (
            len(checksum) != 64
            or any(c not in "0123456789abcdefABCDEF" for c in checksum)
        ):
            raise ModelDownloadError("SHA-256 invalide.")

    def _target_path(self, filename: str) -> Path:
        target = (self.models_dir / filename).resolve()

        if target.parent != self.models_dir:
            raise ModelDownloadError(
                "Le chemin de destination sort du dossier des modèles."
            )

        return target

    # --------------------------------------------------------------
    # Téléchargement
    # --------------------------------------------------------------

    def download(
        self,
        artifact: ResolvedArtifact,
        cancel_event: Optional[threading.Event] = None,
        progress_callback: Optional[Callable[[int, Optional[int]], None]] = None,
        expected_size: Optional[int] = None,
        overwrite: bool = True,
    ) -> Path:
        """Télécharge, vérifie et installe un fichier.

        Args:
            artifact: ressource résolue par ModelSourceFactory.
            cancel_event: événement permettant l'annulation.
            progress_callback: reçoit (octets reçus, taille totale ou None).
            expected_size: taille attendue en octets, si connue.
            overwrite: autorise le remplacement d'un fichier existant.

        Returns:
            Chemin du fichier installé.
        """

        self._validate_artifact(artifact)

        if expected_size is not None and expected_size < 0:
            raise ModelDownloadError("Taille attendue invalide.")

        target = self._target_path(artifact.filename)

        if target.exists() and not overwrite:
            raise ModelDownloadError(
                f"Le fichier existe déjà : {target.name}"
            )

        if cancel_event and cancel_event.is_set():
            raise DownloadCancelled("Téléchargement annulé.")

        temporary_path: Optional[Path] = None

        try:
            request = urllib.request.Request(
                artifact.location,
                headers={
                    "User-Agent": "VisionLab-ModelManager/1.0",
                    "Accept": "application/octet-stream",
                },
                method="GET",
            )

            with self._opener.open(
                request,
                timeout=self.timeout,
            ) as response:

                final_url = response.geturl()
                parsed_final_url = urllib.parse.urlparse(final_url)

                if parsed_final_url.scheme.lower() != "https":
                    raise ModelDownloadError(
                        "La réponse finale n'utilise pas HTTPS."
                    )

                status = getattr(response, "status", 200)

                if status != 200:
                    raise ModelDownloadError(
                        f"Réponse HTTP inattendue : {status}"
                    )

                content_length = response.headers.get("Content-Length")

                total_size: Optional[int] = None

                if content_length:
                    try:
                        total_size = int(content_length)
                    except (TypeError, ValueError):
                        raise ModelDownloadError(
                            "En-tête Content-Length invalide."
                        )

                    if total_size < 0:
                        raise ModelDownloadError(
                            "Taille HTTP négative."
                        )

                if expected_size is not None:
                    if total_size is not None and total_size != expected_size:
                        raise ModelDownloadError(
                            "La taille annoncée par le serveur ne correspond "
                            "pas à la taille attendue."
                        )
                    total_size = expected_size

                if (
                    total_size is not None
                    and total_size > self.max_download_bytes
                ):
                    raise ModelDownloadError(
                        "Le fichier dépasse la taille maximale autorisée."
                    )

                digest = hashlib.sha256()
                received = 0

                file_descriptor, temp_name = tempfile.mkstemp(
                    prefix=f".{artifact.filename}.",
                    suffix=".part",
                    dir=self.models_dir,
                )

                temporary_path = Path(temp_name)

                with os.fdopen(file_descriptor, "wb") as output:
                    while True:
                        if cancel_event and cancel_event.is_set():
                            raise DownloadCancelled(
                                "Téléchargement annulé par l'utilisateur."
                            )

                        chunk = response.read(self.chunk_size)

                        if not chunk:
                            break

                        received += len(chunk)

                        if received > self.max_download_bytes:
                            raise ModelDownloadError(
                                "Le téléchargement dépasse la taille "
                                "maximale autorisée."
                            )

                        if total_size is not None and received > total_size:
                            raise ModelDownloadError(
                                "Le serveur a envoyé plus de données "
                                "que la taille annoncée."
                            )

                        output.write(chunk)
                        digest.update(chunk)

                        if progress_callback:
                            progress_callback(received, total_size)

                    output.flush()
                    os.fsync(output.fileno())

            if cancel_event and cancel_event.is_set():
                raise DownloadCancelled(
                    "Téléchargement annulé avant installation."
                )

            if total_size is not None and received != total_size:
                raise ModelDownloadError(
                    f"Téléchargement incomplet : {received}/{total_size} octets."
                )

            actual_checksum = digest.hexdigest().lower()
            expected_checksum = artifact.sha256.lower()

            if actual_checksum != expected_checksum:
                raise ModelDownloadError(
                    "Échec de vérification SHA-256. "
                    f"Attendu : {expected_checksum}, obtenu : {actual_checksum}"
                )

            if cancel_event and cancel_event.is_set():
                raise DownloadCancelled(
                    "Téléchargement annulé avant remplacement du fichier."
                )

            # Le fichier temporaire est sur le même volume que la destination.
            # os.replace réalise le remplacement atomique sur ce volume.
            os.replace(temporary_path, target)
            temporary_path = None

            logger.info(
                "Modèle installé : %s (%d octets).",
                target,
                received,
            )

            return target

        except DownloadCancelled:
            raise

        except ModelDownloadError:
            raise

        except urllib.error.HTTPError as exc:
            raise ModelDownloadError(
                f"Erreur HTTP {exc.code} : {exc.reason}"
            ) from exc

        except urllib.error.URLError as exc:
            raise ModelDownloadError(
                f"Connexion impossible : {exc.reason}"
            ) from exc

        except OSError as exc:
            raise ModelDownloadError(
                f"Erreur de fichier ou de réseau : {exc}"
            ) from exc

        finally:
            if temporary_path is not None:
                try:
                    temporary_path.unlink(missing_ok=True)
                except OSError:
                    logger.warning(
                        "Impossible de supprimer le fichier temporaire : %s",
                        temporary_path,
                    )


class ModelDownloadWorker(QThread):
    """Exécute un téléchargement dans un thread Qt."""

    progress = Signal(int, object)
    succeeded = Signal(str)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(
        self,
        downloader: ModelDownloader,
        artifact: ResolvedArtifact,
        expected_size: Optional[int] = None,
        overwrite: bool = True,
        parent=None,
    ) -> None:
        super().__init__(parent)

        self.downloader = downloader
        self.artifact = artifact
        self.expected_size = expected_size
        self.overwrite = overwrite

        self._cancel_event = threading.Event()

    def cancel(self) -> None:
        """Demande l'annulation du transfert."""

        self._cancel_event.set()

    def run(self) -> None:
        try:
            path = self.downloader.download(
                artifact=self.artifact,
                cancel_event=self._cancel_event,
                progress_callback=self._on_progress,
                expected_size=self.expected_size,
                overwrite=self.overwrite,
            )

            self.succeeded.emit(str(path))

        except DownloadCancelled:
            self.cancelled.emit()

        except Exception as exc:
            logger.exception("Échec du téléchargement du modèle.")
            self.failed.emit(str(exc))

    def _on_progress(
        self,
        received: int,
        total: Optional[int],
    ) -> None:
        self.progress.emit(received, total)
