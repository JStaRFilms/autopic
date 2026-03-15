from __future__ import annotations

from pathlib import Path

import gradio as gr
import numpy as np

from .analysis import linear_to_srgb
from .models import ProcessorConfig
from .pipeline import AutopicService

SERVICE = AutopicService()


def _build_processor_config(
    target_body_luma: float,
    target_highlight_luma: float,
    target_subject_stops: float,
    highlight_weight: float,
    min_auto_exposure_ev: float,
    max_auto_exposure_ev: float,
    min_auto_contrast: float,
    max_auto_contrast: float,
    highlight_knee: float,
    reference_blend: float,
    reference_min_exposure_ev: float,
    reference_max_exposure_ev: float,
    reference_min_contrast: float,
    reference_max_contrast: float,
) -> ProcessorConfig:
    min_exp = min(min_auto_exposure_ev, max_auto_exposure_ev)
    max_exp = max(min_auto_exposure_ev, max_auto_exposure_ev)
    min_contrast = min(min_auto_contrast, max_auto_contrast)
    max_contrast = max(min_auto_contrast, max_auto_contrast)
    ref_min_exp = min(reference_min_exposure_ev, reference_max_exposure_ev)
    ref_max_exp = max(reference_min_exposure_ev, reference_max_exposure_ev)
    ref_min_contrast = min(reference_min_contrast, reference_max_contrast)
    ref_max_contrast = max(reference_min_contrast, reference_max_contrast)
    return ProcessorConfig(
        target_body_luma=target_body_luma,
        target_highlight_luma=target_highlight_luma,
        target_subject_stops=target_subject_stops,
        highlight_weight=highlight_weight,
        min_auto_exposure_ev=min_exp,
        max_auto_exposure_ev=max_exp,
        min_auto_contrast=min_contrast,
        max_auto_contrast=max_contrast,
        highlight_knee=highlight_knee,
        reference_blend=reference_blend,
        reference_min_exposure_ev=ref_min_exp,
        reference_max_exposure_ev=ref_max_exp,
        reference_min_contrast=ref_min_contrast,
        reference_max_contrast=ref_max_contrast,
    )


def _activate_processor_config(*config_values) -> ProcessorConfig:
    if not config_values:
        return SERVICE.config
    config = _build_processor_config(*config_values)
    SERVICE.set_config(config)
    return config


def _processor_summary(config: ProcessorConfig) -> str:
    return "\n".join(
        [
            "### Processor Settings",
            f"- Target body brightness: {config.target_body_luma:.2f}",
            f"- Target highlight brightness: {config.target_highlight_luma:.2f}",
            f"- Target subject range: {config.target_subject_stops:.2f} stops",
            f"- Exposure bias toward highlights: {config.highlight_weight:.2f}",
            f"- Auto exposure clamp: {config.min_auto_exposure_ev:+.2f} to {config.max_auto_exposure_ev:+.2f} EV",
            f"- Auto contrast clamp: {config.min_auto_contrast:.2f}x to {config.max_auto_contrast:.2f}x",
            f"- Highlight rolloff knee: {config.highlight_knee:.2f}",
            f"- Match strength (reference): {config.reference_blend:.2f}",
        ]
    )


def _scalar_to_display(value: float) -> str:
    srgb = float(linear_to_srgb(np.array([value], dtype=np.float32))[0])
    return f"{srgb * 100:.1f}%"


def _choices(paths: list[str]) -> list[tuple[str, str]]:
    return [(Path(path).name, path) for path in paths]


def _summary(path: str, exposure_trim_ev: float, contrast_trim: float) -> str:
    stats = SERVICE.get_record(path).stats
    total_exposure, total_contrast = SERVICE.get_effective_settings(path, exposure_trim_ev, contrast_trim)
    detection_label = "Subject mask" if stats.has_subject else "Fallback mask"

    return "\n".join(
        [
            f"### {Path(path).name}",
            f"- Detection: {detection_label}",
            f"- Coverage: {stats.coverage * 100:.1f}% of the frame",
            f"- Subject shadow / body / highlight: {_scalar_to_display(stats.shadow_luma)} / {_scalar_to_display(stats.body_luma)} / {_scalar_to_display(stats.highlight_luma)}",
            f"- Auto exposure: {stats.auto_exposure_ev:+.2f} EV",
            f"- Auto contrast: {stats.auto_contrast:.2f}x",
            f"- Effective exposure: {total_exposure:+.2f} EV",
            f"- Effective contrast: {total_contrast:.2f}x",
            f"- Subject raw range: {stats.subject_stops:.2f} stops",
            f"- Note: {stats.note}",
        ]
    )


