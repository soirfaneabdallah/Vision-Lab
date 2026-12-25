
"""Adaptateur pour les fichiers publiés dans GitHub Releases."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote

from .base_source import BaseModelSource, ResolvedArtifact


class GitHubReleaseSource(BaseModelSource):
    provider_name = "github"

    def resolve(
        self,
        model: dict[str, Any],
        file_info: dict[str, Any],
    ) -> ResolvedArtifact:
        source = self.get_file_source(model, file_info)
        filename = self.validate_filename(file_info.get("filename"))

        if source.get("provider") != "github":
            raise ValueError("Fournisseur GitHub attendu.")

        repository = source.get("repository")
        release_tag = source.get("release_tag")
        asset_name = source.get("asset_name", filename)

        if not isinstance(repository, str) or not re.fullmatch(
            r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository
        ):
            raise ValueError("Dépôt GitHub invalide.")

        if not isinstance(release_tag, str) or not release_tag.strip():
            raise ValueError("Tag de publication GitHub manquant.")

        asset_name = self.validate_filename(asset_name)

        encoded_tag = quote(release_tag.strip(), safe="")
        encoded_asset = quote(asset_name, safe="")

        url = (
            f"https://github.com/{repository}/releases/download/"
            f"{encoded_tag}/{encoded_asset}"
        )

        return ResolvedArtifact(
            filename=filename,
            location=url,
            provider=self.provider_name,
            sha256=self.get_checksum(source),
            is_remote=True,
            metadata={
                "repository": repository,
                "release_tag": release_tag,
                "asset_name": asset_name,
            },
        )
