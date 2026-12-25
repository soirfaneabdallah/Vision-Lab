
"""Interface commune des sources de modèles Vision Lab."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional


@dataclass(frozen=True)
class ResolvedArtifact:
    """Emplacement résolu d'un fichier de modèle."""

    filename: str
    location: str
    provider: str
    sha256: Optional[str] = None
    is_remote: bool = True
    metadata: Optional[dict[str, Any]] = None

    @property
    def local_path(self) -> Optional[Path]:
        if self.is_remote:
            return None
        return Path(self.location)


class BaseModelSource(ABC):
    """Contrat que doivent respecter tous les adaptateurs."""

    provider_name = "base"

    def __init__(self, models_dir: str | Path):
        self.models_dir = Path(models_dir).expanduser().resolve()

    @abstractmethod
    def resolve(
        self,
        model: dict[str, Any],
        file_info: dict[str, Any],
    ) -> ResolvedArtifact:
        """Résout la source d'un fichier donné."""

    @staticmethod
    def get_file_source(
        model: dict[str, Any],
        file_info: dict[str, Any],
    ) -> dict[str, Any]:
        """Une source définie sur le fichier prend priorité sur celle du modèle."""

        file_source = file_info.get("source")

        if file_source is not None:
            if not isinstance(file_source, dict):
                raise ValueError("La source du fichier doit être un objet.")
            return file_source

        source = model.get("source", {})

        if not isinstance(source, dict):
            raise ValueError("La source du modèle doit être un objet.")

        return source

    @staticmethod
    def get_checksum(source: dict[str, Any]) -> Optional[str]:
        checksum = source.get("sha256")

        if checksum is None:
            return None

        checksum = str(checksum).strip().lower()

        if len(checksum) != 64 or any(
            char not in "0123456789abcdef" for char in checksum
        ):
            raise ValueError("Empreinte SHA-256 invalide.")

        return checksum

    @staticmethod
    def validate_filename(filename: Any) -> str:
        if not isinstance(filename, str) or not filename.strip():
            raise ValueError("Nom de fichier invalide.")

        if filename in {".", ".."}:
            raise ValueError("Nom de fichier interdit.")

        if Path(filename).name != filename:
            raise ValueError("Les chemins sont interdits dans les noms de fichiers.")

        if "/" in filename or "\\" in filename or "\x00" in filename:
            raise ValueError("Nom de fichier dangereux.")

        return filename
