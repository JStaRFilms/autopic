from __future__ import annotations

from math import log2

import numpy as np
import cv2
from PIL import Image, ImageOps

from .models import ProcessorConfig, SubjectStats

MIDDLE_GREY_LINEAR = 0.18
MASK_THRESHOLD = 0.35
MIN_SUBJECT_COVERAGE = 0.01
ANALYSIS_MAX_DIMENSION = 960


def load_rgb_image(path: str) -> Image.Image:
    return ImageOps.exif_transpose(Image.open(path)).convert("RGB")


def srgb_to_linear(rgb: np.ndarray) -> np.ndarray:
    return np.where(
        rgb <= 0.04045,
        rgb / 12.92,
        ((rgb + 0.055) / 1.055) ** 2.4,
    )


def linear_to_srgb(rgb: np.ndarray) -> np.ndarray:
    return np.where(
        rgb <= 0.0031308,
        rgb * 12.92,
        1.055 * np.power(rgb, 1 / 2.4) - 0.055,
    )


def resize_for_analysis(image: Image.Image) -> Image.Image:
    width, height = image.size
    max_dimension = max(width, height)
    if max_dimension <= ANALYSIS_MAX_DIMENSION:
        return image
    scale = ANALYSIS_MAX_DIMENSION / max_dimension
    new_size = (max(1, int(width * scale)), max(1, int(height * scale)))
    return image.resize(new_size, Image.Resampling.LANCZOS)


def build_center_weight_mask(height: int, width: int) -> np.ndarray:
    yy, xx = np.mgrid[0:height, 0:width]
    x = (xx - (width - 1) / 2) / max(width * 0.32, 1)
    y = (yy - (height - 1) / 2) / max(height * 0.42, 1)
    distance = x * x + y * y
    return np.clip(1.0 - distance, 0.0, 1.0).astype(np.float32)


def weighted_quantiles(values: np.ndarray, weights: np.ndarray, quantiles: list[float]) -> np.ndarray:
    if values.size == 0:
        return np.zeros(len(quantiles), dtype=np.float32)

    sorter = np.argsort(values)
    sorted_values = values[sorter]
    sorted_weights = weights[sorter]
    cumulative = np.cumsum(sorted_weights) - 0.5 * sorted_weights
    total = cumulative[-1] + 0.5 * sorted_weights[-1]

    if total <= 0:
        return np.zeros(len(quantiles), dtype=np.float32)

    normalized = cumulative / total
    return np.interp(quantiles, normalized, sorted_values).astype(np.float32)


def render_mask_overlay(image: Image.Image, mask: np.ndarray) -> Image.Image:
    rgb = np.asarray(image, dtype=np.float32)
    tint = np.zeros_like(rgb)
    tint[..., 1] = 180
    tint[..., 2] = 255
    alpha = np.clip(mask[..., None] * 0.45, 0.0, 0.45)
    blended = rgb * (1.0 - alpha) + tint * alpha
    return Image.fromarray(np.clip(blended, 0, 255).astype(np.uint8), mode="RGB")


