"""Abstract object detector interface and STANAG 4676 / AEDP-12 mock detector for Decosis_CID.

Future AI models implement ObjectDetector.detect() and return DetectedObject instances
populated with AEDP-12 ObjectClass (APP-6D) and ID1241 (STANAG 1241) metadata without
changing the NGVA 1.0 XCDR2 DDS transport layer.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import List, Optional

from ngva_xcdr2_common import (
    Stanag4676Id1241,
    Stanag4676ObjectClass,
    build_app6d_sidc,
    resolve_stanag4676_classification,
)
from plevid_receiver import Coordinate, KlvMetadata


@dataclass
class DetectedObject:
    object_type: str  # Canonical class key ("tank" | "autobus" | "clovek" | ...)
    confidence: float
    coordinate: Coordinate
    object_class: Optional[Stanag4676ObjectClass] = None
    id1241: Optional[Stanag4676Id1241] = None
    sidc: str = ""

    def __post_init__(self) -> None:
        canonical, resolved_cls, resolved_id = resolve_stanag4676_classification(
            self.object_type,
            self.object_class,
            self.id1241,
        )
        self.object_type = canonical
        self.object_class = resolved_cls
        self.id1241 = resolved_id
        if not self.sidc:
            self.sidc = build_app6d_sidc(resolved_cls, resolved_id)


class ObjectDetector(ABC):
    @abstractmethod
    def detect(self, jpeg_bytes: bytes, klv: Optional[KlvMetadata]) -> List[DetectedObject]:
        """Return detected objects for a given video frame and KLV metadata."""


class MockBasicObjectDetector(ObjectDetector):
    """Deterministic detector mapping test frames to 3 STANAG 4676 / AEDP-12 classes:
    - cervena.jpg -> tank    (APP-6D 15:120200, STANAG 1241 HOSTILE / LAND)
    - modra.jpg   -> autobus (APP-6D 15:160303, STANAG 1241 NEUTRAL / LAND)
    - zelena.jpg  -> clovek  (APP-6D 27:110000, STANAG 1241 NEUTRAL / LAND)
    """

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
