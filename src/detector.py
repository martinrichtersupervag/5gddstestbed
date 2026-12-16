"""Abstract object detector interface and mock 3-class detector for Decosis_CID.

Future AI models implement ObjectDetector.detect() without changing NGVA/STANAG layers.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import List, Optional

from plevid_receiver import Coordinate, KlvMetadata


@dataclass
class DetectedObject:
    object_type: str  # STANAG 4676 basic class: "tank" | "autobus" | "clovek"
    confidence: float
    coordinate: Coordinate


class ObjectDetector(ABC):
    @abstractmethod
    def detect(self, jpeg_bytes: bytes, klv: Optional[KlvMetadata]) -> List[DetectedObject]:
        """Return detected objects for a given video frame and KLV metadata."""


class MockBasicObjectDetector(ObjectDetector):
    """Deterministic placeholder detector mapping test frames to 3 basic classes."""

    _IMAGE_TO_CLASS = {
        "cervena.jpg": ("tank", 0.94),
        "modra.jpg": ("autobus", 0.91),
        "zelena.jpg": ("clovek", 0.89),
    }
    _FALLBACK_CLASSES = [("tank", 0.90), ("autobus", 0.88), ("clovek", 0.86)]

    def detect(self, jpeg_bytes: bytes, klv: Optional[KlvMetadata]) -> List[DetectedObject]:
        if klv and klv.image_name in self._IMAGE_TO_CLASS:
            obj_type, conf = self._IMAGE_TO_CLASS[klv.image_name]
        else:
            idx = (klv.frame_id if klv else len(jpeg_bytes)) % 3
            obj_type, conf = self._FALLBACK_CLASSES[idx]

        coord = (
            klv.coordinates[0]
            if (klv and klv.coordinates)
            else Coordinate(lat=49.1951, lon=16.6068, alt=250.0)
        )
        return [DetectedObject(object_type=obj_type, confidence=conf, coordinate=coord)]
