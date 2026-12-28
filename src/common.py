import hashlib
import json
import logging
import re
import subprocess
import time
from pathlib import Path

LOG = logging.getLogger("pipeline")


def save_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    temp.replace(path)


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def slugify(text):
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:70]
    return slug or "micro-documentary"


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def run(command, timeout=900):
    result = subprocess.run([str(x) for x in command], capture_output=True,
                            text=True, timeout=timeout)
    if result.returncode:
        # Do not include command arguments: provider credentials must never be logged.
        raise RuntimeError("Media process failed:\n" + result.stderr[-3500:])
    return result


def retry(operation, attempts=3):
    for attempt in range(attempts):
        try:
            return operation()
        except Exception as error:
            status = getattr(error, "code", None)
            response = getattr(error, "response", None)
            if response is not None:
                status = response.status_code
            transient = (isinstance(error, (TimeoutError, ConnectionError)) or
                         type(error).__name__ in ("Timeout", "ReadTimeout", "ConnectTimeout", "ConnectionError") or
                         status in (429, 500, 502, 503, 504))
            if not transient or attempt == attempts - 1:
                raise
            LOG.warning("Transient provider failure; retry %s/%s", attempt + 1, attempts)
            time.sleep(2 ** attempt)


def probe(path, settings):
    if settings.ffprobe:
        return json.loads(run([settings.ffprobe, "-v", "error", "-show_format",
                               "-show_streams", "-of", "json", path]).stdout)
    # imageio's portable distribution has FFmpeg but no ffprobe.
    result = subprocess.run([settings.ffmpeg, "-hide_banner", "-i", str(path)],
                            capture_output=True, text=True)
    text = result.stderr
    duration = re.search(r"Duration: (\d+):(\d+):(\d+\.\d+)", text)
    if not duration:
        raise RuntimeError("Cannot inspect media: " + text[-1200:])
    h, m, s = map(float, duration.groups())
    video = re.search(r"Video: (\w+).*? (\d{2,5})x(\d{2,5}).*?([\d.]+) fps", text)
    audio = re.search(r"Audio: (\w+)", text)
    streams = []
    if video:
        codec, width, height, fps = video.groups()
        streams.append(dict(codec_type="video", codec_name=codec, width=int(width),
                            height=int(height), r_frame_rate=f"{fps}/1"))
    if audio:
        streams.append(dict(codec_type="audio", codec_name=audio.group(1)))
    return {"format": {"duration": h * 3600 + m * 60 + s}, "streams": streams,
            "probe_backend": "ffmpeg"}