def _reference_summary(reference) -> str:
    if reference is None:
        return "No batch reference saved. `Export Whole Batch` will use each image's own auto settings."

    return "\n".join(
        [
            f"Batch reference: **{reference.source_name}**",
            f"- Target subject body (midtone): {_scalar_to_display(reference.target_body_luma)}",
            f"- Target subject highlight: {_scalar_to_display(reference.target_highlight_luma)}",
            f"- Target subject range: {reference.target_subject_stops:.2f} stops",
            "- Batch matching will solve exposure/contrast to hit these targets exactly.",
        ]
    )


def _resolve_preview_settings(path: str, exposure_trim_ev: float, contrast_trim: float, reference):
    if reference is None:
        return exposure_trim_ev, contrast_trim, "slider preview"

    matched_exposure_trim, matched_contrast_trim = SERVICE.get_reference_adjustments(path, reference)
    return matched_exposure_trim, matched_contrast_trim, f"reference preview from {reference.source_name}"


def scan_batch(files: list[str] | None, exposure_trim_ev: float, contrast_trim: float, *config_values):
    config = _activate_processor_config(*config_values)
    paths = [str(Path(file)) for file in (files or [])]
    if not paths:
        return [], None, gr.update(choices=[], value=None), [], None, None, None, "Upload images and click Scan Batch.", "No files loaded.", _reference_summary(None), _processor_summary(config)

    SERVICE.scan_paths(paths)
    selected = paths[0]
    original, edited, overlay, _ = SERVICE.develop_image(selected, exposure_trim_ev, contrast_trim)
    rows = SERVICE.as_rows(paths)
    status = f"Scanned {len(paths)} image(s). Preview is ready."
    return paths, None, gr.update(choices=_choices(paths), value=selected), rows, original, edited, overlay, _summary(selected, exposure_trim_ev, contrast_trim), status, _reference_summary(None), _processor_summary(config)


def render_preview(paths: list[str], selected_path: str | None, exposure_trim_ev: float, contrast_trim: float, reference, *config_values):
    _activate_processor_config(*config_values)
    if not paths:
        return None, None, None, "Scan a batch first.", "No files loaded."

    active_path = selected_path or paths[0]
    if active_path not in paths:
        active_path = paths[0]

    preview_exposure_trim, preview_contrast_trim, mode_label = _resolve_preview_settings(
        active_path,
        exposure_trim_ev,
        contrast_trim,
        reference,
    )
    original, edited, overlay, _ = SERVICE.develop_image(active_path, preview_exposure_trim, preview_contrast_trim)
    preview_summary = _summary(active_path, preview_exposure_trim, preview_contrast_trim)
    preview_summary = f"{preview_summary}\n- Preview mode: {mode_label}"
    return original, edited, overlay, preview_summary, f"Preview refreshed for {Path(active_path).name}."


def save_reference(paths: list[str], selected_path: str | None, exposure_trim_ev: float, contrast_trim: float, *config_values):
    config = _activate_processor_config(*config_values)
    if not paths:
        return None, _reference_summary(None), None, None, None, "Scan a batch first.", "No files loaded.", _processor_summary(config)

    active_path = selected_path or paths[0]
    reference = SERVICE.build_style_reference(active_path, exposure_trim_ev, contrast_trim)
    original, edited, overlay, preview_summary, _ = render_preview(
        paths,
        active_path,
        exposure_trim_ev,
        contrast_trim,
        reference,
        *config_values,
    )
    return (
        reference,
        _reference_summary(reference),
        original,
        edited,
        overlay,
        preview_summary,
        f"Saved {reference.source_name} as the batch reference.",
        _processor_summary(config),
    )


def clear_reference(paths: list[str], selected_path: str | None, exposure_trim_ev: float, contrast_trim: float, *config_values):
    config = _activate_processor_config(*config_values)
    if not paths:
        return None, _reference_summary(None), None, None, None, "Scan a batch first.", "No files loaded.", _processor_summary(config)

    active_path = selected_path or paths[0]
    original, edited, overlay, preview_summary, _ = render_preview(
        paths,
        active_path,
        exposure_trim_ev,
        contrast_trim,
        None,
        *config_values,
    )
    return None, _reference_summary(None), original, edited, overlay, preview_summary, "Cleared the batch reference.", _processor_summary(config)


