"""Live catalogue discovery from the official Ultralytics model index.

The page is the source of truth for model families, supported tasks and
availability. The parser deliberately does not infer benchmark metrics,
checkpoint URLs, or compatibility from a model's name.
"""
from __future__ import annotations

import re
import urllib.error
import urllib.request
from datetime import datetime, timezone
from html.parser import HTMLParser
from typing import Any

CATALOG_URL = "https://docs.ultralytics.com/models"
USER_AGENT = "VisionLab-ModelCenter/2.0"


def _clean(value: str) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


class _ModelIndexParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables: list[list[list[str]]] = []
        self._table_depth = 0
        self._row: list[str] | None = None
        self._cell: list[str] | None = None
        self._capture = False
        self._text: list[str] = []
        self._all_text: list[str] = []
        self._links: list[tuple[str, str]] = []
        self._heading = None
        self.headings = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "table":
            self._table_depth += 1
            if self._table_depth == 1:
                self.tables.append([])
        elif self._table_depth == 1 and tag == "tr":
            self._row = []
        elif self._table_depth == 1 and tag in {"td", "th"}:
            self._cell = []
        elif tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            self._heading = []
        elif tag == "a":
            self._capture = True
            self._text = []
            self._link_href = attrs.get("href", "")

    def handle_endtag(self, tag):
        if tag in {"h1", "h2", "h3", "h4", "h5", "h6"} and self._heading is not None:
            heading_text = _clean("".join(self._heading))
            if heading_text:
                self.headings.append(heading_text)
            self._heading = None
        elif tag == "a" and self._capture:
            label = _clean("".join(self._text))
            if label:
                self._links.append((label, getattr(self, "_link_href", "")))
            self._capture = False
        elif self._table_depth == 1 and tag in {"td", "th"} and self._cell is not None:
            self._row.append(_clean("".join(self._cell)))
            self._cell = None
        elif self._table_depth == 1 and tag == "tr" and self._row is not None:
            if self._row:
                self.tables[-1].append(self._row)
            self._row = None
        elif tag == "table" and self._table_depth:
            self._table_depth -= 1

    def handle_data(self, data):
        text = _clean(data)
        if not text:
            return
        self._all_text.append(text)
        if self._capture:
            self._text.append(text)
        if self._heading is not None:
            self._heading.append(text)
        if self._cell is not None:
            self._cell.append(text)


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def _availability(name: str, tasks: str, modes: str, context: str) -> tuple[str, str]:
    lowered = (name + " " + tasks + " " + modes + " " + context).lower()
    if "coming soon" in lowered or "upcoming" in lowered or "preview" in lowered:
        return "preview", "Aperçu officiel ; poids ou prise en charge non garantis."
    if name.upper() == "YOLOV4" or tasks.lower() == "none":
        return "reference", "Référence d'architecture uniquement."
    if name.upper() == "YOLOV6":
        return "limited", "Architecture prise en charge ; poids préentraînés Ultralytics non hébergés."
    if name.upper() == "YOLOV7":
        return "export_only", "Utilisation via export ONNX ou TensorRT compatible."
    if name.upper() == "SAM 3":
        return "limited", "Poids officiels soumis à des conditions d'accès sur Hugging Face."
    if name.upper() == "YOLO-NAS":
        return "limited", "Modèle maintenu pour l'inférence/export ; projet amont non activement maintenu."
    return "released", "Famille répertoriée dans l'index officiel Ultralytics."


