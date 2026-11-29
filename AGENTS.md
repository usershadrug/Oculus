# Agent instructions for Oculus

- Continue from the current repository state; do not recreate the application.
- Before coding, read `HANDOFF.md`, `TASKS.md`, `README.md`, and the relevant source files.
- Work in small, reviewable stages. After each stage, run relevant checks, inspect the diff, update `HANDOFF.md` and `TASKS.md`, then commit the completed stage to `main` through the approved GitHub access.
- Never write credentials, API keys, tokens, private screen captures, local databases, or secrets into source, docs, logs, or commits. Keep provider keys in the existing secure/non-persistent mechanism where possible; disclose storage behavior to the user.
- Preserve current functionality unless the task explicitly changes it. Keep screen capture privacy protections and command-confirmation safeguards.
- Prefer accessible contrast, keyboard navigation, visible focus, reduced-motion support, and graceful behavior on Windows 10/11 and constrained displays.
- Keep UI copy in English per product requirements.
- Do not claim Windows packaging, hardware, provider, or integration tests passed unless they were actually run. Record limitations and the exact next step in `HANDOFF.md`.
