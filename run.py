#!/usr/bin/env python3
"""Generate and validate one original short. Does not upload or publish."""
import argparse
import logging
import os
import sys
from pathlib import Path
from datetime import datetime, timezone

from src.audio_gen import produce_audio
from src.campaign import read_campaign
from src.common import digest, load_json, save_json, slugify
from src.config import Settings
from src.history import History
from src.image_gen import generate_images
from src.script_gen import choose_topic, generate_script
from src.validator import validate_video
from src.video_render import render_short


def build(args):
    settings = Settings.load(args.output)
    settings.output.mkdir(parents=True, exist_ok=True)
    history = History(settings.output / "history.db")
    job_dir = None
    try:
        campaign = read_campaign(args.campaign_brief) if args.campaign_brief else None
        if campaign and not campaign.get("rights_confirmed"):
            raise ValueError("Confirm campaign rights in the brief before generating assets")
        topic = args.topic or (campaign["topic"] if campaign else choose_topic(history) if args.auto_topic else
                               "Why propellers make bubbles that can damage metal")
        request = {"topic": topic, "mock": args.mock, "campaign": campaign, "version": 1,
                   "script_model": settings.script_model, "image_model": settings.image_model,
                   "image_size": settings.image_size, "layers": settings.layers, "tts": settings.tts_provider}
        # Include non-secret production options so changing a voice or music does not reuse stale audio.
        request["voice_options"] = {name: os.getenv(name, "") for name in (
            "ELEVENLABS_VOICE_ID", "ELEVENLABS_MODEL", "OPENAI_TTS_MODEL", "OPENAI_TTS_VOICE",
            "GOOGLE_TTS_VOICE", "WHISPER_MODEL", "MUSIC_LICENSE")}
        music = os.getenv("MUSIC_PATH")
        if music:
            source = Path(music).resolve()
            stat = source.stat()
            request["music"] = {"path": str(source), "size": stat.st_size, "modified_ns": stat.st_mtime_ns}
        # Preserve the standard mock fixture's stable output path across local voice settings.
        if args.mock:
            request.pop("voice_options")
            request.pop("music", None)
        job_id = slugify(topic) + ("-mock-" if args.mock else "-") + digest(request)[:8]
        job_dir = settings.output / job_id
        job_dir.mkdir(exist_ok=True)
        save_json(job_dir / "request.json", request)
        def stage(name):
            logging.info("Stage: %s", name)
            save_json(job_dir / "job.json", {"job_id": job_id, "stage": name,
                      "updated_at": datetime.now(timezone.utc).isoformat()})
        stage("script")
        script = generate_script(topic, settings, job_dir, args.mock, campaign)
        distinct = history.check(script["narration_full"], job_id, args.mock)
        if not distinct["passed"] and not args.mock:
            raise ValueError("Script too similar to recent output; choose a new angle/topic")
        # TTS first: reject invalid duration before spending on 18 image requests.
        stage("audio")
        audio = produce_audio(script, settings, job_dir, args.mock)
        stage("visuals")
        assets = generate_images(script, settings, job_dir, args.mock)
        stage("render")
        video = render_short(script, assets, audio, load_json(job_dir / "words.json"),
                             settings, job_dir, args.mock, campaign)
        stage("validation")
        report = validate_video(video, script, audio, settings, job_dir, distinct, args.mock, campaign)
        if not report["passed"]:
            failed = [k for k, v in report["checks"].items() if not v]
            raise ValueError("Quality checks failed: " + ", ".join(failed) + "; inspect validation.json")
        history.record(job_id, script, video, args.mock)
        stage("mock_complete" if args.mock else "review_required")
        print(f"Video: {video}\nValidation: {job_dir / 'validation.json'}\nPublish pack: {job_dir / 'publish_pack.json'}")
        return video
    except Exception as error:
        if job_dir:
            # Provider exceptions can contain credential-bearing URLs; save only class and local stage.
            save_json(job_dir / "failure.json", {"error_type": type(error).__name__,
                       "recovery": "Correct the configuration or failed artifact and rerun the same command"})
        raise
    finally:
        history.close()


def parser():
    result = argparse.ArgumentParser(description="65–72s visual micro-documentary generator")
    mode = result.add_mutually_exclusive_group()
    mode.add_argument("--topic")
    mode.add_argument("--auto-topic", action="store_true")
    mode.add_argument("--campaign-brief")
    result.add_argument("--mock", action="store_true", help="Offline assets; no provider calls or credits")
    result.add_argument("--output", help="Output root (default: OUTPUT_DIR or output)")
    return result


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    try:
        build(parser().parse_args())
        return 0
    except KeyboardInterrupt:
        print("Interrupted. Rerun the same command to reuse completed assets.", file=sys.stderr)
        return 130
    except Exception as error:
        # Credential/config ValueErrors are authored locally; raw HTTP bodies are not printed.
        message = str(error) if isinstance(error, (ValueError, RuntimeError)) else type(error).__name__ + ": check provider configuration and network access"
        print("Pipeline failed: " + message, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
