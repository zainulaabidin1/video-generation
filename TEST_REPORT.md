# Verification

Verified locally on macOS using Python 3.9.6 and the FFmpeg 7.1 binary supplied by imageio-ffmpeg.

## Automated tests

`python -m pytest -q`: **17 passed, 1 skipped**. The skipped test is the optional full-render integration test; the same full pipeline was run separately with `python run.py --mock`.

Tests cover script/narration consistency, claim-source indices, history isolation and deduplication, native image transparency, character-to-word timing, campaign disclosures and rights, caption limits, multi-image provider responses, and negative quality gates for bad duration, resolution, frame rate, peaks, silence, captions and similarity. The compilation rejects insufficient distinct episodes.

All Python sources were parsed successfully. No API credentials were used and no paid provider calls were made.

## Full vertical smoke render

Command: `python run.py --mock`

- 18 distinct procedural scene compositions, with background/foreground motion.
- Offline macOS narration, original ambient audio, and transition ticks.
- Actual output: **68.00 seconds, 1080×1920, 30fps, H.264/AAC**.
- Final mix: **−14.57 LUFS**, measured true peak **−4.16 dBFS**.
- No detected silence intervals longer than 1.5 seconds.
- Caption layout and all configured technical gates passed.
- Six representative output frames were inspected visually; `preview.jpg` is included with the sample.

Sample folder: `output/why-propellers-make-bubbles-that-can-damage-metal-mock-e48e667f/`.

## Landscape compilation smoke render

Command: `python compile.py --count 1 --include-mock --destination output/compilation_demo.mp4`

Actual output: **70.03 seconds, 1920×1080**, including a 2-second chapter card, with centered vertical content and a blurred background. This verifies the compilation path using the single generated episode; an eight-episode compilation was not rendered because eight distinct episodes were not generated.

## Limits of this verification

Live Gemini generation, native model decomposition, ElevenLabs, Google Cloud TTS and OpenAI TTS require credentials and were not exercised against live services. Their adapters follow documented interfaces and still need authenticated integration checks in the user's account. Mock caption timing is approximate. No uploads or campaign submissions were performed. Platform monetization approval is not established by these checks.
