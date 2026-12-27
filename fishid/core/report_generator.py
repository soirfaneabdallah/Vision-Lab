# fishid/core/report_generator.py
from fpdf import FPDF
import os
import datetime
from PIL import Image as PILImage
import tempfile
import math

DPI = 200                           # résolution d'impression nette
DESIRED_IMG_WIDTH_MM = 50           # largeur souhaitée d'une image (mm)
SPACING_MM = 8                      # espace horizontal entre images
LEGEND_HEIGHT = 6                   # hauteur de la légende
LINE_SPACING = 4                    # espace vertical entre les lignes

class FishIDPDF(FPDF):
    def __init__(self, logo_path, author="Vision Lab"):
        super().__init__()
        self.logo_path = logo_path
        self.author = author

    def header(self):
        if self.logo_path and os.path.exists(self.logo_path):
            self.image(self.logo_path, x=10, y=5, h=20)
        self.set_font("Helvetica", "B", 18)
        self.set_text_color(30, 60, 120)
        self.cell(0, 10, "Vision Lab - Rapport d'analyse", ln=True, align="C")
        self.set_draw_color(30, 60, 120)
        self.set_line_width(0.5)
        self.line(10, self.get_y() + 2, 200, self.get_y() + 2)
        self.ln(8)

    def footer(self):
        self.set_y(-15)
        self.set_x(self.l_margin)
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(100, 100, 100)
        usable_width = self.w - self.l_margin - self.r_margin
        half_width = usable_width / 2
        self.cell(half_width, 10, f"Page {self.page_no()}/{{nb}}", align="C")
        self.cell(half_width, 10, f"Créé par {self.author}", align="R")


