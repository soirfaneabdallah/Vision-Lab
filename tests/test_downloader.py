from fishid.core.model_downloader import (
    ModelDownloader,
    ModelDownloadError,
)
from fishid.core.model_sources.base_source import ResolvedArtifact


downloader = ModelDownloader("models")

artifact = ResolvedArtifact(
    filename="test.onnx",
    location="https://example.com/test.onnx",
    provider="direct_url",
)

try:
    downloader._validate_artifact(artifact)
    print("ERREUR : le téléchargement aurait dû être refusé.")

except ModelDownloadError as exc:
    print(f"Vérification réussie : {exc}")