def parse_ultralytics_model_index(html: str) -> dict[str, Any]:
    parser = _ModelIndexParser()
    parser.feed(html)
    chosen = None
    for table in parser.tables:
        if table and any("model" == cell.lower() for cell in table[0]) and any(
            "tasks" == cell.lower() for cell in table[0]
        ):
            chosen = table
            break
    if chosen is None:
        raise ValueError("Le tableau officiel des modèles Ultralytics est introuvable.")

    header = [cell.lower() for cell in chosen[0]]
    models = []
    for cells in chosen[1:]:
        if len(cells) < 3:
            continue
        row = dict(zip(header, cells))
        name = _clean(row.get("model", ""))
        name = re.sub(r"\s*[🚀⭐]?\s*NEW$", "", name, flags=re.IGNORECASE).strip()
        if not name:
            continue
        tasks = _clean(row.get("tasks", ""))
        modes = _clean(row.get("modes", ""))
        use_case = _clean(row.get("choose it for", row.get("choose it for ", "")))
        status, availability_note = _availability(name, tasks, modes, "")
        slug = _slug(name)
        checkpoint_prefixes = {
            "YOLO26": "yolo26",
            "YOLO11": "yolo11",
            "YOLO12": "yolo12",
            "YOLOv8": "yolov8",
        }
        prefix = checkpoint_prefixes.get(name)
        detection_checkpoints = (
            [f"{prefix}{scale}.pt" for scale in ("n", "s", "m", "l", "x")]
            if prefix and "Detect" in tasks
            else []
        )
        if name == "YOLOv10":
            detection_checkpoints = [
                f"yolov10{scale}.pt" for scale in ("n", "s", "m", "b", "l", "x")
            ]
        elif name == "YOLOv9":
            detection_checkpoints = [
                f"yolov9{scale}.pt" for scale in ("t", "s", "m", "c", "e")
            ]
        elif name == "YOLOv5":
            detection_checkpoints = [
                f"yolov5{scale}u.pt" for scale in ("n", "s", "m", "l", "x")
            ]
        license_note = (
            "AGPL-3.0 selon la documentation Ultralytics ; vérifier les obligations "
            "de licence avant distribution ou intégration propriétaire."
            if name.upper() in {"YOLO26", "YOLO11", "YOLOV8", "YOLOV5"}
            else "Licence à vérifier sur la page officielle de cette famille."
        )
        models.append({
            "id": slug,
            "name": name,
            "tasks": [item.strip() for item in re.split(r",|·", tasks) if item.strip()],
            "modes": [item.strip() for item in re.split(r",", modes) if item.strip()],
            "use_case": use_case,
            "detection_checkpoints": detection_checkpoints,
            "license_note": license_note,
            "availability": status,
            "availability_note": availability_note,
            "official_url": f"{CATALOG_URL}/{slug}",
            "source_url": CATALOG_URL,
            "selection_only": True,
            "runtime_compatible": False,
        })

    # Les titres annonçant de futurs modèles sont suivis, même
    # lorsqu'ils ne figurent pas encore dans le tableau des modèles publiés.
    known_names = {item["name"].casefold() for item in models}
    for heading in parser.headings:
        if not re.search(r"coming soon|upcoming|preview|à venir", heading, re.IGNORECASE):
            continue
        candidate = re.split(r"\s*[—–:-]\s*", heading, maxsplit=1)[0].strip()
        if not candidate or candidate.casefold() in known_names:
            continue
        slug = _slug(candidate)
        models.insert(0, {
            "id": slug,
            "name": candidate,
            "tasks": [],
            "modes": [],
            "use_case": "Modèle annoncé dans la documentation officielle ; détails en attente.",
            "detection_checkpoints": [],
            "license_note": "À vérifier lors de la publication officielle.",
            "availability": "preview",
            "availability_note": (
                "Annonce / aperçu officiel ; aucun poids ni support d'exécution "
                "n'est considéré comme disponible à ce stade."
            ),
            "official_url": f"{CATALOG_URL}/{slug}",
            "source_url": CATALOG_URL,
            "selection_only": True,
            "runtime_compatible": False,
        })
        known_names.add(candidate.casefold())

    if not models:
        raise ValueError("L'index Ultralytics n'a renvoyé aucun modèle exploitable.")

    return {
        "source": "Ultralytics official documentation",
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "source_url": CATALOG_URL,
        "models": models,
        "model_count": len(models),
    }


def fetch_ultralytics_model_catalog(timeout: int = 15) -> dict[str, Any]:
    """Fetch the official index on demand; no third-party catalogue is used."""
    request = urllib.request.Request(
        CATALOG_URL,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=max(3, int(timeout))) as response:
            if response.status != 200:
                raise RuntimeError(f"Ultralytics a répondu HTTP {response.status}.")
            html = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Erreur HTTP Ultralytics {exc.code} : {exc.reason}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Connexion au catalogue Ultralytics impossible : {exc.reason}") from exc
    return parse_ultralytics_model_index(html)