def export_selected(
    paths: list[str],
    selected_path: str | None,
    output_dir_name: str,
    exposure_trim_ev: float,
    contrast_trim: float,
    reference,
    *config_values,
):
    _activate_processor_config(*config_values)
    if not paths:
        return "No files loaded."

    active_path = selected_path or paths[0]
    export_exposure_trim, export_contrast_trim, mode_label = _resolve_preview_settings(
        active_path,
        exposure_trim_ev,
        contrast_trim,
        reference,
    )
    output_path = SERVICE.export_one(active_path, output_dir_name, export_exposure_trim, export_contrast_trim)
    if reference is not None:
        return f"Exported {output_path.name} to {output_path.parent} using {mode_label}."
    return f"Exported {output_path.name} to {output_path.parent}"


def export_all(paths: list[str], output_dir_name: str, exposure_trim_ev: float, contrast_trim: float, *config_values):
    _activate_processor_config(*config_values)
    if not paths:
        return "No files loaded."

    written = SERVICE.export_all(paths, output_dir_name, exposure_trim_ev, contrast_trim)
    return f"Exported {len(written)} image(s) to {written[0].parent}"


def export_all_with_reference(paths: list[str], output_dir_name: str, reference, *config_values):
    _activate_processor_config(*config_values)
    if not paths:
        return "No files loaded."
    if reference is None:
        return "No batch reference saved."

    written = SERVICE.export_all(paths, output_dir_name, reference=reference)
    return f"Exported {len(written)} image(s) to {written[0].parent} using {reference.source_name} as the reference."


