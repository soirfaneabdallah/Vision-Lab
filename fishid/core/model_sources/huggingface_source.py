
"""Adaptateur pour les dépôts de modèles Hugging Face."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from .base_source import BaseModelSource, ResolvedArtifact


class HuggingFaceSource(BaseModelSource):
    provider_name = "huggingface"

    def resolve(
        self,
        model: dict[str, Any],
        file_info: dict[str, Any],
    ) -> ResolvedArtifact:
        source = self.get_file_source(model, file_info)
        filename = self.validate_filename(file_info.get("filename"))

        if source.get("provider") != "huggingface":
            raise ValueError("Fournisseur Hugging Face attendu.")

        repository = source.get("repository")
        revision = source.get("revision", "main")
        remote_path = source.get("path", filename)

        if not isinstance(repository, str) or repository.count("/") != 1:
            raise ValueError("Identifiant de dépôt Hugging Face invalide.")

        if not all(part.strip() for part in repository.split("/")):
            raise ValueError("Identifiant de dépôt Hugging Face incomplet.")

        if not isinstance(revision, str) or not revision.strip():
            raise ValueError("Révision Hugging Face invalide.")

        if not isinstance(remote_path, str) or not remote_path.strip():
            raise ValueError("Chemin distant Hugging Face invalide.")

        if remote_path.startswith("/") or "\\" in remote_path:
            raise ValueError("Chemin distant interdit.")

        path_parts = remote_path.split("/")

        if any(part in {"", ".", ".."} for part in path_parts):
            raise ValueError("Chemin distant dangereux.")

        encoded_repository = "/".join(
            quote(part, safe="") for part in repository.split("/")
        )
        encoded_revision = quote(revision.strip(), safe="")
        encoded_path = "/".join(
            quote(part, safe="") for part in path_parts
        )

        url = (
            f"https://huggingface.co/{encoded_repository}/resolve/"
            f"{encoded_revision}/{encoded_path}"
        )

        return ResolvedArtifact(
            filename=filename,
            location=url,
            provider=self.provider_name,
            sha256=self.get_checksum(source),
            is_remote=True,
            metadata={
                "repository": repository,
                "revision": revision,
                "remote_path": remote_path,
            },
        )