class SubjectAnalyzer:
    def __init__(self, config: ProcessorConfig | None = None) -> None:
        cascade_path = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
        self._face_cascade = cv2.CascadeClassifier(cascade_path)
        self._hog = cv2.HOGDescriptor()
        self._hog.setSVMDetector(cv2.HOGDescriptor_getDefaultPeopleDetector())
        self._config = config or ProcessorConfig()

    def set_config(self, config: ProcessorConfig) -> None:
        self._config = config

    def analyze(self, image: Image.Image) -> tuple[np.ndarray, SubjectStats]:
        analysis_image = resize_for_analysis(image)
        image_rgb_uint8 = np.asarray(analysis_image, dtype=np.uint8)
        image_rgb = image_rgb_uint8.astype(np.float32) / 255.0
        linear_rgb = srgb_to_linear(image_rgb)
        luminance = (
            0.2126 * linear_rgb[..., 0]
            + 0.7152 * linear_rgb[..., 1]
            + 0.0722 * linear_rgb[..., 2]
        )

        raw_mask, has_subject, note = self._detect_subject_mask(image_rgb_uint8)
        if raw_mask is None:
            raw_mask = build_center_weight_mask(*luminance.shape)
            has_subject = False
            note = "No subject mask detected; using center-weighted fallback."

        coverage = float((raw_mask >= MASK_THRESHOLD).mean())
        if coverage < MIN_SUBJECT_COVERAGE:
            raw_mask = build_center_weight_mask(*luminance.shape)
            coverage = float((raw_mask >= MASK_THRESHOLD).mean())
            has_subject = False
            note = "Subject detection was weak; using center-weighted fallback."

        weights = np.power(raw_mask.reshape(-1), 5.0)
        values = luminance.reshape(-1)
        # Median (0.50) is the most stable target for skin midtones
        shadow, body, highlight = weighted_quantiles(values, weights, [0.20, 0.50, 0.92])

        safe_shadow = max(float(shadow), 1e-5)
        safe_highlight = max(float(highlight), safe_shadow + 1e-5)
        safe_body = max(float(body), 1e-5)

        highlight_weight = float(np.clip(self._config.highlight_weight, 0.0, 1.0))
        body_weight = 1.0 - highlight_weight
        ev_from_highlight = log2(self._config.target_highlight_luma / safe_highlight)
        ev_from_body = log2(self._config.target_body_luma / safe_body)
        auto_exposure_ev = float(
            np.clip(
                highlight_weight * ev_from_highlight + body_weight * ev_from_body,
                self._config.min_auto_exposure_ev,
                self._config.max_auto_exposure_ev,
            )
        )
        subject_stops = float(np.clip(log2(safe_highlight / max(safe_shadow, 1e-5)), 0.0, 8.0))

        auto_contrast = float(
            np.clip(
                self._config.target_subject_stops / max(subject_stops, 0.4),
                self._config.min_auto_contrast,
                self._config.max_auto_contrast,
            )
        )
        stats = SubjectStats(
            has_subject=has_subject,
            coverage=coverage,
            shadow_luma=safe_shadow,
            body_luma=safe_body,
            highlight_luma=safe_highlight,
            subject_stops=subject_stops,
            auto_exposure_ev=auto_exposure_ev,
            auto_contrast=auto_contrast,
            note=note,
        )
        return raw_mask.astype(np.float32), stats

    def _detect_subject_mask(self, image_rgb: np.ndarray) -> tuple[np.ndarray | None, bool, str]:
        height, width = image_rgb.shape[:2]
        gray = cv2.cvtColor(image_rgb, cv2.COLOR_RGB2GRAY)

        face_mask, face_count = self._face_mask(gray, height, width)
        if face_mask is not None:
            return face_mask, True, f"Detected {face_count} face region(s); expanded them into a subject mask."

        person_mask, person_count = self._person_mask(image_rgb, height, width)
        if person_mask is not None:
            return person_mask, True, f"Detected {person_count} person region(s); using person bounding boxes as the subject mask."

        return None, False, "No face or person detected."

    def _face_mask(self, gray: np.ndarray, height: int, width: int) -> tuple[np.ndarray | None, int]:
        faces = self._face_cascade.detectMultiScale(
            gray,
            scaleFactor=1.08,
            minNeighbors=5,
            minSize=(max(48, width // 18), max(48, height // 18)),
        )
        if len(faces) == 0:
            return None, 0

        mask = np.zeros((height, width), dtype=np.float32)
        yy, xx = np.mgrid[0:height, 0:width]

        for x, y, w, h in faces:
            cx = x + w / 2
            cy = y + h / 2
            
            # Focused Face/Skin Mask: Focus on the center 'T-zone' and cheeks
            rx_face = w * 0.65
            ry_face = h * 0.85
            ellipse_face = ((xx - cx) / rx_face) ** 2 + ((yy - cy) / ry_face) ** 2
            mask_face = np.clip(1.2 - ellipse_face, 0.0, 1.0)
            
            # Barely include the body/chest (0.1 weight)
            rx_body = w * 0.9
            ry_body = h * 1.8
            shifted_cy = cy + h * 0.6
            ellipse_body = ((xx - cx) / rx_body) ** 2 + ((yy - shifted_cy) / ry_body) ** 2
            mask_body = np.clip(1.0 - ellipse_body, 0.0, 1.0) * 0.1
            
            mask = np.maximum(mask, np.maximum(mask_face, mask_body).astype(np.float32))

        return mask, len(faces)

    def _person_mask(self, image_rgb: np.ndarray, height: int, width: int) -> tuple[np.ndarray | None, int]:
        boxes, weights = self._hog.detectMultiScale(
            image_rgb,
            winStride=(8, 8),
            padding=(8, 8),
            scale=1.03,
        )
        if len(boxes) == 0:
            return None, 0

        mask = np.zeros((height, width), dtype=np.float32)
        yy, xx = np.mgrid[0:height, 0:width]

        for index, (x, y, w, h) in enumerate(boxes):
            confidence = float(weights[index]) if len(weights) > index else 1.0
            if confidence < 0.1:
                continue

            cx = x + w / 2
            cy = y + h / 2
            rx = max(w * 0.72, 1.0)
            ry = max(h * 0.58, 1.0)
            ellipse = ((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2
            local = np.clip(1.0 - ellipse, 0.0, 1.0) * min(confidence + 0.25, 1.0)
            mask = np.maximum(mask, local.astype(np.float32))

        if float(mask.max()) <= 0:
            return None, 0
        return mask, len(boxes)
