import copy
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from src.audio_gen import character_words
from src.campaign import campaign_checks, read_campaign
from src.common import load_json, save_json, slugify
from src.config import Settings
from src.history import History, similarity
from src.image_gen import check_layers, image_blocks, mock_layers
from src.models import validate_script
from src.script_gen import mock_script
from src.validator import publish_pack
from src.video_render import ass_text, ass_time, write_captions
from src import validator


def test_storyboard_contract_and_word_count():
    script = mock_script("requested demo")
    assert 175 <= len(script["narration_full"].split()) <= 195
    assert len(script["scenes"]) == 18
    assert sum(s["duration_sec"] for s in script["scenes"]) == pytest.approx(68)
    assert script["requested_topic"] == "requested demo"
    broken = copy.deepcopy(script)
    broken["narration_full"] += " extra"
    with pytest.raises(ValueError, match="concatenate"):
        validate_script(broken)


def test_claim_indices_are_validated():
    script = mock_script("demo")
    script["claims"][0]["source_indices"] = [99]
    with pytest.raises(ValueError, match="source_indices"):
        validate_script(script)


def test_dedup_blocks_duplicate_but_allows_resume_and_separates_mock(tmp_path):
    history = History(tmp_path / "history.db")
    try:
        script = mock_script("demo")
        history.record("one", script, tmp_path / "one.mp4", False)
        assert not history.check(script["narration_full"], "two")["passed"]
        assert history.check(script["narration_full"], "one")["passed"]
        assert history.check(script["narration_full"], "two", mock=True)["passed"]
        assert history.topic_exists(script["topic"])
        assert similarity("HELLO, world!", "hello world") == 1
    finally:
        history.close()


def test_native_layers_require_real_alpha(tmp_path):
    paths = mock_layers(mock_script("demo")["scenes"][0], tmp_path)
    check_layers(paths)
    Image.new("RGBA", (1080, 1920), (20, 20, 20, 255)).save(paths[1])
    with pytest.raises(ValueError, match="transparency"):
        check_layers(paths)


def test_provider_character_timing_becomes_words():
    alignment = {"characters": list("Hi you"), "character_start_times_seconds": [0, .1, .2, .3, .4, .5],
                 "character_end_times_seconds": [.1, .2, .3, .4, .5, .6]}
    result = character_words(alignment)
    assert result == [{"word": "Hi", "start": 0., "end": .2}, {"word": "you", "start": .3, "end": .6}]


def test_campaign_packet_and_missing_rights():
    campaign = read_campaign(Path(__file__).parents[1] / "examples/brief.json")
    script = mock_script("demo")
    pack = publish_pack(script, {}, False, campaign)
    report = campaign_checks(campaign, pack, script["narration_full"], 68)
    assert not report["passed"] and any("rights" in i for i in report["issues"])
    campaign["rights_confirmed"] = True
    assert campaign_checks(campaign, pack, script["narration_full"], 68)["passed"]
    pack["tiktok"]["caption"] = "missing requirements"
    assert not campaign_checks(campaign, pack, script["narration_full"], 68)["passed"]
    assert not pack["ready_to_publish"]


def test_caption_timing_escaping_and_safe_width(tmp_path):
    assert ass_time(3661.125) == "1:01:01.12"
    assert "{" not in ass_text("{danger}\\x")
    settings = Settings.load(tmp_path)
    stamps = [{"word": "extraordinary", "start": 0., "end": .4},
              {"word": "engineering", "start": .4, "end": .8},
              {"word": "mechanisms", "start": .8, "end": 1.2}]
    path = tmp_path / "captions.ass"
    write_captions(stamps, path, settings)
    box = load_json(path.with_suffix(".layout.json"))["caption_boxes"][0]
    assert box["width"] <= 720
    assert "\\pos(500,1190)" in path.read_text()
    assert path.read_text().count("Dialogue:") == 3


def test_filesystem_slug_and_atomic_json(tmp_path):
    assert slugify("../../Hello $(whoami)") == "hello-whoami"
    path = tmp_path / "record.json"
    save_json(path, {"status": "complete"})
    assert load_json(path) == {"status": "complete"}
    assert not path.with_suffix(".json.tmp").exists()


@pytest.mark.parametrize("failure", ["duration", "resolution", "fps", "peak", "silence", "captions", "similarity"])
def test_quality_gate_blocks_bad_media(monkeypatch, tmp_path, failure):
    metadata = {"format": {"duration": 62 if failure == "duration" else 68}, "streams": [
        {"codec_type": "video", "codec_name": "h264", "width": 720 if failure == "resolution" else 1080,
         "height": 1920, "r_frame_rate": "24/1" if failure == "fps" else "30/1"},
        {"codec_type": "audio", "codec_name": "aac"}]}
    monkeypatch.setattr(validator, "probe", lambda *args: metadata)
    monkeypatch.setattr(validator, "audio_measurements", lambda *args: {
        "integrated_lufs": -14, "true_peak_dbfs": 0 if failure == "peak" else -1.5,
        "silence_intervals_over_1_5_sec": [2] if failure == "silence" else []})
    save_json(tmp_path / "captions.layout.json", {"caption_boxes": [{"x": 0 if failure == "captions" else 150,
        "y": 1150, "width": 600, "height": 90}]})
    report = validator.validate_video(tmp_path / "video.mp4", mock_script("demo"), {}, Settings.load(tmp_path),
        tmp_path, {"passed": failure != "similarity"}, mock=False)
    assert not report["passed"]
    assert load_json(tmp_path / "publish_pack.json")["status"] == "blocked"


def test_image_interaction_extracts_all_registered_layers():
    import base64
    blocks = [SimpleNamespace(type="image", data=base64.b64encode(b"layer0").decode()),
              SimpleNamespace(type="image", data=base64.b64encode(b"layer1").decode())]
    interaction = SimpleNamespace(steps=[SimpleNamespace(type="model_output", content=blocks)])
    assert image_blocks(interaction) == [b"layer0", b"layer1"]


def test_compilation_rejects_insufficient_distinct_episodes(tmp_path):
    from src.compile_longform import compile_episodes
    with pytest.raises(ValueError, match="distinct rendered episodes"):
        compile_episodes(Settings.load(tmp_path), count=8)


@pytest.mark.integration
@pytest.mark.skipif(os.getenv("RUN_RENDER_TESTS") != "1", reason="Set RUN_RENDER_TESTS=1 for a full 68-second render")
def test_full_mock_68_second_render(tmp_path):
    root = Path(__file__).parents[1]
    result = subprocess.run([sys.executable, str(root / "run.py"), "--mock", "--output", str(tmp_path)],
                            cwd=root, capture_output=True, text=True, timeout=1800)
    assert result.returncode == 0, result.stdout + result.stderr
    report = load_json(next(tmp_path.glob("*/validation.json")))
    assert report["passed"] and report["duration"] == pytest.approx(68, abs=.08)
    pack = load_json(next(tmp_path.glob("*/publish_pack.json")))
    assert pack["status"] == "mock_test_only" and not pack["ready_to_publish"]
