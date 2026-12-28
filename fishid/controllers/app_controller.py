"""Gestion des paramètres et séparation des profils Vision Lab.

Le profil de développement est volontairement distinct du profil distribué.
L'application installée conserve son espace utilisateur dans QSettings et dans
%LOCALAPPDATA%\\Vision Lab, indépendamment du dossier d'installation.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtCore import QSettings


DEFAULT_SETTINGS = {
    "mode": "fish",
    "frame_interval": 10,
    "review_each_prediction": False,
    "conf_threshold": 0.4,
    "anomaly_threshold": 0.9,
    "save_predictions": False,
    "save_mode": "best",
    "output_dir": "",
    "project_library_dir": "",
    "active_project_id": "",
    "report_author": "Vision Lab",
    "research_institution": "",
    "research_project": "",
    "research_dataset": "",
    "research_protocol": "",
    "use_gpu": False,
    "theme": "dark",
    "buffer_enabled": True,
    "buffer_frames": 60,
    "performance_monitoring_enabled": False,
    "active_detector_model": "",
}

# L'ancien profil distribué était explicitement enregistré sous Settings.
LEGACY_ORGANIZATION = "VisionLab"
LEGACY_APPLICATION = "Settings"
PROFILE_ORGANIZATION = "VisionLab"
PROFILE_APPLICATION = "Vision Lab"
DEVELOPMENT_ORGANIZATION = "VisionLabDevelopment"
DEVELOPMENT_APPLICATION = "Settings"
MIGRATION_KEY = "_internal/profile_migration_v1"


def _is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def _settings_store() -> QSettings:
    """Retourne le profil correspondant au contexte d'exécution."""
    if _is_frozen():
        return QSettings(PROFILE_ORGANIZATION, PROFILE_APPLICATION)
    return QSettings(DEVELOPMENT_ORGANIZATION, DEVELOPMENT_APPLICATION)


def _local_user_data_root() -> Path:
    base = Path(
        os.environ.get("LOCALAPPDATA")
        or (Path.home() / "AppData" / "Local")
    )
    return (base / "Vision Lab").resolve()


def _is_safe_legacy_data_path(path_value: object) -> bool:
    """Valide un ancien emplacement sans réimporter le dossier du dépôt.

    Les données locales standards sont sous AppData. Un emplacement externe
    choisi explicitement par l'utilisateur est également conservé s'il existe
    déjà et contient des marqueurs Vision Lab. Tout chemin du dépôt, de build
    ou d'exécution source est refusé.
    """
    raw = str(path_value or "").strip()
    if not raw:
        return False
    try:
        candidate = Path(os.path.expandvars(os.path.expanduser(raw))).resolve()
        user_root = _local_user_data_root()
        if candidate == user_root or user_root in candidate.parents:
            return True

        source_root = Path(__file__).resolve().parents[2]
        if candidate == source_root or source_root in candidate.parents:
            return False

        markers = (
            candidate / "session_history.json",
            candidate / "annotations",
            candidate / "projects",
            candidate / "experiments",
            candidate / "sessions",
        )
        return candidate.is_dir() and any(marker.exists() for marker in markers)
    except (OSError, RuntimeError, ValueError):
        return False


def _migrate_legacy_installed_settings(target: QSettings) -> None:
    """Migre les préférences des versions installées sans importer le dossier dev.

    Les chemins de stockage ne sont repris que s'ils se trouvent déjà dans
    %LOCALAPPDATA%\\Vision Lab. Un ancien chemin relatif (par ex. ./output) ou
    un chemin du dépôt de développement est volontairement ignoré.
    """
    if target.value(MIGRATION_KEY, False, type=bool):
        return

    legacy = QSettings(LEGACY_ORGANIZATION, LEGACY_APPLICATION)
    legacy_values = {
        key: legacy.value(key)
        for key in DEFAULT_SETTINGS
        if legacy.contains(key)
    }

    for key, value in legacy_values.items():
        if key in {"output_dir", "project_library_dir"}:
            if _is_safe_legacy_data_path(value):
                target.setValue(key, value)
            continue
        if key == "active_project_id":
            # Un identifiant seul n'est pas suffisant pour restaurer un projet.
            # Il ne sera migré que si un espace projet local a aussi été accepté.
            continue
        target.setValue(key, value)

    # Ne restaurer le projet actif que si sa bibliothèque est bien locale.
    legacy_library = legacy.value("project_library_dir", "")
    legacy_output = legacy.value("output_dir", "")
    accepted_library = (
        legacy_library if _is_safe_legacy_data_path(legacy_library)
        else legacy_output if _is_safe_legacy_data_path(legacy_output)
        else ""
    )
    legacy_project_id = str(legacy.value("active_project_id", "") or "").strip()
    if accepted_library and legacy_project_id:
        project_manifest = (
            Path(str(accepted_library)).expanduser()
            / "projects" / legacy_project_id / "project.json"
        )
        if project_manifest.is_file():
            target.setValue("active_project_id", legacy_project_id)

    target.setValue(MIGRATION_KEY, True)
    target.sync()


def _coerce_setting(value, default):
    if isinstance(default, bool):
        if isinstance(value, str):
            return value.strip().lower() in {"true", "1", "yes", "on"}
        return bool(value)
    if isinstance(default, int) and not isinstance(default, bool):
        try:
            return int(value)
        except (TypeError, ValueError):
            return default
    if isinstance(default, float):
        try:
            return float(value)
        except (TypeError, ValueError):
            return default
    return value


def load_settings():
    settings = _settings_store()
    if _is_frozen():
        _migrate_legacy_installed_settings(settings)

    values = {}
    for key, default in DEFAULT_SETTINGS.items():
        value = settings.value(key, default)
        values[key] = _coerce_setting(value, default)
    return values


def save_settings(settings_dict):
    settings = _settings_store()
    for key, value in settings_dict.items():
        if key in DEFAULT_SETTINGS:
            settings.setValue(key, value)
    settings.sync()
