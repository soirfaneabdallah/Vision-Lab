# fishid/controllers/history_handler.py
import json
from PySide6.QtWidgets import QMessageBox
from fishid.ui.history_dialog import HistoryDialog


class HistoryHandler:
    def __init__(self, session_history):
        self.session_history = session_history

    def show_history(self, parent):
        history = self.session_history.load()
        if not history:
            QMessageBox.information(parent, "Historique vide", "Aucune session enregistrée.")
            return
        def delete_callback(session_id):
            self.session_history.delete(session_id)
        dialog = HistoryDialog(parent, history, delete_callback)
        dialog.exec()