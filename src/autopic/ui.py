from __future__ import annotations

from pathlib import Path

import gradio as gr
import numpy as np

from .analysis import linear_to_srgb
from .pipeline import AutopicService

SERVICE = AutopicService()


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
            f"- Target exposure from reference: {reference.exposure_ev:+.2f} EV",
            f"- Target contrast from reference: {reference.contrast:.2f}x",
            "- Whole-batch export will match each image to this look using subject tones, not raw slider copy-paste.",
        ]
    )


def scan_batch(files: list[str] | None, exposure_trim_ev: float, contrast_trim: float):
    paths = [str(Path(file)) for file in (files or [])]
    if not paths:
        return [], None, gr.update(choices=[], value=None), [], None, None, None, "Upload images and click Scan Batch.", "No files loaded.", _reference_summary(None)

    SERVICE.scan_paths(paths)
    selected = paths[0]
    original, edited, overlay, _ = SERVICE.develop_image(selected, exposure_trim_ev, contrast_trim)
    rows = SERVICE.as_rows(paths)
    status = f"Scanned {len(paths)} image(s). Preview is ready."
    return paths, None, gr.update(choices=_choices(paths), value=selected), rows, original, edited, overlay, _summary(selected, exposure_trim_ev, contrast_trim), status, _reference_summary(None)


def render_preview(paths: list[str], selected_path: str | None, exposure_trim_ev: float, contrast_trim: float):
    if not paths:
        return None, None, None, "Scan a batch first.", "No files loaded."

    active_path = selected_path or paths[0]
    if active_path not in paths:
        active_path = paths[0]

    original, edited, overlay, _ = SERVICE.develop_image(active_path, exposure_trim_ev, contrast_trim)
    return original, edited, overlay, _summary(active_path, exposure_trim_ev, contrast_trim), f"Preview refreshed for {Path(active_path).name}."


def save_reference(paths: list[str], selected_path: str | None, exposure_trim_ev: float, contrast_trim: float):
    if not paths:
        return None, _reference_summary(None), "No files loaded."

    active_path = selected_path or paths[0]
    reference = SERVICE.build_style_reference(active_path, exposure_trim_ev, contrast_trim)
    return reference, _reference_summary(reference), f"Saved {reference.source_name} as the batch reference."


def clear_reference():
    return None, _reference_summary(None), "Cleared the batch reference."


def export_selected(
    paths: list[str],
    selected_path: str | None,
    output_dir_name: str,
    exposure_trim_ev: float,
    contrast_trim: float,
):
    if not paths:
        return "No files loaded."

    active_path = selected_path or paths[0]
    output_path = SERVICE.export_one(active_path, output_dir_name, exposure_trim_ev, contrast_trim)
    return f"Exported {output_path.name} to {output_path.parent}"


def export_all(paths: list[str], output_dir_name: str, exposure_trim_ev: float, contrast_trim: float):
    if not paths:
        return "No files loaded."

    written = SERVICE.export_all(paths, output_dir_name, exposure_trim_ev, contrast_trim)
    return f"Exported {len(written)} image(s) to {written[0].parent}"


def export_all_with_reference(paths: list[str], output_dir_name: str, reference):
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
                status = gr.Markdown("Upload images, then scan the batch.")
                reference_status = gr.Markdown(_reference_summary(None))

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

        scan_button.click(
            fn=scan_batch,
            inputs=[uploader, exposure_trim, contrast_trim],
            outputs=[state, reference_state, picker, table, original_image, edited_image, overlay_image, summary, status, reference_status],
        )
        refresh_button.click(
            fn=render_preview,
            inputs=[state, picker, exposure_trim, contrast_trim],
            outputs=[original_image, edited_image, overlay_image, summary, status],
        )
        picker.change(
            fn=render_preview,
            inputs=[state, picker, exposure_trim, contrast_trim],
            outputs=[original_image, edited_image, overlay_image, summary, status],
        )
        exposure_trim.release(
            fn=render_preview,
            inputs=[state, picker, exposure_trim, contrast_trim],
            outputs=[original_image, edited_image, overlay_image, summary, status],
        )
        contrast_trim.release(
            fn=render_preview,
            inputs=[state, picker, exposure_trim, contrast_trim],
            outputs=[original_image, edited_image, overlay_image, summary, status],
        )
        export_selected_button.click(
            fn=export_selected,
            inputs=[state, picker, output_dir, exposure_trim, contrast_trim],
            outputs=[status],
        )
        save_reference_button.click(
            fn=save_reference,
            inputs=[state, picker, exposure_trim, contrast_trim],
            outputs=[reference_state, reference_status, status],
        )
        clear_reference_button.click(
            fn=clear_reference,
            outputs=[reference_state, reference_status, status],
        )
        export_all_button.click(
            fn=export_all,
            inputs=[state, output_dir, exposure_trim, contrast_trim],
            outputs=[status],
        )
        export_reference_button.click(
            fn=export_all_with_reference,
            inputs=[state, output_dir, reference_state],
            outputs=[status],
        )

    return demo
