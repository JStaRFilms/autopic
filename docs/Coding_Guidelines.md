# Coding Guidelines

- Keep modules small and purpose-built.
- Prefer pure functions for image analysis and pixel transforms.
- Any fallback behavior must be explicit and visible in the UI summary.
- Do not mutate originals; every save path must write a new file.
- Optimize for clear behavior before optimization for speed.