def build_app() -> gr.Blocks:
    with gr.Blocks(title="autopic") as demo:
        state = gr.State([])
        reference_state = gr.State(None)
        default_config = SERVICE.config

        gr.Markdown(
            """
            # autopic
            Subject-aware batch photo editing for exposure and contrast. The person drives the edit, not the sky.
            """
        )

        with gr.Row():
            with gr.Column(scale=1):
                uploader = gr.File(
                    label="Photos",
                    file_count="multiple",
                    file_types=["image"],
                    type="filepath",
                )
                scan_button = gr.Button("Scan Batch", variant="primary")
                output_dir = gr.Textbox(
                    label="Export folder name",
                    placeholder="Leave blank for a timestamped folder",
                )
                exposure_trim = gr.Slider(
                    minimum=-2.0,
                    maximum=2.0,
                    value=0.0,
                    step=0.05,
                    label="Exposure trim (EV)",
                )
                contrast_trim = gr.Slider(
                    minimum=-0.5,
                    maximum=0.8,
                    value=0.0,
                    step=0.05,
                    label="Contrast trim",
                )
                with gr.Accordion("Processor Config", open=False):
                    target_body_luma = gr.Slider(0.08, 0.30, value=default_config.target_body_luma, step=0.01, label="Target body brightness")
                    target_highlight_luma = gr.Slider(0.20, 0.80, value=default_config.target_highlight_luma, step=0.01, label="Target highlight brightness")
                    target_subject_stops = gr.Slider(2.0, 5.5, value=default_config.target_subject_stops, step=0.1, label="Target subject range (stops)")
                    highlight_weight = gr.Slider(0.0, 1.0, value=default_config.highlight_weight, step=0.01, label="Bias exposure toward highlights")
                    min_auto_exposure_ev = gr.Slider(-4.0, 0.0, value=default_config.min_auto_exposure_ev, step=0.05, label="Min auto exposure")
                    max_auto_exposure_ev = gr.Slider(0.0, 4.0, value=default_config.max_auto_exposure_ev, step=0.05, label="Max auto exposure")
                    min_auto_contrast = gr.Slider(0.5, 1.5, value=default_config.min_auto_contrast, step=0.05, label="Min auto contrast")
                    max_auto_contrast = gr.Slider(1.0, 2.5, value=default_config.max_auto_contrast, step=0.05, label="Max auto contrast")
                    highlight_knee = gr.Slider(0.35, 0.95, value=default_config.highlight_knee, step=0.01, label="Highlight rolloff knee")
                    reference_blend = gr.Slider(0.0, 1.0, value=default_config.reference_blend, step=0.01, label="Match strength (reference)")
                    reference_min_exposure_ev = gr.Slider(-4.0, 0.0, value=default_config.reference_min_exposure_ev, step=0.05, label="Reference min exposure")
                    reference_max_exposure_ev = gr.Slider(0.0, 4.0, value=default_config.reference_max_exposure_ev, step=0.05, label="Reference max exposure")
                    reference_min_contrast = gr.Slider(0.5, 1.5, value=default_config.reference_min_contrast, step=0.05, label="Reference min contrast")
                    reference_max_contrast = gr.Slider(1.0, 2.5, value=default_config.reference_max_contrast, step=0.05, label="Reference max contrast")
                status = gr.Markdown("Upload images, then scan the batch.")
                reference_status = gr.Markdown(_reference_summary(None))
                processor_status = gr.Markdown(_processor_summary(default_config))

            with gr.Column(scale=2):
                table = gr.Dataframe(
                    headers=["Image", "Mode", "Auto EV", "Auto contrast", "Coverage", "Stops"],
                    datatype=["str", "str", "str", "str", "str", "str"],
                    interactive=False,
                    row_count=(0, "dynamic"),
                    col_count=(6, "fixed"),
                    label="Batch analysis",
                )

                with gr.Tabs():
                    with gr.Tab("Preview"):
                        picker = gr.Dropdown(label="Current image", choices=[], value=None)
                        with gr.Row():
                            refresh_button = gr.Button("Render Preview")
                            export_selected_button = gr.Button("Export Selected")
                            save_reference_button = gr.Button("Use This Look For Batch")
                            clear_reference_button = gr.Button("Clear Batch Reference")
                        with gr.Row():
                            original_image = gr.Image(label="Original", type="pil")
                            edited_image = gr.Image(label="Edited", type="pil")
                        overlay_image = gr.Image(label="Subject area", type="pil")
                        summary = gr.Markdown("Scan a batch to see diagnostics.")

                    with gr.Tab("Auto"):
                        gr.Markdown(
                            """
                            `Export Whole Batch` uses each image's own auto settings plus the current global trims.
                            `Export Whole Batch From Reference` matches each image to the saved preview look using subject tones.
                            """
                        )
                        export_all_button = gr.Button("Export Whole Batch", variant="primary")
                        export_reference_button = gr.Button("Export Whole Batch From Reference")

        processor_inputs = [
            target_body_luma,
            target_highlight_luma,
            target_subject_stops,
            highlight_weight,
            min_auto_exposure_ev,
            max_auto_exposure_ev,
            min_auto_contrast,
            max_auto_contrast,
            highlight_knee,
            reference_blend,
            reference_min_exposure_ev,
            reference_max_exposure_ev,
            reference_min_contrast,
            reference_max_contrast,
        ]

        scan_button.click(
            fn=scan_batch,
            inputs=[uploader, exposure_trim, contrast_trim, *processor_inputs],
            outputs=[state, reference_state, picker, table, original_image, edited_image, overlay_image, summary, status, reference_status, processor_status],
        )
        refresh_button.click(
            fn=render_preview,
            inputs=[state, picker, exposure_trim, contrast_trim, reference_state, *processor_inputs],
            outputs=[original_image, edited_image, overlay_image, summary, status],
        )
        picker.change(
            fn=render_preview,
            inputs=[state, picker, exposure_trim, contrast_trim, reference_state, *processor_inputs],
            outputs=[original_image, edited_image, overlay_image, summary, status],
        )
        exposure_trim.release(
            fn=render_preview,
            inputs=[state, picker, exposure_trim, contrast_trim, reference_state, *processor_inputs],
            outputs=[original_image, edited_image, overlay_image, summary, status],
        )
        contrast_trim.release(
            fn=render_preview,
            inputs=[state, picker, exposure_trim, contrast_trim, reference_state, *processor_inputs],
            outputs=[original_image, edited_image, overlay_image, summary, status],
        )
        export_selected_button.click(
            fn=export_selected,
            inputs=[state, picker, output_dir, exposure_trim, contrast_trim, reference_state, *processor_inputs],
            outputs=[status],
        )
        save_reference_button.click(
            fn=save_reference,
            inputs=[state, picker, exposure_trim, contrast_trim, *processor_inputs],
            outputs=[reference_state, reference_status, original_image, edited_image, overlay_image, summary, status, processor_status],
        )
        clear_reference_button.click(
            fn=clear_reference,
            inputs=[state, picker, exposure_trim, contrast_trim, *processor_inputs],
            outputs=[reference_state, reference_status, original_image, edited_image, overlay_image, summary, status, processor_status],
        )
        export_all_button.click(
            fn=export_all,
            inputs=[state, output_dir, exposure_trim, contrast_trim, *processor_inputs],
            outputs=[status],
        )
        export_reference_button.click(
            fn=export_all_with_reference,
            inputs=[state, output_dir, reference_state, *processor_inputs],
            outputs=[status],
        )

    return demo
