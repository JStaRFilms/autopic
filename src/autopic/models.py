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
    target_highlight_luma: float
    exposure_ev: float
    contrast: float
