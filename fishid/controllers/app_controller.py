"""Gestion des paramètres et séparation des profils Vision Lab.

Le profil de développement est distinct du profil distribué. Une installation
neuve lit exclusivement son propre profil QSettings : aucun réglage du dépôt,
aucun historique de développement et aucune ancienne configuration ambiguë
ne sont importés automatiquement.

Les préférences d'un utilisateur déjà installé restent dans le profil distribué
et sont donc conservées lors des mises à jour.
"""
from __future__ import annotations

import os
import sys

from PySide6.QtCore import QSettings


DEFAULT_SETTINGS = {
    "mode": "fish",
    "frame_interval": 10,
    "event_gap_frames": 5,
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

PROFILE_ORGANIZATION = "VisionLab"
PROFILE_APPLICATION = "Vision Lab"
DEVELOPMENT_ORGANIZATION = "VisionLabDevelopment"
DEVELOPMENT_APPLICATION = "Settings"


def _is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def get_settings_store() -> QSettings:
    """Retourne le profil propre à l'application installée ou au développement."""
    if _is_frozen():
        return QSettings(PROFILE_ORGANIZATION, PROFILE_APPLICATION)
    return QSettings(DEVELOPMENT_ORGANIZATION, DEVELOPMENT_APPLICATION)


def _coerce_setting(value, default):
    """Convertit les valeurs persistées sans perdre le type du paramètre."""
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
    """Charge les préférences du profil courant, avec les valeurs par défaut.

    Un profil inexistant est naturellement initialisé avec DEFAULT_SETTINGS.
    Aucune migration depuis le profil historique « VisionLab/Settings » n'est
    effectuée : ce dernier a aussi été utilisé pendant le développement et ne
    permet pas de distinguer de façon fiable les réglages développeur de ceux
    d'un ancien utilisateur.

    Les mises à jour conservent le profil distribué « VisionLab/Vision Lab ».
    """
    settings = get_settings_store()
    values = {}
    for key, default in DEFAULT_SETTINGS.items():
        value = settings.value(key, default)
        values[key] = _coerce_setting(value, default)
    return values


def save_settings(settings_dict):
    """Enregistre uniquement les paramètres explicitement pris en charge."""
    settings = get_settings_store()
    for key, value in settings_dict.items():
        if key in DEFAULT_SETTINGS:
            settings.setValue(key, value)
    settings.sync()
