from __future__ import annotations

from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image

from .analysis import MIDDLE_GREY_LINEAR, SubjectAnalyzer, linear_to_srgb, load_rgb_image, render_mask_overlay, srgb_to_linear
from .models import AnalysisRecord, ProcessorConfig, StyleReference, SubjectStats


def apply_pivot_contrast(linear_rgb: np.ndarray, factor: float, pivot: float = MIDDLE_GREY_LINEAR) -> np.ndarray:
    safe = np.clip(linear_rgb, 1e-5, None)
    contrasted = pivot * np.power(safe / pivot, factor)
    return np.clip(contrasted, 0.0, None)


def compress_highlights(linear_rgb: np.ndarray, knee: float) -> np.ndarray:
    safe_knee = float(np.clip(knee, 0.2, 0.95))
    headroom = max(1.0 - safe_knee, 1e-5)
    over = np.clip(linear_rgb - safe_knee, 0.0, None)
    compressed = safe_knee + headroom * (1.0 - np.exp(-over / headroom))
    return np.where(linear_rgb <= safe_knee, linear_rgb, compressed)


def transform_luma(value: float, exposure_ev: float, contrast: float, pivot: float = MIDDLE_GREY_LINEAR) -> float:
    exposed = max(value, 1e-5) * (2**exposure_ev)
    return float(apply_pivot_contrast(np.array([exposed], dtype=np.float32), contrast, pivot=pivot)[0])


def format_percent(value: float) -> str:
    return f"{value * 100:.1f}%"


