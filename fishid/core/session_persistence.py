"""Persistance explicite des sessions avant tout changement de stockage."""
from __future__ import annotations


def persist_session_snapshot(
    *,
    registry,
    session_prefix: str,
    session_history,
    active_project,
    project_manager,
    stats_builder,
    mode: str | None = None,
) -> bool:
    """Enregistre un instantané dans le stockage auquel appartient la session."""
    tracks = getattr(registry, "tracks", None)
    if not tracks:
        return False

    statistics = stats_builder(registry.summary())
    session_history.add_session(
        registry.source,
        statistics,
        {},
        source_session_id=str(session_prefix or ""),
        mode=mode,
    )
    if active_project:
        project_manager.register_resource(
            active_project["project_id"],
            "sessions",
            str(session_prefix or ""),
            label=str(registry.source or "Session vidéo"),
            verified=True,
        )
    return True



def session_signature(registry, session_prefix: str) -> tuple:
    """Identifie le contenu d'une session, pas seulement son nombre de pistes.

    Une piste déjà connue peut recevoir de nouvelles observations après une
    pause/reprise ; celles-ci doivent invalider le dernier instantané sauvegardé.
    """
    tracks = getattr(registry, "tracks", None) or {}
    total_observations = 0
    for track in tracks.values():
        if isinstance(track, dict):
            try:
                total_observations += max(0, int(track.get("frames", 0) or 0))
            except (TypeError, ValueError, OverflowError):
                continue
    try:
        untracked = max(0, int(getattr(registry, "untracked", 0) or 0))
    except (TypeError, ValueError, OverflowError):
        untracked = 0
    return (
        str(session_prefix or ""),
        len(tracks),
        total_observations,
        untracked,
    )
