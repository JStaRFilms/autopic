# Builder Prompt

## Stack-Specific Instructions

- Keep the app local-first and browser-based.
- Use Python for image analysis and editing; avoid adding a separate JS build unless there is a clear need.
- Person-aware exposure must key off the detected subject mask first, with a safe fallback when no subject is found.
- The UI should stay deliberately small: batch upload, auto mode, preview mode, exposure slider, contrast slider, export.

## MUS Priority Order

1. FR-002: Human-aware auto analysis
2. FR-003: Preview editing mode
3. FR-004: Full auto export mode
4. FR-001: Batch image ingest

## Special Considerations

- Favor explainable heuristics over opaque AI scoring.
- Preserve original files and export edits into a separate output directory.
- Make the app resilient to portrait sessions with bright skies or backlit backgrounds.
