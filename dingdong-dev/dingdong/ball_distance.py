"""One-point pinhole calibration using normalized ball diameter p/image_width."""
from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path


@dataclass
class BallDistance:
    reference_distance_mm: float = 0
    reference_size: float = 0
    stop_distance_mm: float = 500
    full_speed_distance_mm: float = 1200
    max_distance_mm: float = 2000
    min_diameter_px: float = 8

    @property
    def calibrated(self):
        return self.reference_distance_mm > 0 and self.reference_size > 0

    @classmethod
    def load(cls, path):
        path = Path(path)
        model = cls(**json.loads(path.read_text(encoding="utf-8"))) if path.exists() else cls()
        for name, value in vars(model).items():
            if type(value) not in (int, float) or not math.isfinite(value):
                raise ValueError(f"Invalid distance parameter: {name}")
        if not (0 <= model.reference_distance_mm <= 5000 and 0 <= model.reference_size <= 1
                and 100 <= model.stop_distance_mm < model.full_speed_distance_mm <= model.max_distance_mm <= 5000
                and 6 <= model.min_diameter_px <= 100):
            raise ValueError("Invalid distance calibration or follow range")
        if (model.reference_distance_mm == 0) != (model.reference_size == 0):
            raise ValueError("Distance and reference size must both be calibrated")
        return model

    def estimate(self, size):
        if not self.calibrated or not math.isfinite(size) or size <= 0:
            return None
        # Z = f*D/p; f*D = p_ref*Z_ref. Normalizing p handles image resizing.
        return self.reference_distance_mm * self.reference_size / size

    def save_reference(self, path, distance_mm, size):
        if not (math.isfinite(distance_mm) and 200 <= distance_mm <= 5000
                and math.isfinite(size) and 0 < size <= 0.5):
            raise ValueError("Invalid reference measurement")
        self.reference_distance_mm, self.reference_size = distance_mm, size
        path = Path(path)
        temporary = path.with_name(path.name + ".tmp")
        temporary.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary.replace(path)


def select_candidates(detections, width, last_box=None):
    """Acquire near image centre; retain only spatially consistent candidates."""
    selected = []
    for detection in detections:
        x1, y1, x2, y2 = map(float, detection[:4])
        cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
        diameter = max(x2 - x1, y2 - y1)
        if last_box is None:
            if abs(cx - width / 2) <= width * 0.20:
                selected.append(detection)
        else:
            a, b, c, d = last_box
            previous_diameter = max(c - a, d - b)
            shift = math.hypot(cx - (a + c) / 2, cy - (b + d) / 2)
            if (0.55 * previous_diameter <= diameter <= 1.8 * previous_diameter
                    and shift <= max(width * 0.035, previous_diameter * 1.5)):
                selected.append(detection)
    return selected
