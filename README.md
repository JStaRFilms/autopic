# autopic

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