class ReportGenerator:
    def __init__(
        self,
        output_dir="output",
        video_name="",
        author="Vision Lab",
        logo_path=None,
        research_metadata=None,
    ):
        self.output_dir = output_dir
        self.video_name = video_name
        self.author = author
        self.research_metadata = research_metadata or {}
        if logo_path and os.path.exists(logo_path):
            self.logo_path = logo_path
        else:
            from fishid.utils import find_asset_path
            self.logo_path = find_asset_path("assets/logos/icon.png")

    def generate(self, stats: dict, best_images: dict, filename="rapport_fishid.pdf", analysis_data=None):
        pdf = FishIDPDF(self.logo_path, self.author)
        pdf.alias_nb_pages()
        pdf.add_page()
        pdf.set_auto_page_break(auto=True, margin=20)

        # --- Informations générales ---
        pdf.set_font("Helvetica", "", 12)
        pdf.set_text_color(40, 40, 40)
        pdf.cell(0, 8, f"Date : {datetime.datetime.now().strftime('%d/%m/%Y %H:%M')}", ln=True)
        pdf.cell(0, 8, f"Vidéo : {self.video_name}", ln=True)
        pdf.cell(0, 8, f"Durée d'analyse : {stats.get('duration', 'N/A')}", ln=True)

        metadata_rows = (
            ("Institution", self.research_metadata.get("institution")),
            ("Projet", self.research_metadata.get("project")),
            ("Jeu de données", self.research_metadata.get("dataset")),
            ("Protocole", self.research_metadata.get("protocol")),
            ("Source analysée", self.research_metadata.get("source")),
            ("Session", self.research_metadata.get("session")),
            ("Mode d'analyse", self.research_metadata.get("mode")),
            ("Modèle actif", self.research_metadata.get("model")),
            ("Seuil de confiance", self.research_metadata.get("confidence_threshold")),
            ("Intervalle d'analyse (frames)", self.research_metadata.get("frame_interval")),
            ("Frames absentes avant événement", self.research_metadata.get("event_gap_frames")),
            ("GPU demandé", self.research_metadata.get("gpu_enabled")),
            ("Latence moyenne d'inférence", self.research_metadata.get("inference_latency")),
            ("Débit moyen d'inférence", self.research_metadata.get("inference_fps")),
        )
        present_metadata = [
            (label, str(value).strip())
            for label, value in metadata_rows
            if value is not None and str(value).strip()
        ]
        if present_metadata:
            pdf.ln(2)
            pdf.set_font("Helvetica", "B", 11)
            pdf.cell(0, 7, "Traçabilité scientifique", ln=True)
            pdf.set_font("Helvetica", "", 10)
            for label, value in present_metadata:
                pdf.set_x(pdf.l_margin)
                pdf.multi_cell(pdf.w - pdf.l_margin - pdf.r_margin, 6, f"{label} : {value}")
        pdf.ln(5)

        # --- Résumé des indices ---
        pdf.set_font("Helvetica", "B", 14)
        pdf.set_text_color(30, 60, 120)
        pdf.cell(0, 10, "Indices de diversité", ln=True)
        pdf.set_font("Helvetica", "", 11)
        pdf.set_text_color(40, 40, 40)
        pdf.cell(0, 8, f"Abondance totale : {stats.get('total', 0)}", ln=True)
        pdf.cell(0, 8, f"Espèces distinctes : {stats.get('species', 0)}", ln=True)
        pdf.cell(0, 8, f"Images inconnues : {stats.get('anomalies', 0)}", ln=True)
        pdf.cell(0, 8, f"Richesse spécifique : {stats.get('richness', 0)}", ln=True)
        pdf.cell(0, 8, f"Indice de Shannon (H') : {stats.get('shannon', 0):.2f}", ln=True)
        pdf.cell(0, 8, f"Indice de Simpson (1-D) : {stats.get('simpson', 0):.3f}", ln=True)
        pdf.cell(0, 8, f"Équitabilité de Pielou (J') : {stats.get('pielou', 0):.3f}", ln=True)
        pdf.ln(6)

        # --- Tableau des espèces ---
        pdf.set_font("Helvetica", "B", 14)
        pdf.set_text_color(30, 60, 120)
        pdf.cell(0, 10, "Espèces détectées", ln=True)
        pdf.set_fill_color(230, 240, 250)
        pdf.set_font("Helvetica", "B", 10)
        pdf.cell(65, 8, "Espèce", border=1, fill=True)
        pdf.cell(25, 8, "Effectif", border=1, fill=True, align="C")
        pdf.cell(35, 8, "Confiance moy.", border=1, fill=True, align="C")
        pdf.cell(35, 8, "% Abondance", border=1, fill=True, align="C")
        pdf.ln()
        pdf.set_font("Helvetica", "", 10)
        for entry in stats.get('species_list', []):
            pdf.cell(65, 7, entry['name'][:40], border=1)
            pdf.cell(25, 7, str(entry['count']), border=1, align="C")
            pdf.cell(35, 7, f"{entry['confidence']:.1%}", border=1, align="C")
            pdf.cell(35, 7, f"{entry['abundance']:.1f} %", border=1, align="C")
            pdf.ln()
        pdf.ln(8)

        if analysis_data is not None:
            self._add_scientific_analysis(pdf, analysis_data)

        # --- Meilleures images – grille adaptative, centrée et sans débordement ---
        if best_images:
            pdf.set_font("Helvetica", "B", 14)
            pdf.set_text_color(30, 60, 120)
            pdf.cell(0, 10, "Meilleures images par espèce", ln=True)
            pdf.ln(4)

            margin = pdf.l_margin
            usable_width = pdf.w - 2 * margin

            # Nombre d'images par ligne en fonction de la largeur souhaitée
            n_per_line = max(1, int((usable_width + SPACING_MM) / (DESIRED_IMG_WIDTH_MM + SPACING_MM)))

            # Largeur réelle de chaque image (elles sont toutes de la même largeur)
            total_spacing = (n_per_line - 1) * SPACING_MM
            img_width = (usable_width - total_spacing) / n_per_line
            img_height = img_width   # carré

            image_items = list(best_images.items())
            if not image_items:
                pdf.ln(2)
                pdf.set_font("Helvetica", "I", 10)
                pdf.cell(0, 8, "Aucune image disponible.", ln=True)
                return

            y_current = pdf.get_y()
            idx = 0
            total = len(image_items)

            while idx < total:
                line = image_items[idx:idx + n_per_line]
                num_images = len(line)

                # Calcul de l'offset pour centrer la ligne (même s'il n'y a qu'une image)
                total_width = num_images * img_width + (num_images - 1) * SPACING_MM
                center_offset = (usable_width - total_width) / 2

                # Vérifier si la ligne tient dans la page
                if y_current + img_height + LEGEND_HEIGHT + LINE_SPACING > pdf.h - pdf.b_margin:
                    pdf.add_page()
                    y_current = pdf.get_y()

                for col, (class_name, img_path) in enumerate(line):
                    x = margin + center_offset + col * (img_width + SPACING_MM)
                    y = y_current

                    if os.path.exists(img_path):
                        try:
                            with PILImage.open(img_path) as pil_img:
                                if pil_img.mode != 'RGB':
                                    pil_img = pil_img.convert('RGB')
                                orig_w, orig_h = pil_img.size
                            if orig_w > 0 and orig_h > 0:
                                # Calcul de la taille en mm en conservant le ratio
                                if orig_w / orig_h > img_width / img_height:
                                    w_mm = img_width
                                    h_mm = img_width * orig_h / orig_w
                                else:
                                    h_mm = img_height
                                    w_mm = img_height * orig_w / orig_h

                                # Dimensions en pixels à la résolution DPI
                                px_w = int(w_mm * DPI / 25.4)
                                px_h = int(h_mm * DPI / 25.4)

                                # Redimensionnement LANCZOS
                                with PILImage.open(img_path) as pil_img:
                                    if pil_img.mode != 'RGB':
                                        pil_img = pil_img.convert('RGB')
                                    resized = pil_img.resize((px_w, px_h), PILImage.LANCZOS)
                                    with tempfile.NamedTemporaryFile(suffix='.png', delete=False) as tmp:
                                        resized.save(tmp.name, 'PNG')
                                        tmp_path = tmp.name

                                # Centrer dans la cellule
                                offset_x = x + (img_width - w_mm) / 2
                                offset_y = y + (img_height - h_mm) / 2
                                pdf.image(tmp_path, x=offset_x, y=offset_y, w=w_mm, h=h_mm)
                                os.unlink(tmp_path)
                            else:
                                raise ValueError("Dimensions nulles")
                        except Exception:
                            pdf.set_fill_color(230, 230, 230)
                            pdf.rect(x, y, img_width, img_height, style="DF")
                            pdf.set_font("Helvetica", "", 7)
                            pdf.set_xy(x, y + img_height/2 - 4)
                            pdf.cell(img_width, 8, "Image illisible", align="C")
                    else:
                        pdf.set_fill_color(230, 230, 230)
                        pdf.rect(x, y, img_width, img_height, style="DF")
                        pdf.set_font("Helvetica", "", 8)
                        pdf.set_xy(x, y + img_height/2 - 4)
                        pdf.cell(img_width, 8, "Image absente", align="C")

                    # Légende centrée sous l'image
                    pdf.set_xy(x, y + img_height + 1)
                    pdf.set_font("Helvetica", "", 8)
                    pdf.cell(img_width, LEGEND_HEIGHT, class_name[:35], align="C")

                y_current += img_height + LEGEND_HEIGHT + LINE_SPACING
                idx += n_per_line

            pdf.set_x(margin)

        # Sauvegarde du PDF (conservée dans generate, hors du bloc d'analyse optionnel).
        os.makedirs(self.output_dir, exist_ok=True)
        save_path = os.path.join(self.output_dir, filename)
        pdf.output(save_path)
        return save_path

    @staticmethod
    def _add_scientific_analysis(pdf, analysis_data):
        """Ajoute les métriques d'évaluation humaine et les figures scientifiques."""
        summary = getattr(analysis_data, "evaluation_summary", {}) or {}
        metrics = getattr(analysis_data, "classification_metrics", None)
        evaluation = getattr(analysis_data, "df_evaluation", None)
        detections = getattr(analysis_data, "df_detections", None)
        matrix = getattr(analysis_data, "confusion_matrix", None)
        temporal = getattr(analysis_data, "df_temporal_agg", None)

        if detections is not None and not detections.empty:
            pdf.set_font("Helvetica", "B", 13)
            pdf.set_text_color(30, 60, 120)
            pdf.cell(0, 9, "Données d'observation", ln=True)
            pdf.set_font("Helvetica", "", 10)
            pdf.set_text_color(40, 40, 40)
            pdf.set_x(pdf.l_margin)
            pdf.multi_cell(pdf.w - pdf.l_margin - pdf.r_margin, 6, f"Observations intégrées à l'analyse : {len(detections)}")
            sources = detections.source.astype(str).value_counts().to_dict() if "source" in detections else {}
            if sources:
                pdf.set_x(pdf.l_margin)
                pdf.set_x(pdf.l_margin)
                pdf.multi_cell(pdf.w - pdf.l_margin - pdf.r_margin, 6, "Origine des observations : " + "; ".join(f"{key} : {value}" for key, value in sorted(sources.items())))
            pdf.ln(3)

        if summary and int(summary.get("n_samples", 0) or 0) > 0:
            is_detection = "map50" in summary
            if pdf.get_y() > pdf.h - pdf.b_margin - 48:
                pdf.add_page()
            pdf.set_font("Helvetica", "B", 13)
            pdf.set_text_color(30, 60, 120)
            section_title = (
                "Évaluation de la détection d'objets"
                if is_detection else "Évaluation de la classification"
            )
            pdf.cell(0, 9, section_title, ln=True)
            pdf.set_font("Helvetica", "", 10)
            pdf.set_text_color(40, 40, 40)
            pdf.set_x(pdf.l_margin)
            if is_detection:
                description = (
                    "Les métriques sont calculées sur les boîtes humaines de référence. "
                    "L'appariement utilise la classe et un seuil IoU de 0,50 ; les "
                    "prédictions non appariées sont des faux positifs et les objets "
                    "non détectés sont des faux négatifs."
                )
                values = (
                    ("Boîtes de référence", str(int(summary.get("n_samples", 0)))),
                    ("mAP@0.50", f"{float(summary.get('map50', 0.0)):.1%}"),
                    ("Précision macro", f"{float(summary.get('macro_precision', 0.0)):.1%}"),
                    ("Rappel macro", f"{float(summary.get('macro_recall', 0.0)):.1%}"),
                    ("F1 macro", f"{float(summary.get('macro_f1_score', 0.0)):.1%}"),
                    ("F1 pondéré", f"{float(summary.get('weighted_f1_score', 0.0)):.1%}"),
                )
            else:
                description = (
                    "Les métriques ci-dessous sont calculées uniquement sur les annotations "
                    "humaines appariées à une prédiction du modèle. Elles ne représentent "
                    "pas une mesure sur toutes les détections non vérifiées."
                )
                values = (
                    ("Échantillons évalués", str(int(summary.get("n_samples", 0)))),
                    ("Accuracy", f"{float(summary.get('accuracy', 0.0)):.1%}"),
                    ("Précision macro", f"{float(summary.get('macro_precision', 0.0)):.1%}"),
                    ("Rappel macro", f"{float(summary.get('macro_recall', 0.0)):.1%}"),
                    ("F1 macro", f"{float(summary.get('macro_f1_score', 0.0)):.1%}"),
                    ("F1 pondéré", f"{float(summary.get('weighted_f1_score', 0.0)):.1%}"),
                )
            pdf.set_x(pdf.l_margin)
            pdf.multi_cell(pdf.w - pdf.l_margin - pdf.r_margin, 6, description)
            pdf.ln(2)
            for label, value in values:
                pdf.cell(65, 7, label, border=1)
                pdf.cell(45, 7, value, border=1, align="C")
                pdf.ln()
            pdf.ln(4)

            if metrics is not None and not metrics.empty:
                pdf.set_font("Helvetica", "B", 11)
                pdf.cell(0, 8, "Métriques par classe", ln=True)
                has_ap50 = "ap50" in metrics.columns
                if has_ap50:
                    widths = (48, 22, 24, 24, 24, 24)
                    headers = ("Classe", "Support", "Précision", "Rappel", "F1-score", "AP50")
                else:
                    widths = (58, 27, 27, 27, 27)
                    headers = ("Classe", "Support", "Précision", "Rappel", "F1-score")
                pdf.set_font("Helvetica", "B", 8)
                pdf.set_fill_color(230, 240, 250)
                for width, label in zip(widths, headers):
                    pdf.cell(width, 7, label, border=1, fill=True, align="C")
                pdf.ln()
                pdf.set_font("Helvetica", "", 8)
                for row in metrics.itertuples(index=False):
                    if pdf.get_y() > pdf.h - pdf.b_margin - 12:
                        pdf.add_page()
                    pdf.cell(widths[0], 7, str(row.class_name)[:28], border=1)
                    pdf.cell(widths[1], 7, str(int(row.support)), border=1, align="C")
                    pdf.cell(widths[2], 7, f"{float(row.precision):.1%}", border=1, align="C")
                    pdf.cell(widths[3], 7, f"{float(row.recall):.1%}", border=1, align="C")
                    pdf.cell(widths[4], 7, f"{float(row.f1_score):.1%}", border=1, align="C")
                    if has_ap50:
                        pdf.cell(widths[5], 7, f"{float(getattr(row, 'ap50', 0.0)):.1%}", border=1, align="C")
                    pdf.ln()
                pdf.ln(4)

            if evaluation is not None and not evaluation.empty and {"y_true", "y_pred"}.issubset(evaluation.columns):
                errors = evaluation[evaluation.y_true.astype(str) != evaluation.y_pred.astype(str)]
                pdf.set_font("Helvetica", "B", 11)
                pdf.cell(0, 8, f"Erreurs de classification : {len(errors)}", ln=True)
                if not errors.empty:
                    grouped = errors.groupby(["y_true", "y_pred"]).size().sort_values(ascending=False).head(12)
                    pdf.set_font("Helvetica", "B", 8)
                    pdf.set_fill_color(230, 240, 250)
                    pdf.cell(70, 7, "Classe de référence", border=1, fill=True)
                    pdf.cell(70, 7, "Classe prédite", border=1, fill=True)
                    pdf.cell(24, 7, "Effectif", border=1, fill=True, align="C")
                    pdf.ln()
                    pdf.set_font("Helvetica", "", 8)
                    for (truth, predicted), count in grouped.items():
                        if pdf.get_y() > pdf.h - pdf.b_margin - 12:
                            pdf.add_page()
                        pdf.cell(70, 7, str(truth)[:34], border=1)
                        pdf.cell(70, 7, str(predicted)[:34], border=1)
                        pdf.cell(24, 7, str(int(count)), border=1, align="C")
                        pdf.ln()
                pdf.ln(4)

        def add_figure(figure, title):
            if figure is None:
                return
            temporary_path = None
            try:
                with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as temporary:
                    temporary_path = temporary.name
                figure.savefig(temporary_path, dpi=180, bbox_inches="tight")
                pdf.add_page()
                pdf.set_font("Helvetica", "B", 13)
                pdf.set_text_color(30, 60, 120)
                pdf.cell(0, 9, title, ln=True)
                pdf.image(temporary_path, x=15, w=180)
            finally:
                figure.clear()
                if temporary_path and os.path.exists(temporary_path):
                    os.remove(temporary_path)

        if matrix is not None and not matrix.empty:
            try:
                from fishid.core.publication import build_confusion_matrix_figure
                add_figure(build_confusion_matrix_figure(matrix), "Matrice de confusion")
            except Exception:
                pass
        if temporal is not None and not temporal.empty:
            try:
                from fishid.core.publication import build_publication_figure
                add_figure(build_publication_figure(
                    temporal, plot_type="line",
                    title="Évolution temporelle des observations",
                    interval_label="Temps (s)",
                ), "Analyse temporelle")
            except Exception:
                pass

