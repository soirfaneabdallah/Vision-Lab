
"""Adaptateur pour les fichiers de modèles locaux."""

from __future__ import annotations

from typing import Any

from .base_source import BaseModelSource, ResolvedArtifact


class LocalModelSource(BaseModelSource):
    provider_name = "local"

    def resolve(
        self,
        model: dict[str, Any],
        file_info: dict[str, Any],
    ) -> ResolvedArtifact:
        source = self.get_file_source(model, file_info)

        if source.get("provider") not in (None, "local"):
            raise ValueError("Le fournisseur déclaré n'est pas local.")

        filename = self.validate_filename(file_info.get("filename"))
        path = (self.models_dir / filename).resolve()

        if path.parent != self.models_dir:
            raise ValueError("Le chemin du fichier sort du dossier des modèles.")

        return ResolvedArtifact(
            filename=filename,
            location=str(path),
            provider=self.provider_name,
            sha256=self.get_checksum(source),
            is_remote=False,
            metadata={
                "exists": path.is_file(),
                "size_bytes": path.stat().st_size if path.is_file() else 0,
            },
        )
