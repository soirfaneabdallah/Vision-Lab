from pathlib import Path

from fishid.ui.help_dialog import _split_sections


def test_user_guide_is_split_into_readable_sections():
    guide = Path(__file__).resolve().parents[1] / "docs" / "GUIDE_UTILISATEUR.md"
    markdown = guide.read_text(encoding="utf-8")

    sections = _split_sections(markdown)
    titles = [title for title, _body in sections]

    assert "1. Découvrir l'interface" in titles
    assert "3. Contrôler le visualiseur" in titles
    assert "7. Raccourcis clavier" in titles
    assert "8. Conseils et dépannage" in titles


def test_user_guide_documents_context_menu_and_shortcuts():
    guide = Path(__file__).resolve().parents[1] / "docs" / "GUIDE_UTILISATEUR.md"
    markdown = guide.read_text(encoding="utf-8")

    assert "clic droit" in markdown.lower()
    assert "Ctrl + Maj + C" in markdown
    assert "Ctrl + Alt + Z" in markdown
    assert "Maj + →" in markdown
