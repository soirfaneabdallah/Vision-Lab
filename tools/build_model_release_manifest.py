"""Build a GitHub Release manifest for a Vision Lab model version.

Example:
python tools/build_model_release_manifest.py --pipeline fish --version 2.0.0 \
  --directory path/to/export --component dinov2=dinov2_backbone.onnx \
  --component fish=classifier_fish.onnx \
  --component fish_labels=classifier_fish.names --ram-gb 8 --disk-gb 2 --vram-gb 4
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

ALLOWED_COMPONENTS = {
    "fish": {"dinov2", "fish", "fish_labels", "anomaly"},
    "waste": {"waste_direct"},
}
REQUIRED_COMPONENTS = {
    "fish": {"dinov2", "fish", "fish_labels"},
    "waste": {"waste_direct"},
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_manifest(args: argparse.Namespace) -> dict:
    pipeline = args.pipeline
    version = args.version
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,63}", version):
        raise ValueError("Version invalide.")
    directory = Path(args.directory).expanduser().resolve()
    if not directory.is_dir():
        raise FileNotFoundError(f"Dossier de modèles introuvable : {directory}")

    components = {}
    for item in args.component:
        if "=" not in item:
            raise ValueError(f"Composant invalide : {item!r}. Format attendu KEY=FILENAME.")
        key, filename = item.split("=", 1)
        if key not in ALLOWED_COMPONENTS[pipeline]:
            raise ValueError(f"Composant non autorisé pour {pipeline} : {key}")
        candidate = Path(filename)
        if candidate.is_absolute() or candidate.name != filename or filename in {"", ".", ".."}:
            raise ValueError(f"Nom de fichier interdit : {filename!r}")
        if key in components:
            raise ValueError(f"Composant déclaré plusieurs fois : {key}")
        if not (directory / filename).is_file():
            raise FileNotFoundError(f"Fichier de modèle absent : {directory / filename}")
        components[key] = filename

    missing = REQUIRED_COMPONENTS[pipeline].difference(components)
    if missing:
        raise ValueError("Composants obligatoires absents : " + ", ".join(sorted(missing)))

    all_filenames = set(components.values())
    for filename in args.file:
        candidate = Path(filename)
        if candidate.is_absolute() or candidate.name != filename or filename in {"", ".", ".."}:
            raise ValueError(f"Nom de fichier interdit : {filename!r}")
        if not (directory / filename).is_file():
            raise FileNotFoundError(f"Fichier de modèle absent : {directory / filename}")
        all_filenames.add(filename)

    files = []
    for filename in sorted(all_filenames):
        path = directory / filename
        files.append({
            "filename": filename,
            "asset_name": filename,
            "size_bytes": path.stat().st_size,
            "sha256": sha256_file(path),
        })

    requirements = {}
    for key in ("ram_gb", "disk_gb", "vram_gb"):
        value = getattr(args, key)
        if value is not None:
            if value < 0:
                raise ValueError(f"Exigence invalide : {key}")
            requirements[key] = value
    requirements["gpu"] = bool(args.gpu)

    return {
        "schema_version": "1.0",
        "models": [{
            "id": f"{pipeline}-{version}",
            "pipeline": pipeline,
            "version": version,
            "name": args.name or f"{pipeline.title()} {version}",
            "description": args.description or "",
            "requirements": requirements,
            "components": components,
            "files": files,
        }],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pipeline", required=True, choices=("fish", "waste"))
    parser.add_argument("--version", required=True)
    parser.add_argument("--directory", required=True)
    parser.add_argument("--name")
    parser.add_argument("--description", default="")
    parser.add_argument("--component", action="append", default=[], help="Composant KEY=FILENAME (répétable).")
    parser.add_argument("--file", action="append", default=[], help="Fichier supplémentaire à publier (ex. données ONNX externes ou labels).")
    parser.add_argument("--ram-gb", type=float)
    parser.add_argument("--disk-gb", type=float)
    parser.add_argument("--vram-gb", type=float)
    parser.add_argument("--gpu", action="store_true", help="Indique qu'un GPU est recommandé.")
    parser.add_argument("--output", default="visionlab-models.json")
    args = parser.parse_args()

    manifest = build_manifest(args)
    output = Path(args.output).expanduser().resolve()
    output.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Manifeste créé : {output}")
    print("Joindre ce fichier et tous les fichiers de modèles référencés à la même GitHub Release.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
