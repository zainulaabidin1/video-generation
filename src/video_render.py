import logging
import math
import subprocess
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .common import run, save_json

LOG = logging.getLogger("pipeline")
WIDTH, HEIGHT, FPS = 1080, 1920, 30
SAFE = {"left": 110, "right": 190, "top": 220, "bottom": 420, "caption_y": 1190}


def font(settings, size):
    return ImageFont.truetype(settings.font, size) if settings.font else ImageFont.load_default(size=size)


def fitted_font(settings, text, size, max_width):
    while size > 18:
        result = font(settings, size)
        if result.getlength(text) <= max_width:
            return result
        size -= 2
    return font(settings, size)


def overlay_card(scene, script, settings, path, mock=False, campaign=None):
    image = Image.new("RGBA", (WIDTH, HEIGHT))
    d = ImageDraw.Draw(image)
    d.rounded_rectangle((100, 225, 145, 231), radius=3, fill="#54dfdf")
    d.text((165, 207), "HIDDEN SYSTEMS / FIELD NOTES", font=font(settings, 25), fill="#b8cbd8")
    label = scene["callout_label"].upper()
    label_font = fitted_font(settings, label, 47, 720)
    d.text((110, 285), label, font=label_font, fill="#f7b954")
    d.text((110, 1410), f"{scene['scene_id']:02d} / {len(script['scenes']):02d}", font=font(settings, 24), fill="#89a5b5")
    if mock:
        d.text((110, 1455), "OFFLINE DEMO / TEST ASSETS", font=font(settings, 22), fill="#89a5b5")
    if campaign:
        for text, y in ((campaign.get("disclosure_text", ""), 1315), (campaign.get("cta_overlay", ""), 1360)):
            if text:
                f = fitted_font(settings, text, 27, 730)
                d.rounded_rectangle((100, y - 5, 875, y + 39), radius=10, fill=(8, 17, 30, 230))
                d.text((115, y), text, font=f, fill="#ffffff")
    image.save(path)


def ass_time(seconds):
    centis = max(0, round(seconds * 100))
    return f"{centis // 360000}:{centis // 6000 % 60:02d}:{centis // 100 % 60:02d}.{centis % 100:02d}"


def ass_text(text):
    return text.replace("\\", "＼").replace("{", "(").replace("}", ")").replace("\n", " ")


def write_captions(stamps, path, settings):
    family = font(settings, 60).getname()[0]
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2
ScaledBorderAndShadow: yes
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{family},60,&H00FFFFFF,&H0054B9F7,&H00100B07,&HA0000000,-1,0,0,0,100,100,0,0,1,4,1,5,110,190,0,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events, boxes = [], []
    for offset in range(0, len(stamps), 3):
        group = stamps[offset:offset + 3]
        text = " ".join(w["word"] for w in group)
        f = fitted_font(settings, text, 60, 720)
        size = getattr(f, "size", 60)
        width = f.getlength(text)
        boxes.append({"text": text, "x": 500 - width / 2, "y": 1150,
                      "width": width, "height": 90, "start": group[0]["start"], "end": group[-1]["end"]})
        for index, stamp in enumerate(group):
            end = group[index + 1]["start"] if index + 1 < len(group) else stamp["end"]
            if end <= stamp["start"]:
                continue
            colored = " ".join((r"{\c&H54B9F7&}" if i == index else r"{\c&HFFFFFF&}") + ass_text(w["word"])
                               for i, w in enumerate(group))
            tags = f"{{\\an5\\pos(500,1190)\\fs{size}\\fad(25,25)\\fscx98\\fscy98\\t(0,70,\\fscx100\\fscy100)}}"
            events.append(f"Dialogue: 0,{ass_time(stamp['start'])},{ass_time(end)},Default,,0,0,0,,{tags}{colored}")
    path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    save_json(path.with_suffix(".layout.json"), {"safe_zone": SAFE, "caption_boxes": boxes})


def filter_path(path):
    # FFmpeg filter parsing is separate from shell escaping. Subprocess never uses a shell.
    return str(Path(path).resolve()).replace("\\", "/").replace(":", "\\:").replace("'", "'\\''")


