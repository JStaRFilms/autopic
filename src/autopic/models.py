from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np


@dataclass(slots=True)
class SubjectStats:
    has_subject: bool
    coverage: float
    shadow_luma: float
    body_luma: float
    highlight_luma: float
    subject_stops: float
    auto_exposure_ev: float
    auto_contrast: float
    note: str


@dataclass(slots=True)
class AnalysisRecord:
    path: Path
    display_name: str
    image_size: tuple[int, int]
    mask_small: np.ndarray
    stats: SubjectStats


@dataclass(slots=True)
class StyleReference:
    source_path: str
    source_name: str
    target_shadow_luma: float
    target_body_luma: float
    target_highlight_luma: float
    target_subject_stops: float
    exposure_ev: float
    contrast: float


@dataclass(slots=True)
class ProcessorConfig:
    target_body_luma: float = 0.22
    target_highlight_luma: float = 0.50
    target_subject_stops: float = 3.8
    highlight_weight: float = 0.72
    min_auto_exposure_ev: float = -2.0
    max_auto_exposure_ev: float = 2.5
    min_auto_contrast: float = 1.0
    max_auto_contrast: float = 1.6
    highlight_knee: float = 0.70
    reference_blend: float = 1.0
    reference_min_exposure_ev: float = -3.0
    reference_max_exposure_ev: float = 2.5
    reference_min_contrast: float = 0.9
    reference_max_contrast: float = 1.7
