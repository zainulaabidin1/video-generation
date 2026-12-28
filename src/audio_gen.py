import base64
import difflib
import math
import os
import re
import shutil
import subprocess
import wave
from html import escape

import numpy as np

from .common import load_json, probe, retry, run, save_json


def wav_write(path, samples, rate=48000):
    with wave.open(str(path), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(rate)
        output.writeframes((np.clip(samples, -.98, .98) * 32767).astype("<i2").tobytes())


def character_words(alignment):
    result, chars, starts, ends = [], [], [], []
    for char, start, end in zip(alignment["characters"], alignment["character_start_times_seconds"],
                                alignment["character_end_times_seconds"]):
        if char.isspace():
            if chars:
                result.append({"word": "".join(chars), "start": starts[0], "end": ends[-1]})
                chars, starts, ends = [], [], []
        else:
            chars.append(char)
            starts.append(float(start))
            ends.append(float(end))
    if chars:
        result.append({"word": "".join(chars), "start": starts[0], "end": ends[-1]})
    return result


def whisper_words(path, text):
    try:
        from faster_whisper import WhisperModel
    except ImportError as error:
        raise ValueError("This TTS needs faster-whisper: pip install -r requirements-tts.txt") from error
    model = WhisperModel(os.getenv("WHISPER_MODEL", "base.en"), device="cpu", compute_type="int8")
    segments, _ = model.transcribe(str(path), word_timestamps=True, language="en", initial_prompt=text, vad_filter=True)
    result = [{"word": w.word.strip(), "start": w.start, "end": w.end} for s in segments for w in (s.words or [])]
    left = re.findall(r"\w+", text.lower())
    right = re.findall(r"\w+", " ".join(w["word"] for w in result).lower())
    if difflib.SequenceMatcher(None, left, right, autojunk=False).ratio() < .90:
        raise ValueError("Transcription does not match narration; review the TTS before rendering")
    return result


class ElevenLabsTTS:
    def synthesize(self, text, target):
        import requests
        key, voice = os.getenv("ELEVENLABS_API_KEY"), os.getenv("ELEVENLABS_VOICE_ID")
        if not key or not voice:
            raise ValueError("Set ELEVENLABS_API_KEY and ELEVENLABS_VOICE_ID")
        def request():
            response = requests.post(f"https://api.elevenlabs.io/v1/text-to-speech/{voice}/with-timestamps",
                headers={"xi-api-key": key}, timeout=180,
                json={"text": text, "model_id": os.getenv("ELEVENLABS_MODEL", "eleven_multilingual_v2"),
                      "voice_settings": {"stability": .45, "similarity_boost": .75, "style": .25}})
            response.raise_for_status()
            return response.json()
        data = retry(request)
        target.write_bytes(base64.b64decode(data["audio_base64"]))
        alignment = data.get("alignment") or data.get("normalized_alignment")
        if not alignment:
            raise ValueError("ElevenLabs returned no alignment")
        return character_words(alignment), "provider_character_alignment"


class OpenAITTS:
    def synthesize(self, text, target):
        import requests
        key = os.getenv("OPENAI_API_KEY")
        if not key:
            raise ValueError("Set OPENAI_API_KEY")
        payload = {"model": os.getenv("OPENAI_TTS_MODEL", "gpt-4o-mini-tts"),
                   "voice": os.getenv("OPENAI_TTS_VOICE", "onyx"), "input": text, "response_format": "mp3"}
        if payload["model"].startswith("gpt-"):
            payload["instructions"] = "Authoritative, curious documentary narrator. Clear expressive delivery around 165 words per minute."
        def request():
            response = requests.post("https://api.openai.com/v1/audio/speech", json=payload,
                                     headers={"Authorization": f"Bearer {key}"}, timeout=180)
            response.raise_for_status()
            return response.content
        target.write_bytes(retry(request))
        return whisper_words(target, text), "whisper_word_timestamp_estimates"


class GoogleTTS:
    def synthesize(self, text, target):
        try:
            from google.cloud import texttospeech_v1beta1 as tts
        except ImportError as error:
            raise ValueError("Install requirements-tts.txt for Google Cloud TTS") from error
        client = tts.TextToSpeechClient()
        tokens = text.split()
        ssml = "<speak>" + " ".join(f'<mark name="w{i}"/>{escape(word)}' for i, word in enumerate(tokens)) + "</speak>"
        response = retry(lambda: client.synthesize_speech(request=tts.SynthesizeSpeechRequest(
            input=tts.SynthesisInput(ssml=ssml),
            voice=tts.VoiceSelectionParams(language_code="en-US", name=os.getenv("GOOGLE_TTS_VOICE", "en-US-Neural2-D")),
            audio_config=tts.AudioConfig(audio_encoding=tts.AudioEncoding.MP3, speaking_rate=1.05),
            enable_time_pointing=[tts.SynthesizeSpeechRequest.TimepointType.SSML_MARK])))
        target.write_bytes(response.audio_content)
        points = {p.mark_name: p.time_seconds for p in response.timepoints}
        if len(points) != len(tokens):
            return whisper_words(target, text), "whisper_word_timestamp_estimates"
        # Google marks provide starts; word ends are bounded by the next mark.
        result = [{"word": token, "start": points[f"w{i}"],
                   "end": points.get(f"w{i+1}", points[f"w{i}"] + .30)} for i, token in enumerate(tokens)]
        return result, "google_ssml_word_starts_estimated_ends"


class MockTTS:
    def synthesize(self, text, target):
        textfile = target.with_suffix(".txt")
        textfile.write_text(text, encoding="utf-8")
        if shutil.which("say"):
            source = target.with_suffix(".aiff")
            result = subprocess.run(["say", "-v", "Daniel", "-r", "164", "-f", str(textfile), "-o", str(source)],
                                    capture_output=True, timeout=120)
            if result.returncode == 0 and source.exists() and source.stat().st_size > 1000:
                return source, "offline_speech_proportional_mock_timing"
        if shutil.which("espeak"):
            source = target.with_suffix(".wav")
            run(["espeak", "-s", "164", "-f", textfile, "-w", source])
            return source, "offline_speech_proportional_mock_timing"
        # Portable test signal keeps the pipeline usable without speech software.
        # Explicitly flagged, never marked publish-ready.
        rate, duration = 48000, 68
        t = np.arange(rate * duration) / rate
        carrier = np.sin(2 * np.pi * (150 * t + 8 * np.sin(t * 1.3)))
        envelope = .16 * (.4 + .6 * np.sin(t * 9) ** 2)
        source = target.with_suffix(".wav")
        wav_write(source, carrier * envelope)
        return source, "nonverbal_test_signal_proportional_mock_timing"


def normalize_audio(source, target, settings, extra_filter=""):
    prefix = extra_filter + "," if extra_filter else ""
    analysis = run([settings.ffmpeg, "-hide_banner", "-i", source, "-af",
        prefix + "loudnorm=I=-14:TP=-1.5:LRA=9:print_format=json", "-f", "null", "-"])
    match = re.search(r'\{\s*"input_i".*?\}', analysis.stderr, re.S)
    if not match:
        raise ValueError("FFmpeg loudness analysis failed")
    import json
    stats = json.loads(match.group())
    if not math.isfinite(float(stats["input_i"])):
        raise ValueError("Cannot normalize silent audio")
    loudnorm = (f"loudnorm=I=-14:TP=-1.5:LRA=9:measured_I={stats['input_i']}:"
                f"measured_TP={stats['input_tp']}:measured_LRA={stats['input_lra']}:"
                f"measured_thresh={stats['input_thresh']}:offset={stats['target_offset']}:linear=true")
    run([settings.ffmpeg, "-y", "-hide_banner", "-i", source, "-af", prefix + loudnorm,
         "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", target])


def produce_audio(script, settings, job_dir, mock=False):
    metadata_path = job_dir / "audio.json"
    if metadata_path.exists() and (job_dir / "mix.wav").exists():
        return load_json(metadata_path)
    raw = job_dir / "voice_raw.mp3"
    if mock:
        source, method = MockTTS().synthesize(script["narration_full"], raw)
        stamps = None
    else:
        providers = {"elevenlabs": ElevenLabsTTS, "openai": OpenAITTS, "google": GoogleTTS}
        if settings.tts_provider not in providers:
            raise ValueError("TTS_PROVIDER must be elevenlabs, openai, or google")
        stamps, method = providers[settings.tts_provider]().synthesize(script["narration_full"], raw)
        source = raw
    original_duration = float(probe(source, settings)["format"]["duration"])
    # Small natural speed adjustments only in live mode; no padding or audio loops.
    target_duration = 68.0 if mock or not 65 <= original_duration <= 72 else round(original_duration * 30) / 30
    tempo = original_duration / target_duration
    if not mock and not .90 <= tempo <= 1.10:
        raise ValueError(f"Narration is {original_duration:.1f}s; regenerate TTS near 165 WPM (no padding allowed)")
    voice = job_dir / "voice.wav"
    normalize_audio(source, voice, settings, f"atempo={tempo:.8f},atrim=duration={target_duration:.8f}")
    if stamps is None:
        tokens = script["narration_full"].split()
        weights = [max(2, len(w)) for w in tokens]
        total, cursor, stamps = sum(weights), 0., []
        for token, weight in zip(tokens, weights):
            length = target_duration * weight / total
            stamps.append({"word": token, "start": cursor, "end": cursor + length * .93})
            cursor += length
    else:
        stamps = [{"word": s["word"], "start": max(0., float(s["start"]) / tempo),
                   "end": min(target_duration, float(s["end"]) / tempo)} for s in stamps]
    previous = 0.
    for stamp in stamps:
        if not (0 <= stamp["start"] < stamp["end"] <= target_duration + .05) or stamp["start"] < previous - .05:
            raise ValueError("TTS returned invalid/nonmonotonic word timestamps")
        previous = stamp["start"]
    save_json(job_dir / "words.json", stamps)
    # Align scene cuts with narration using cumulative token counts; captions use provider timing.
    boundaries, offset = [0.], 0
    for scene in script["scenes"][:-1]:
        offset += len(scene["narration"].split())
        if offset >= len(stamps):
            raise ValueError("Word alignment is incomplete for storyboard")
        boundaries.append(round(stamps[offset]["start"] * 30) / 30)
    boundaries.append(target_duration)
    if any(b - a < .5 for a, b in zip(boundaries, boundaries[1:])):
        raise ValueError("Word alignment produced an invalid scene timeline")
    rate = 48000
    t = np.arange(int(target_duration * rate)) / rate
    music = os.getenv("MUSIC_PATH")
    license_note = os.getenv("MUSIC_LICENSE", "")
    if music and not license_note:
        raise ValueError("MUSIC_LICENSE is required for external music")
    if music:
        music_source = music
        if float(probe(music, settings)["format"]["duration"]) < target_duration:
            raise ValueError("Music is shorter than narration; provide a full-length licensed track")
    else:
        # Original quiet ambient bed. Not looped source media.
        ambient = sum(np.sin(2 * np.pi * f * t + .2 * np.sin(t * .11)) / (i + 1)
                      for i, f in enumerate((55., 82.4, 110., 164.8))) * .14
        ambient *= np.minimum(1, t / 2) * np.minimum(1, (target_duration - t) / 2)
        music_source = job_dir / "ambient.wav"
        wav_write(music_source, ambient)
        license_note = "Original procedural ambient audio generated locally"
    effects = np.zeros(len(t))
    for cut in boundaries[1:-1]:
        start = int(cut * rate)
        local = np.arange(min(int(.16 * rate), len(t) - start)) / rate
        effects[start:start + len(local)] += .035 * np.sin(2 * np.pi * (850 * local - 900 * local ** 2)) * np.exp(-local * 28)
    sfx = job_dir / "sfx.wav"
    wav_write(sfx, effects)
    premix = job_dir / "premix.wav"
    run([settings.ffmpeg, "-y", "-hide_banner", "-i", voice, "-i", music_source, "-i", sfx,
         "-filter_complex", "[0:a]asplit=2[v][side];[1:a]volume=0.0630957[m];"
         "[m][side]sidechaincompress=threshold=0.025:ratio=8:attack=15:release=250[duck];"
         "[v][duck][2:a]amix=inputs=3:duration=first:normalize=0[out]",
         "-map", "[out]", "-t", target_duration, "-ar", "48000", "-ac", "1", premix])
    normalize_audio(premix, job_dir / "mix.wav", settings)
    metadata = {"duration": target_duration, "raw_duration": original_duration, "tempo": tempo,
                "alignment_method": method, "alignment_is_approximate": mock or "estimat" in method,
                "scene_boundaries": boundaries, "music_license": license_note,
                "voice_provider": "offline_mock" if mock else settings.tts_provider}
    save_json(metadata_path, metadata)
    return metadata