def render_short(script, assets, audio, stamps, settings, job_dir, mock=False, campaign=None):
    filters = run([settings.ffmpeg, "-hide_banner", "-filters"]).stdout
    if " ass " not in filters or " zoompan " not in filters:
        raise RuntimeError("FFmpeg needs libass and zoompan; install a full FFmpeg build")
    segments = job_dir / "segments"
    segments.mkdir(exist_ok=True)
    paths = []
    boundaries = audio["scene_boundaries"]
    for index, (scene, asset) in enumerate(zip(script["scenes"], assets)):
        path = segments / f"{index:02d}.mp4"
        paths.append(path)
        if path.exists():
            continue
        frames = round(boundaries[index + 1] * FPS) - round(boundaries[index] * FPS)
        if frames <= 0:
            raise ValueError("Scene has no frames")
        LOG.info("Rendering scene %s/%s (%s frames)", index + 1, len(assets), frames)
        badge = segments / f"{index:02d}.png"
        overlay_card(scene, script, settings, badge, mock, campaign)
        command = [settings.ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-filter_complex_threads", "1"]
        for layer in asset["layers"]:
            command += ["-loop", "1", "-framerate", "30", "-i", layer]
        command += ["-loop", "1", "-framerate", "30", "-i", badge]
        graph = []
        denominator = max(frames - 1, 1)
        for layer_index in range(len(asset["layers"])):
            motion = scene["camera_motion"]
            progress = f"on/{denominator}"
            amount = .12 + layer_index * .025
            z = f"1+{amount}*{progress}" if motion != "pull_out" else f"1+{amount}*(1-{progress})"
            x = "iw/2-iw/zoom/2"
            if motion == "pan_left":
                x = f"(iw-iw/zoom)*(1-{progress})"
            elif motion == "pan_right":
                x = f"(iw-iw/zoom)*{progress}"
            graph.append(f"[{layer_index}:v]scale=1080:1920,format=rgba,"
                         f"zoompan=z='{z}':x='{x}':y='ih/2-ih/zoom/2':d=1:s=1080x1920:fps=30,"
                         f"format=rgba,setpts=PTS-STARTPTS[l{layer_index}]")
        previous = "l0"
        for layer_index in range(1, len(asset["layers"])):
            label = f"c{layer_index}"
            graph.append(f"[{previous}][l{layer_index}]overlay=shortest=1:format=auto[{label}]")
            previous = label
        graph.append(f"[{previous}][{len(asset['layers'])}:v]overlay=x='22*exp(-t*9)':y=0:shortest=1,"
                     "setsar=1,format=yuv420p[out]")
        temp = path.with_suffix(".partial.mp4")
        command += ["-filter_complex", ";".join(graph), "-map", "[out]", "-an", "-frames:v", frames,
                    "-c:v", "libx264", "-preset", settings.preset, "-crf", "20", "-threads", settings.threads,
                    "-r", "30", "-movflags", "+faststart", temp]
        run(command)
        temp.replace(path)
    listing = segments / "concat.txt"
    # All entries are generated relative filenames; topics never enter concat syntax.
    listing.write_text("\n".join(f"file '{p.name}'" for p in paths), encoding="utf-8")
    joined = job_dir / "picture.mp4"
    run([settings.ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "1",
         "-i", listing, "-c", "copy", joined])
    captions = job_dir / "captions.ass"
    write_captions(stamps, captions, settings)
    final = job_dir / "final_short_9x16.mp4"
    temporary = job_dir / "final_short_9x16.partial.mp4"
    LOG.info("Burning animated captions and muxing mastered audio")
    run([settings.ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", joined, "-i", job_dir / "mix.wav",
         "-vf", f"ass=filename='{filter_path(captions)}'", "-map", "0:v:0", "-map", "1:a:0",
         "-c:v", "libx264", "-crf", "20", "-preset", settings.preset, "-threads", settings.threads,
         "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-r", "30", "-pix_fmt", "yuv420p",
         "-t", audio["duration"], "-movflags", "+faststart", temporary])
    temporary.replace(final)
    return final
