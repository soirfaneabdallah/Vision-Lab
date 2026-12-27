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
) -> bool:
    """Enregistre un instantané dans le stockage auquel appartient la session."""
    tracks = getattr(registry, "tracks", None)
    if not tracks:
        return False

    statistics = stats_builder(registry.summary())
    session_history.add_session(
        registry.source, statistics, {}, source_session_id=str(session_prefix or "")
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
