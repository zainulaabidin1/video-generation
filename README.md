# Visual Micro-Documentary Engine

A runnable Python + FFmpeg pipeline for original **65–72 second, 1080×1920, 30fps** vertical explainers. The default niche is **Hidden Systems, Science & True Mysteries**.

Includes Gemini research and structured scripting, Nano Banana 3 scene generation and native layer decomposition, three TTS adapters, timed animated captions, independent layer motion, audio mastering, SQLite history, campaign metadata, validation, and landscape compilations.

**Start with mock mode. It makes no API calls and spends no provider credits.** It creates an actual 68-second MP4, not a placeholder file.

## Quick start

Python **3.10+ is recommended and required for live Gemini use**. The offline mock also works with Python 3.9, including the macOS system Python used for the supplied sample. Use a current Python with OpenSSL for live HTTPS providers.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python run.py --mock
```

Windows: activate with `.venv\Scripts\activate`. Native FFmpeg is optional: `imageio-ffmpeg` supplies a portable binary. A system FFmpeg build must include `libx264`, AAC, `libass`, `zoompan`, and `overlay`. If available, `ffprobe` is used; otherwise metadata is inspected through FFmpeg.

Mock mode uses original procedural engineering diagrams and ambient audio. macOS `say` or Linux `espeak` supplies offline narration when installed. Otherwise it uses an explicitly identified **nonverbal test signal**. Mock captions use approximate proportional timing. Mock assets always explain cavitation, even if `--topic` requests something else; the request is preserved separately. Mock output is marked **test only**, never publish-ready.

The render takes several minutes on a CPU. Every scene is animated at full output resolution. Completed stages and scenes are reusable when rerunning the same command. Separate topics/configurations receive separate output folders.

## Live setup

```bash
python -m pip install -r requirements-live.txt
cp .env.example .env
```

Set these in `.env`:

```dotenv
GEMINI_API_KEY=your-key
GEMINI_SCRIPT_MODEL=gemini-2.5-pro
GEMINI_IMAGE_MODEL=gemini-nano-banana-3
GEMINI_IMAGE_SIZE=1K
IMAGE_LAYERS=native
TTS_PROVIDER=elevenlabs
ELEVENLABS_API_KEY=your-key
ELEVENLABS_VOICE_ID=your-licensed-voice-id
```

Get a Gemini API key through [Google AI Studio](https://aistudio.google.com/). Confirm access and billing for the configured models. Models are configurable; unavailable models fail explicitly rather than silently substituting another model.

The image adapter uses the official `google-genai` SDK and its **v1beta interactions API**. Upgrade the SDK if your installed version lacks `client.interactions`. The code follows Google's documented [image generation, native alpha and layer decomposition](https://ai.google.dev/gemini-api/docs/image-generation) interfaces. Native mode makes approximately **36 image operations for 18 scenes**: generation plus decomposition per scene. Retries can add calls. Use `IMAGE_LAYERS=flat` to request one opaque image per scene; it still animates camera motion but has no independent foreground parallax.

All scene generations share a style guide and reference the previous generation interaction. Native decomposition validates registered canvas dimensions and actual foreground alpha. It stops if the provider returns flattened or unusable layers; it does not fake transparency.

### Voice providers

| Provider | Configuration | Alignment |
|---|---|---|
| ElevenLabs (default) | `ELEVENLABS_API_KEY`, `ELEVENLABS_VOICE_ID`, optional `ELEVENLABS_MODEL` | Provider character alignment grouped into words |
| OpenAI | `TTS_PROVIDER=openai`, `OPENAI_API_KEY`, optional model and voice | Local faster-whisper word timestamp estimates |
| Google Cloud | `TTS_PROVIDER=google`, Application Default Credentials, optional `GOOGLE_TTS_VOICE` | SSML word-start marks, with estimated ends; Whisper fallback if marks are missing |

For Google Cloud or Whisper:

```bash
python -m pip install -r requirements-tts.txt
```

Google Cloud TTS uses its own enabled Cloud API, billing, and **Application Default Credentials** (`GOOGLE_APPLICATION_CREDENTIALS` can point to your credentials file); the Gemini key is not a Cloud TTS credential. Use a voice supporting SSML marks, such as the default Neural2 voice. See [Google SSML timepoints](https://docs.cloud.google.com/text-to-speech/docs/ssml).

ElevenLabs uses its [speech-with-timing endpoint](https://elevenlabs.io/docs/api-reference/text-to-speech/convert-with-timestamps). Whisper downloads the configured model on first use and requires network access for that download. Keep the selected voice and generated audio within the provider's license and consent requirements.

Timestamps are alignment estimates, not guaranteed millisecond-accurate measurements. Preview captions before posting. The script targets 175–195 words, but measured audio determines duration: at 155 WPM, 195 words would take about 75 seconds. Live mode permits only a small tempo correction (±10%) to reach 68 seconds when necessary; excessive mismatch stops the job. It never pads or loops narration to meet duration.

## Commands

```bash
python run.py --topic "How optical fibers guide light"
python run.py --auto-topic
python run.py --campaign-brief examples/brief.json
python run.py --mock --output output
python compile.py --count 8
python compile.py --count 8 --theme "cavitation"
```

`--auto-topic` selects an unused topic from a curated engineering/science list using local history. It is not a live trend scraper. Topic, auto-topic and campaign-brief modes are mutually exclusive.

The example campaign is deliberately **unconfirmed**. Replace its sample brand details and set `rights_confirmed=true` only after reviewing the actual rights. The validator otherwise blocks campaign readiness. Briefs can specify hashtags, mentions, disclosure and CTA overlays, accepted platforms, duration rules, geographical notes and submission window. Submission deadlines are recorded from the brief; no universal deadline is assumed. There is no upload, payment, marketplace scraping or automatic submission in this project.

`--output` changes the root folder. The same request reuses its job folder. When deliberately changing cached content or provider settings, use a fresh output root to avoid mixing artifacts from different production runs. Delete only the affected generated artifacts if you want to regenerate that stage; completed image scenes have `complete.json` markers and rendered segments are reused.

## Output

```text
output/
  history.db
  <topic-slug>-<request-hash>/
    request.json                 # Inputs; never API keys
    job.json                     # Last stage/status
    script.json                  # Storyboard, claims, source links
    research.json                # Live grounded research
    fact_review.json             # Live model review
    assets/                      # Scene images and registered layers
    voice.wav                    # Normalized narration
    words.json                   # Word timing
    audio.json                   # Alignment method, timing, music rights
    mix.wav                      # Mastered voice, ambient bed and SFX
    captions.ass                 # Animated 3-word caption groups
    captions.layout.json         # Measured design bounds
    segments/                    # Reusable animated scenes
    final_short_9x16.mp4
    validation.json
    publish_pack.json
