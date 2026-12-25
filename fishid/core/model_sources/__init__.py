
"""Sources de modèles de Vision Lab."""

from .base_source import BaseModelSource, ResolvedArtifact
from .local_source import LocalModelSource
from .direct_url_source import DirectURLSource
from .github_source import GitHubReleaseSource
from .huggingface_source import HuggingFaceSource
from .source_factory import ModelSourceFactory

__all__ = [
    "BaseModelSource",
    "ResolvedArtifact",
    "LocalModelSource",
    "DirectURLSource",
    "GitHubReleaseSource",
    "HuggingFaceSource",
    "ModelSourceFactory",
]
