
"""Adaptateur pour les téléchargements depuis une URL directe."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

from .base_source import BaseModelSource, ResolvedArtifact


class DirectURLSource(BaseModelSource):
    provider_name = "direct_url"

    @staticmethod
    def _validate_url(url: Any) -> str:
        if not isinstance(url, str) or not url.strip():
            raise ValueError("URL de téléchargement manquante.")

        url = url.strip()
        parsed = urlparse(url)

        if parsed.scheme != "https":
            raise ValueError("Les téléchargements distants exigent HTTPS.")

        if not parsed.netloc:
            raise ValueError("URL de téléchargement invalide.")

        if parsed.username or parsed.password:
            raise ValueError("Les identifiants intégrés dans une URL sont interdits.")

        return url

    def resolve(
        self,
        model: dict[str, Any],
        file_info: dict[str, Any],
    ) -> ResolvedArtifact:
        source = self.get_file_source(model, file_info)
        filename = self.validate_filename(file_info.get("filename"))

        if source.get("provider") not in {"direct_url", "url"}:
            raise ValueError("Fournisseur direct_url attendu.")

        url = source.get("url")

        if not url:
            raise ValueError(f"URL absente pour le fichier {filename}.")

        url = str(url).replace("{filename}", filename)
        url = self._validate_url(url)

        return ResolvedArtifact(
            filename=filename,
            location=url,
            provider=self.provider_name,
            sha256=self.get_checksum(source),
            is_remote=True,
            metadata={"model_id": model.get("id")},
        )
