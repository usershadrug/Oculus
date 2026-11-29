# Oculus implementation tasks

## Current stage

- [x] Create the first `main` commit to bootstrap the empty private repository.
- [x] Import the existing AI Screen Agent v0.9 source snapshot, supplied design assets, and project handoff documents.
- [ ] Re-add `.github/workflows/tests.yml` after authorizing the separate GitHub `workflow` scope; it is not part of the current session scopes, so manual tests remain in use.
- [x] Inspect architecture, current provider/settings flows, and baseline test results.
- [x] Implement Gemini, Qwen, DeepSeek, and Claude provider profiles/transports; add mock API tests for DeepSeek/Claude and retain Qwen local autodetection.
- [x] Add an in-window Settings overlay with provider cards/logos, provider-specific API fields, and synthetic-image connection testing.
- [x] Show connected/error states; use a neutral default glow and provider-colored glow with a brief success pulse.

## Product implementation

- [x] Fix capture rate at 15 FPS and remove the user-facing FPS setting and `--fps` CLI option; update tests and docs.
- [ ] Redesign the main window with an English, minimal iOS-inspired liquid-glass style, animated gradients/glows, reduced-motion handling, and responsive behavior.
- [ ] Add custom minimal title bar, coherent hover/cursor/focus behavior, and audit every button/action.
- [ ] Produce crisp app/taskbar icon from the supplied Oculus mark and set product/application identity to Oculus.
- [ ] Add a practical Windows packaging/install path and taskbar launch experience.
- [x] Run full unit regression suite after the Settings overlay (68 passed, 2 X11-only tests skipped); native Windows and live-provider acceptance remain outstanding.

## Release and handoff

- [ ] Finalize README with the shipped setup, provider configuration, privacy, packaging, and troubleshooting instructions.
- [ ] Verify repository contains no credentials or user capture data.

## Checkpoint history

- [x] `c4b7feadd367279422c0edd2c2ec1977fa3ff4e6` — fixed capture target to 15 FPS and removed user-facing FPS controls.
- [x] `df1f671b065cf8bc0aa3cf65eee169f8dfadfcca` — added provider profiles and DeepSeek/Claude transports; mock tests pass.
- [x] `c506a768d649f0d0031cf8a4f85954bc3653e814` — added in-window provider settings, synthetic connection status, and provider glow pulse.
- [ ] Next: redesign the main dashboard in English, add smooth ambient drift, and replace the native title bar.
