import logging
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw

from .common import probe, run, save_json
from .history import History
from .video_render import font

LOG = logging.getLogger("pipeline")


def compile_episodes(settings, count=8, include_mock=False, theme="", destination=None):
    if not 1 <= count <= 50:
        raise ValueError("--count must be between 1 and 50")
    history = History(settings.output / "history.db")
    try:
        candidates = history.episodes(500, include_mock)
    finally:
        history.close()
    episodes = []
    for oldpath, title in candidates:
        oldpath = Path(oldpath)
        relocated = settings.output / oldpath.parent.name / oldpath.name
        path = relocated if relocated.exists() else oldpath
        if path.is_file() and (not theme or theme.lower() in title.lower()):
            episodes.append((path, title))
        if len(episodes) == count:
            break
    if len(episodes) < count:
        raise ValueError(f"Need {count} distinct rendered episodes; found {len(episodes)}. "
                         "Generate more, select --theme, or use --include-mock for a test.")
    target = Path(destination).resolve() if destination else settings.output / "compilation_16x9.mp4"
    target.parent.mkdir(parents=True, exist_ok=True)
    work = target.parent / (target.stem + "_work")
    work.mkdir(exist_ok=True)
    segments = []
    for i, (video, title) in enumerate(reversed(episodes)):
        LOG.info("Compilation episode %s/%s", i + 1, count)
        card = work / f"{i:02d}_card.png"
        image = Image.new("RGB", (1920, 1080), "#0b1424")
        draw = ImageDraw.Draw(image)
        draw.text((160, 250), f"FIELD NOTES / {i+1:02d}", font=font(settings, 36), fill="#55dadd")
        for row, line in enumerate(textwrap.wrap(title, width=36)):
            draw.text((160, 360 + row * 95), line, font=font(settings, 66), fill="#f0b955")
        draw.text((160, 850), "VISUAL MICRO-DOCUMENTARIES", font=font(settings, 27), fill="#9bb5c3")
        image.save(card)
        cardvideo = work / f"{i:02d}_a.mp4"
        run([settings.ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-loop", "1", "-framerate", "30",
             "-i", card, "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", "2",
             "-c:v", "libx264", "-preset", settings.preset, "-crf", "21", "-threads", settings.threads,
             "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", "192k", cardvideo])
        episode = work / f"{i:02d}_b.mp4"
        run([settings.ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-filter_complex_threads", "1", "-i", video,
             "-filter_complex", "[0:v]split=2[b][f];[b]scale=1920:1080:force_original_aspect_ratio=increase,"
             "crop=1920:1080,boxblur=24:2[bg];[f]scale=-2:1080[fg];"
             "[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1,format=yuv420p[v]",
             "-map", "[v]", "-map", "0:a:0", "-c:v", "libx264", "-preset", settings.preset,
             "-crf", "21", "-threads", settings.threads, "-r", "30", "-c:a", "aac", "-ar", "48000",
             "-ac", "2", "-b:a", "192k", episode])
        segments.extend([cardvideo, episode])
    listing = work / "concat.txt"
    listing.write_text("\n".join(f"file '{p.name}'" for p in segments), encoding="utf-8")
    partial = target.with_suffix(".partial.mp4")
    run([settings.ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "1", "-i", listing,
         "-c", "copy", "-movflags", "+faststart", partial])
    partial.replace(target)
    data = probe(target, settings)
    video = next(s for s in data["streams"] if s["codec_type"] == "video")
    if (video.get("width"), video.get("height")) != (1920, 1080):
        raise ValueError("Compilation resolution validation failed")
    save_json(target.with_suffix(".json"), {"episodes": [str(p) for p, _ in episodes],
              "duration": float(data["format"]["duration"]), "resolution": [1920, 1080],
              "review_required": True, "monetization_eligibility_guaranteed": False,
              "notice": "Compilation is a presentation export; editorial and reuse-policy review remains required."})
    return target
