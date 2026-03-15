from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"

if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from autopic import AutopicService


def build_sample_photo(path: Path) -> None:
    image = Image.new("RGB", (1200, 1600), color=(185, 220, 255))
    draw = ImageDraw.Draw(image)

    for y in range(900, 1600):
        blue_shift = int((y - 900) * 0.04)
        draw.line([(0, y), (1200, y)], fill=(90, 80 + blue_shift, 70))

    draw.ellipse((430, 300, 770, 700), fill=(215, 175, 150))
    draw.rounded_rectangle((470, 650, 730, 1380), radius=120, fill=(55, 42, 38))
    image.save(path, quality=95)


def main() -> None:
    service = AutopicService()

    with tempfile.TemporaryDirectory() as temp_dir:
        temp_path = Path(temp_dir)
        input_path = temp_path / "sample.jpg"
        build_sample_photo(input_path)

        service.scan_paths([str(input_path)])
        original, edited, overlay, stats = service.develop_image(str(input_path))
        exported = service.export_one(str(input_path), "smoke_test")
        reference = service.build_style_reference(str(input_path), exposure_trim_ev=-0.5, contrast_trim=0.25)
        exposure_trim, contrast_trim = service.get_reference_adjustments(str(input_path), reference)

        assert original.size == edited.size == overlay.size
        assert exported.exists()
        assert stats.auto_contrast > 0
        assert isinstance(exposure_trim, float)
        assert isinstance(contrast_trim, float)
        assert abs(exposure_trim - (-0.5)) < 0.35
        assert abs(contrast_trim - 0.25) < 0.2
        print(f"Smoke test passed: {exported}")


if __name__ == "__main__":
    main()
