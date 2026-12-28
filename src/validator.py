import math
import re
import subprocess

from .campaign import campaign_checks
from .common import load_json, probe, run, save_json
from .video_render import SAFE


def audio_measurements(path, settings):
    result = subprocess.run([settings.ffmpeg, "-hide_banner", "-i", str(path), "-vn", "-af",
        "silencedetect=noise=-45dB:d=1.5,loudnorm=I=-14:TP=-1.5:LRA=9:print_format=json",
        "-f", "null", "-"], capture_output=True, text=True, timeout=180)
    if result.returncode:
        raise ValueError("Audio analysis failed: " + result.stderr[-1000:])
    import json
    match = re.search(r'\{\s*"input_i".*?\}', result.stderr, re.S)
    if not match:
        raise ValueError("Audio measurement missing")
    stats = json.loads(match.group())
    silences = [float(x) for x in re.findall(r"silence_duration: ([\d.]+)", result.stderr)]
    return {"integrated_lufs": float(stats["input_i"]), "true_peak_dbfs": float(stats["input_tp"]),
            "silence_intervals_over_1_5_sec": silences}


def publish_pack(script, audio, mock, campaign=None):
    campaign = campaign or {}
    suffix = " ".join(campaign.get("required_hashtags", []) + campaign.get("required_mentions", []))
    disclosure = campaign.get("disclosure_text", "")
    caption = "\n".join(x for x in (script["description"], disclosure, suffix) if x)
    source_text = "\n".join(s["url"] for s in script["sources"])
    return {"status": "pending_validation", "ready_to_publish": False, "mock": mock,
            "youtube": {"title": script["title"][:100], "description": caption + "\n\nSources:\n" + source_text,
                        "tags": script["tags"], "privacyStatus": "private", "containsSyntheticMedia": True,
                        "paid_promotion_review_required": bool(campaign)},
            "tiktok": {"caption": caption, "ai_content_label_review_required": True,
                       "branded_content_review_required": bool(campaign)},
            "instagram": {"caption": caption, "paid_partnership_review_required": bool(campaign)},
            "content_rewards": {"campaign_id": campaign.get("campaign_id"), "post_urls": {},
                "submission_window_minutes": campaign.get("submission_window_minutes"),
                "accepted_platforms": campaign.get("accepted_platforms", []),
                "eligible_geographies": campaign.get("eligible_geographies", []),
                "submission_status": "not_published", "terms_url": campaign.get("terms_url"),
                "rights_confirmed": campaign.get("rights_confirmed", False)},
            "provenance": {"sources": script["sources"], "fact_review": script.get("fact_review"),
                           "audio": audio},
            "manual_review": ["Verify factual claims against original sources",
                "Review scientific accuracy of generated imagery", "Confirm footage, voice, and music rights",
                "Check platform UI placement in current app previews", "Confirm account and country eligibility",
                "Review originality, AI disclosure and paid promotion requirements"],
            "eligibility_guaranteed": False,
            "notice": "Technical checks are not platform approval or a guarantee of monetization. No publishing is performed."}


def validate_video(video, script, audio, settings, job_dir, history_check, mock=False, campaign=None):
    metadata = probe(video, settings)
    duration = float(metadata["format"]["duration"])
    v = next((s for s in metadata["streams"] if s["codec_type"] == "video"), {})
    a = next((s for s in metadata["streams"] if s["codec_type"] == "audio"), {})
    numerator, denominator = v.get("r_frame_rate", "0/1").split("/")
    fps = float(numerator) / float(denominator)
    final_audio = audio_measurements(video, settings)
    voice_audio = audio_measurements(job_dir / "voice.wav", settings)
    layout = load_json(job_dir / "captions.layout.json")
    boxes = layout["caption_boxes"]
    safe = all(b["x"] - 6 >= SAFE["left"] and b["x"] + b["width"] + 6 <= 1080 - SAFE["right"]
               and b["y"] >= SAFE["top"] and b["y"] + b["height"] <= 1920 - SAFE["bottom"] for b in boxes)
    pack = publish_pack(script, audio, mock, campaign)
    campaign_report = campaign_checks(campaign, pack, script["narration_full"], duration)
    checks = {"duration_63_to_75": 63 <= duration <= 75, "production_duration_65_to_72": 65 <= duration <= 72,
              "resolution_1080x1920": (v.get("width"), v.get("height")) == (1080, 1920),
              "fps_30": abs(fps - 30) < .001, "h264_aac": v.get("codec_name") == "h264" and a.get("codec_name") == "aac",
              "audio_no_clipping": math.isfinite(final_audio["true_peak_dbfs"]) and final_audio["true_peak_dbfs"] <= -.1,
              "mix_loudness": math.isfinite(final_audio["integrated_lufs"]) and -16 <= final_audio["integrated_lufs"] <= -12,
              "no_long_dead_air": not voice_audio["silence_intervals_over_1_5_sec"] and not final_audio["silence_intervals_over_1_5_sec"],
              "caption_safe_zone": safe and bool(boxes), "campaign_requirements": campaign_report["passed"],
              "script_distinct": history_check["passed"] or mock}
    report = {"passed": all(checks.values()), "checks": checks, "duration": duration, "fps": fps,
              "audio": final_audio, "voice": voice_audio, "similarity": history_check,
              "campaign": campaign_report, "mock": mock,
              "caption_safety": "Measured design preset; manual app preview required",
              "policy_approval": "not_determined"}
    save_json(job_dir / "validation.json", report)
    pack["technical_checks_passed"] = report["passed"]
    pack["status"] = ("mock_test_only" if mock else "technical_checks_passed_review_required") if report["passed"] else "blocked"
    pack["validation"] = "validation.json"
    save_json(job_dir / "publish_pack.json", pack)
    return report
