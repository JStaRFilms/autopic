# AutoPic

The first AutoPic prototype started on **March 15, 2026** as a local portrait batch editor. Freedom Studio grew out of that same idea during a later wedding workflow: help the photographer spend less time on repetitive corrections while keeping the final decisions in their hands.

There are two independent entry points. **[Freedom Studio](desktop/README.md)** is the Windows desktop editor with RAW development, group review, skin refinement and batch export. The original Gradio app below is preserved. Use separate virtual environments for the two apps.

## Original March prototype

`autopic` is a minimal local photo editor for portrait batches. It analyzes the human subject in each image, estimates exposure and contrast from the subject region instead of the whole frame, then gives you two workflows:

- `Auto`: scan a batch and export corrected images in one pass.
- `Preview`: inspect one image at a time and nudge exposure and contrast before exporting.

## MVP behavior

- Batch upload of JPEG and PNG photos
- Person-aware auto exposure and contrast
- Side-by-side preview with subject diagnostics
- Export to a separate output folder

## Run locally

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python app.py
```

The app will start a local Gradio server and open in the browser.
