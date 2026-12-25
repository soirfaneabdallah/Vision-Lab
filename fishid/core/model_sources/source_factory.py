
"""Fabrique des adaptateurs de sources de modèles."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .base_source import BaseModelSource
from .local_source import LocalModelSource
from .direct_url_source import DirectURLSource
from .github_source import GitHubReleaseSource
from .huggingface_source import HuggingFaceSource


class ModelSourceFactory:
    """Construit l'adaptateur correspondant au fournisseur."""

    SOURCES = {
        "local": LocalModelSource,
        "direct_url": DirectURLSource,
        "url": DirectURLSource,
        "github": GitHubReleaseSource,
        "huggingface": HuggingFaceSource,
    }

    @classmethod
    def create(
        cls,
        provider: str,
        models_dir: str | Path,
    ) -> BaseModelSource:
        if not isinstance(provider, str):
            raise ValueError("Le fournisseur doit être une chaîne.")

        provider = provider.strip().lower()

        source_class = cls.SOURCES.get(provider)

        if source_class is None:
            raise ValueError(
                f"Fournisseur de modèles non pris en charge : {provider}"
            )

        return source_class(models_dir)

    @classmethod
    def resolve(
        cls,
        model: dict[str, Any],
        file_info: dict[str, Any],
        models_dir: str | Path,
    ):
        """Résout un fichier en choisissant son fournisseur."""

        source = BaseModelSource.get_file_source(model, file_info)
        provider = source.get("provider") or "local"

        adapter = cls.create(provider, models_dir)

        return adapter.resolve(model, file_info)
