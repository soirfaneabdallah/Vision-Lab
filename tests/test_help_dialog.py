from pathlib import Path

from fishid.ui.help_dialog import _split_sections


def test_user_guide_is_split_into_comprehensive_sections():
    guide = Path(__file__).resolve().parents[1] / "docs" / "GUIDE_UTILISATEUR.md"
    markdown = guide.read_text(encoding="utf-8")

    sections = _split_sections(markdown)
    titles = [title for title, _body in sections]

    assert "1. À quoi sert Vision Lab ?" in titles
    assert "2. Repérer les zones de l'interface" in titles
    assert "8. Sélectionner, déplacer, redimensionner et corriger une boîte" in titles
    assert "11. Préparer un jeu de données dans l'Atelier" in titles
    assert "15. Résoudre les problèmes courants" in titles
    assert "17. Glossaire" in titles


def test_user_guide_documents_real_workflows_and_shortcuts():
    guide = Path(__file__).resolve().parents[1] / "docs" / "GUIDE_UTILISATEUR.md"
    markdown = guide.read_text(encoding="utf-8").lower()

    for phrase in (
        "clic droit",
        "déplacer une boîte",
        "redimensionner une boîte",
        "construire et exporter le dataset",
        "vérifier le modèle",
        "journal des événements",
        "ctrl + maj + c",
        "ctrl + alt + z",
        "maj + →",
    ):
        assert phrase in markdown