```

Captions sit at approximately **62% of frame height**, shifted slightly left to leave room for right-side controls. Font size adapts to 3-word group width. Header, disclosure and CTA use a conservative layout preset; platform UI differs by device and can change, so inspect the actual app preview.

Narration and the finished mix are normalized using two-pass FFmpeg loudness measurement to target **−14 LUFS**, with a **−1.5 dBTP** target. Music receives −24 dB gain and additional sidechain ducking. If `MUSIC_PATH` is omitted, an original local ambient bed is generated. External music needs a full-length local file and a `MUSIC_LICENSE` description. Transition ticks are generated locally.

## Validation and editorial review

The validator checks:

- Measured duration in both the requested 65–72 second production range and the broader 63–75 second guard range.
- 1080×1920 resolution, 30fps, H.264 video and AAC audio.
- Integrated mix loudness, true peaks, and silence longer than 1.5 seconds in both narration and the final mix.
- Measured caption bounds against the layout preset.
- Campaign caption requirements, banned phrases, duration and rights confirmation.
- Normalized word-sequence similarity against the previous 20 outputs (default threshold 0.78).

Similarity is an editorial heuristic, not semantic plagiarism detection or a prediction of platform enforcement. Mock history is separate from live history. A resumed job does not count as a duplicate of itself.

Live scripts first use Google Search grounding, then structured generation, then a separate model review against the research. Missing source links, invalid claim references, malformed scripts or a negative review stop generation. This is **research-assisted fact review**, not a substitute for reading sources. Inspect sources, generated scientific imagery, context and rights yourself.

`publish_pack.json` contains platform text, synthetic-content review metadata, campaign details and an editorial checklist. A live technical pass yields `technical_checks_passed_review_required`; mock output yields `mock_test_only`. `ready_to_publish` remains false because this CLI does not record a human approval or publish.

Technical checks cannot guarantee TikTok Creator Rewards, YPP, Instagram monetization or campaign acceptance. Country/account eligibility, originality, sponsored-content restrictions, disclosure rules, rights and current program terms still apply. Animation and AI assets alone do not establish eligibility. Relevant policies: [TikTok Creator Rewards](https://support.tiktok.com/en/business-and-creator/creator-rewards-program/creator-rewards-program), [YouTube monetization](https://support.google.com/youtube/answer/1311392), and [YouTube altered/synthetic content](https://support.google.com/youtube/answer/14328491).

## Compilations

`python compile.py --count 8` selects eight distinct history entries, adds a 2-second chapter card per entry, and renders **1920×1080** video with a blurred background and centered original episode. Mock entries are excluded unless `--include-mock` is supplied. `--theme` filters topic text; review the selection for narrative coherence.

Eight 68-second episodes plus cards take about **9 minutes 20 seconds**. A compilation is a presentation export; it does not automatically qualify for watch-hour monetization or resolve reused-content concerns. Consider a new introduction, commentary and editorial transitions before publication.

Test the compilation renderer using the one supplied mock episode:

```bash
python compile.py --count 1 --include-mock --destination output/compilation_demo.mp4
```

It stops if insufficient distinct episodes exist rather than repeating one video eight times.

## Tests

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
# Explicit full-resolution, full-duration smoke test (several minutes):
RUN_RENDER_TESTS=1 python -m pytest -q -m integration
```

Tests cover storyboard and claim validation, history isolation and deduplication, native-alpha checks, provider timing conversion, campaign requirements, caption bounds and a full offline render. Mock tests do not prove live credentials, model access, API billing, generation quality or platform acceptance. No live API calls are made by tests.

## Project structure and recovery

`src/script_gen.py`, `image_gen.py`, `audio_gen.py`, `video_render.py`, `validator.py`, and `compile_longform.py` implement the requested modules. `campaign.py`, `history.py`, `models.py`, `common.py`, and `config.py` provide shared contracts and storage.

Retries are bounded for transient provider failures. HTTP timeouts and partial media outputs cannot be mistaken for completed final videos. The CLI returns a nonzero exit code on failure and saves a sanitized `failure.json`. API requests may still be billed if a connection fails after a provider processed them; stage caching limits repeat work but is not a transactional billing guarantee. Review spending before large batches.

Keep `.env` and Cloud credentials private. This is a local CLI, not a concurrent multi-user job service. Run jobs serially in a given output root. Back up `history.db` and source/provenance files before clearing generated media.
