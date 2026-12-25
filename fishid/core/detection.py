# core/detection.py
class Detection:
    def __init__(self, frame_idx: int, timestamp_ms: int, class_id: int, class_name: str, confidence: float, bbox: list[int], source_image_path: str = "", prediction_id: str = "", frame_width: int = 0, frame_height: int = 0):
        """
        Args:
            frame_idx (int): Index de la frame où la détection a eu lieu.
            timestamp_ms (int): Timestamp de la frame en millisecondes.
            class_id (int): ID numérique de la classe détectée.
            class_name (str): Nom textuel de la classe détectée.
            confidence (float): Score de confiance de la détection.
            bbox (list[int]): Boîte englobante [x_min, y_min, x_max, y_max].
        """
        self.frame_idx = frame_idx
        self.timestamp_ms = timestamp_ms
        self.class_id = class_id
        self.class_name = class_name
        self.confidence = confidence
        self.bbox = bbox
        self.track_id = None
        self.track_key = None  # (source, segment, track_id)
        self.source_image_path = str(source_image_path or "")
        self.prediction_id = str(prediction_id or "")
        self.frame_width = int(frame_width or 0)
        self.frame_height = int(frame_height or 0)