class AutopicService:
    def __init__(self) -> None:
        self._config = ProcessorConfig()
        self._analyzer = SubjectAnalyzer(self._config)
        self._records: dict[str, AnalysisRecord] = {}

    @property
    def config(self) -> ProcessorConfig:
        return self._config

    def set_config(self, config: ProcessorConfig) -> None:
        if config == self._config:
            return
        self._config = config
        self._analyzer.set_config(config)
        self._records = {}

    def scan_paths(self, paths: list[str]) -> list[AnalysisRecord]:
        records: list[AnalysisRecord] = []
        self._records = {}

        for raw_path in paths:
            path = Path(raw_path)
            image = load_rgb_image(str(path))
            mask_small, stats = self._analyzer.analyze(image)
            record = AnalysisRecord(
                path=path,
                display_name=path.name,
                image_size=image.size,
                mask_small=(mask_small * 255).astype(np.uint8),
                stats=stats,
            )
            self._records[str(path)] = record
            records.append(record)

        return records

    def get_record(self, path: str) -> AnalysisRecord:
        record = self._records.get(path)
        if record is None:
            image = load_rgb_image(path)
            mask_small, stats = self._analyzer.analyze(image)
            record = AnalysisRecord(
                path=Path(path),
                display_name=Path(path).name,
                image_size=image.size,
                mask_small=(mask_small * 255).astype(np.uint8),
                stats=stats,
            )
            self._records[path] = record
        return record

    def _full_size_mask(self, record: AnalysisRecord) -> np.ndarray:
        mask_image = Image.fromarray(record.mask_small, mode="L").resize(record.image_size, Image.Resampling.BILINEAR)
        return np.asarray(mask_image, dtype=np.float32) / 255.0

    def develop_image(
        self,
        path: str,
        exposure_trim_ev: float = 0.0,
        contrast_trim: float = 0.0,
    ) -> tuple[Image.Image, Image.Image, Image.Image, SubjectStats]:
        record = self.get_record(path)
        image = load_rgb_image(path)
        linear_rgb = srgb_to_linear(np.asarray(image, dtype=np.float32) / 255.0)
        full_mask = self._full_size_mask(record)

        total_exposure_ev, total_contrast = self.get_effective_settings(path, exposure_trim_ev, contrast_trim)

        exposed = linear_rgb * (2**total_exposure_ev)
        # Pivot contrast around the subject's own body luma for maximum stability
        # We must expose the pivot as well
        exposed_pivot = max(record.stats.body_luma, 1e-5) * (2**total_exposure_ev)
        adjusted = apply_pivot_contrast(exposed, total_contrast, pivot=exposed_pivot)
        protected = compress_highlights(adjusted, self._config.highlight_knee)
        developed = Image.fromarray(
            np.clip(linear_to_srgb(np.clip(protected, 0.0, 1.0)) * 255.0, 0, 255).astype(np.uint8),
            mode="RGB",
        )

        overlay = render_mask_overlay(image, full_mask)
        return image, developed, overlay, record.stats

    def get_effective_settings(self, path: str, exposure_trim_ev: float, contrast_trim: float) -> tuple[float, float]:
        stats = self.get_record(path).stats
        # Allow a very wide range for the solver
        total_exposure_ev = float(
            np.clip(
                stats.auto_exposure_ev + exposure_trim_ev,
                -4.5,
                4.5,
            )
        )
        total_contrast = float(np.clip(stats.auto_contrast + contrast_trim, 0.4, 2.8))
        return total_exposure_ev, total_contrast

    def build_style_reference(self, path: str, exposure_trim_ev: float, contrast_trim: float) -> StyleReference:
        record = self.get_record(path)
        total_exposure_ev, total_contrast = self.get_effective_settings(path, exposure_trim_ev, contrast_trim)
        
        # Calculate target lumas using the subject's own luma as the pivot
        pivot = record.stats.body_luma
        def transform(val):
            return transform_luma(val, total_exposure_ev, total_contrast, pivot=pivot * (2**total_exposure_ev))

        return StyleReference(
            source_path=path,
            source_name=record.display_name,
            target_shadow_luma=transform(record.stats.shadow_luma),
            target_body_luma=transform(record.stats.body_luma),
            target_highlight_luma=transform(record.stats.highlight_luma),
            target_subject_stops=total_contrast * record.stats.subject_stops,
            exposure_ev=total_exposure_ev,
            contrast=total_contrast,
        )

    def get_reference_adjustments(self, path: str, reference: StyleReference) -> tuple[float, float]:
        stats = self.get_record(path).stats
        
        # 1. Targets from reference (log space)
        target_shadow_base = np.log2(max(reference.target_shadow_luma, 1e-5) / MIDDLE_GREY_LINEAR)
        target_high_base = np.log2(max(reference.target_highlight_luma, 1e-5) / MIDDLE_GREY_LINEAR)
        target_body_base = np.log2(max(reference.target_body_luma, 1e-5) / MIDDLE_GREY_LINEAR)
        
        # 2. Current raw states (log space)
        curr_shadow_base = np.log2(max(stats.shadow_luma, 1e-5) / MIDDLE_GREY_LINEAR)
        curr_high_base = np.log2(max(stats.highlight_luma, 1e-5) / MIDDLE_GREY_LINEAR)
        curr_body_base = np.log2(max(stats.body_luma, 1e-5) / MIDDLE_GREY_LINEAR)
        
        # 3. Solve for contrast using the FULL subject range (Shadow to Highlight)
        # This captures the "pop" and depth much better
        target_range = target_high_base - target_shadow_base
        curr_range = max(curr_high_base - curr_shadow_base, 0.1)
        
        total_contrast = float(
            np.clip(
                target_range / curr_range,
                self._config.reference_min_contrast,
                self._config.reference_max_contrast,
            )
        )
        
        # 4. Solve for exposure to land the body (skin) on target
        # Since we pivot contrast around the skin, the exposure doesn't care about contrast!
        total_exposure_ev = float(
            np.clip(
                target_body_base - curr_body_base,
                self._config.reference_min_exposure_ev,
                self._config.reference_max_exposure_ev,
            )
        )

        blend = float(np.clip(self._config.reference_blend, 0.0, 1.0))
        exposure_trim_ev = float(total_exposure_ev - stats.auto_exposure_ev) * blend
        contrast_trim = float(total_contrast - stats.auto_contrast) * blend
        
        return exposure_trim_ev, contrast_trim

    def export_one(
        self,
        path: str,
        output_dir_name: str,
        exposure_trim_ev: float = 0.0,
        contrast_trim: float = 0.0,
    ) -> Path:
        export_dir = self._resolve_export_dir(output_dir_name)
        return self._export_to_dir(path, export_dir, exposure_trim_ev, contrast_trim)

    def export_all(
        self,
        paths: list[str],
        output_dir_name: str,
        exposure_trim_ev: float = 0.0,
        contrast_trim: float = 0.0,
        reference: StyleReference | None = None,
    ) -> list[Path]:
        export_dir = self._resolve_export_dir(output_dir_name)
        export_dir.mkdir(parents=True, exist_ok=True)

        written: list[Path] = []
        for path in paths:
            item_exposure_trim = exposure_trim_ev
            item_contrast_trim = contrast_trim
            if reference is not None:
                item_exposure_trim, item_contrast_trim = self.get_reference_adjustments(path, reference)
            written.append(self._export_to_dir(path, export_dir, item_exposure_trim, item_contrast_trim))
        return written

    def _resolve_export_dir(self, output_dir_name: str) -> Path:
        base = Path.cwd() / "exports"
        clean_name = output_dir_name.strip()
        if clean_name:
            return base / clean_name
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        return base / f"autopic_{timestamp}"

    def _export_to_dir(
        self,
        path: str,
        export_dir: Path,
        exposure_trim_ev: float,
        contrast_trim: float,
    ) -> Path:
        _, developed, _, _ = self.develop_image(path, exposure_trim_ev, contrast_trim)
        export_dir.mkdir(parents=True, exist_ok=True)
        source = Path(path)
        output_path = export_dir / f"{source.stem}_autopic{source.suffix}"
        developed.save(output_path, quality=95)
        return output_path

    def as_rows(self, paths: list[str]) -> list[list[str]]:
        rows: list[list[str]] = []
        for path in paths:
            record = self.get_record(path)
            stats = record.stats
            rows.append(
                [
                    record.display_name,
                    "subject" if stats.has_subject else "fallback",
                    f"{stats.auto_exposure_ev:+.2f}",
                    f"{stats.auto_contrast:.2f}",
                    format_percent(stats.coverage),
                    f"{stats.subject_stops:.2f}",
                ]
            )
        return rows
