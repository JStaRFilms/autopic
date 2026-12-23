# Freedom Studio — Windows desktop preview

Freedom Studio is a local photo editor for culling a shoot, developing RAW files, refining skin and exporting finished JPEGs. It keeps editing decisions separate from the originals.

## Getting started

Run these commands from the repository root in PowerShell with Python 3.11:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe models.py
.\.venv\Scripts\python.exe shoot.py
```

After setup you can use **Open Freedom Studio.cmd**. Setup downloads OpenCV Zoo YuNet and Google's MediaPipe Face Landmarker and Selfie Multiclass models from their upstream sites, with hashes checked by models.py. Consult their upstream terms before redistribution. No client files or model weights are shipped. The editor runs locally. Use `.venv\Scripts\python.exe test_desktop.py` for an offscreen smoke test on generated fixtures.

## Workflow

1. **Open folder** chooses one directory, not subfolders. Use a small test shoot first. The app leaves originals in place. Keep their names and folder stable: catalogs are linked to the absolute folder path. Supported extensions include ARW, CR2, CR3, DNG, NEF, RAF, RW2, ORF, PEF, NRW, JPEG and PNG. Camera compatibility depends on LibRaw. Check Skipped files if anything fails.
2. **Review** the contact sheet. These are source previews, not final edits. Strict duplicates is conservative; Similar bursts and Wide groups combine progressively less similar neighboring frames in filename order. Within each group the suggestion favors sharpness and avoids extreme tones. A standalone frame is suggested by default. Check Alternates for important expressions and unique moments. P picks, X skips, U clears your override. Ctrl/Shift multi-select. Space or double-click opens source review. Left/right browse the filtered list, wheel or +/- zoom, drag pans, 1 shows 100%, 0 fits. Double-click toggles 1:1. Esc returns to grid; Enter develops. Review shows both the manual decision and original suggestion. No file moves. Choose My picks only or Picks + suggestions to limit the Develop list. Changing grouping retains manual decisions. Nothing is deleted.
   **Group review (G)** opens all members of each group represented in the current filter, including hidden alternates. Hide singles is on by default when bursts exist. Use ←/→ for groups and ↑/↓ or a click to focus a frame. The outline indicates focus only. P adds a pick, K keeps only this frame and skips all others in the group, X skips one, U restores one system decision, Ctrl+Z undoes a group decision. Space or double-click for full-resolution review within this group, Esc to return. Hover over buttons for shortcuts. The review queue stays stable while marking; filters refresh on exit.
3. **Develop** with Enter or the Develop button. Signature is an automatic starting grade you can adjust for each photo. RAWs use camera white balance, scene and face metering, tone curves and color adjustments; JPEG/PNG starts use lighter edits. Camera uses a standard RAW conversion or the source image. In Before / After, choose each side independently: Camera, Signature, Edit base (the current starting image with no manual adjustments), or Current edit (including all sliders). Swap reverses the views. These menus do not change your working base, slider values or export. To compare a customized Camera edit with the automatic grade, set Start from to Camera, edit, then set Before to Signature and After to Current edit. Roll-off at zero adds no extra compression beyond the selected base. Double-click a slider to reset. Preview processing may differ from full-size development, especially on faces.
4. **Save reference** stores this frame's base, sliders and notes within this project. Match reference copies the closest other saved look by brightness, saturation and spatial similarity. It doesn't train a model or alter other frames. Undo to discard the match. Test on pins lets you compare a recipe without applying it to the pinned frames. The Pick button in Develop is highlighted when included.
5. **Export…** creates a fresh timestamped subfolder at the chosen location. Choose selected frames, shown frames, either pick set or the entire shoot (including skips). Only the selected and shown options respect filters. Check the pick count first. Each full-resolution sRGB JPEG has a JSON recipe. `report.json` lists errors and counts. Stop finishes the current photo. Single-photo exports from Develop go to the project's Exports folder, accessible by the Exports button.

## Batch apply

In Develop, configure Skin Studio on one frame, enable it and click Apply. Choose Batch apply… in Develop and choose Current photo or a previously Copied look. To target a custom set, Ctrl/Shift-select it on the library grid before opening Develop. Shown frames follows the Develop list and search. Entire shoot includes skipped photos. Choose Skin to preserve color, Color to preserve skin, or both. Color replaces the base and all sliders. Skin replaces shared settings only, never per-face overrides. Use Reset target on a face first if you want its settings inherited. A later batch replaces the previous undo point. Undo batch skips photos edited after the batch. Applying saves recipes, not JPEGs. Back in the grid, use Export… with the intended scope to render files.

## Skin Studio

In Develop, click Skin Studio. After previews the effect; only Enable on this photo + Apply commits it. Moving a slider enables it. Cancel discards the dialog changes. Space toggles before/after in the same view, M shows mask coverage in green, wheel zooms, drag pans. For pores, check Full resolution and 100%; the initial preview is reduced. Allow time for RAW processing.

Start at Smooth 40, Texture 85, Even tone 30, Shine 25. Texture retains the finest band; Even tone reduces local chroma variation, not overall complexion differences. Faces are listed from left to right. An individual slider change creates a full override for that face. Reset target on that face restores inheritance. Overrides are linked by location in this frame, not identity. Copy, match and pinned tests use only shared settings; Recall reference on this photo restores its overrides. Applied settings are used in single and batch JPEG exports. To turn it off, uncheck Enable and Apply.

Inspect masks for beard, makeup, glasses and shadows. Small, turned or occluded faces may be missed. Body skin (0 = off) uses local segmentation and shared settings on likely exposed skin such as necks, arms and hands. Watch for spill on jewelry and lace. Blemishes softens small red/dark spot candidates and can affect freckles; Under eyes gently lifts shadows below eye landmarks. Both default to 0. No manual mask brushes or automatic learning yet. Body model: body_skin.tflite from https://storage.googleapis.com/mediapipe-models/image_segmenter/selfie_multiclass_256x256/float32/1/selfie_multiclass_256x256.tflite . On Signature RAWs the local pass operates on 16-bit linear pixels after metering and before the creative grade. Camera RAWs use a 16-bit camera conversion; JPEG/PNG uses the existing 8-bit input path. Full and preview masks can differ. The full-size working preview isn't an exported JPEG.


Catalogs, thumbnails, references and individual exports live under Studio/Projects, keyed by absolute source path. Keep originals in place, back up the catalog, and review results before delivery. No automatic uploads. This is a prototype, not a packaged installer.

## Project history

AutoPic began on March 15, 2026 as an experiment in subject-aware portrait editing. That first approach didn’t work out in practice. A later wedding shoot led to Freedom Studio, which replaces the prototype. The original code remains in [Git history](https://github.com/JStaRFilms/autopic/tree/0fed2c884c0ac2d680898f3b84653ef3dbca3154).
