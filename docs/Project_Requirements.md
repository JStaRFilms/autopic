# Project Requirements Document

## Project Overview

**Name:** autopic
**Mission:** Batch-edit portraits with intelligent exposure and contrast that prioritizes the human subject over the full frame.
**Tech Stack:** Python 3.11, Gradio, Pillow, NumPy, OpenCV

## Functional Requirements

| FR ID | Description | User Story | Status |
| :--- | :--- | :--- | :--- |
| FR-001 | Batch image ingest | As a photographer, I want to load dozens of photos at once so I can review a session quickly. | MUS |
| FR-002 | Human-aware auto analysis | As a photographer, I want the subject's tones to drive the edit so skies and backgrounds do not wreck exposure. | MUS |
| FR-003 | Preview editing mode | As a photographer, I want to preview one image at a time and tweak exposure and contrast before exporting. | MUS |
| FR-004 | Full auto export mode | As a photographer, I want one-click auto processing for the whole batch so I can get usable first-pass edits fast. | MUS |
| FR-005 | Edit diagnostics | As a photographer, I want to see what the app detected on the subject so I can trust or override the auto result. | Future |
