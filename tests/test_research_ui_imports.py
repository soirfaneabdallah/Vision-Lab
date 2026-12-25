import unittest


class ResearchUiImportTests(unittest.TestCase):
    def test_research_workspaces_are_importable(self):
        from fishid.ui.dataset_studio import DatasetStudioDialog
        from fishid.ui.prediction_review import PredictionReviewDialog
        from fishid.ui.heatmap_dialog import HeatmapDialog
        from fishid.ui.analytics_dashboard import AnalyticsDashboard

        self.assertTrue(DatasetStudioDialog)
        self.assertTrue(PredictionReviewDialog)
        self.assertTrue(HeatmapDialog)
        self.assertTrue(AnalyticsDashboard)


if __name__ == "__main__":
    unittest.main()
