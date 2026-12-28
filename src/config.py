import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


@dataclass
class Settings:
    output: Path
    ffmpeg: str
    ffprobe: str
    font: str
    script_model: str
    image_model: str
    image_size: str
    layers: str
    tts_provider: str
    preset: str
    threads: int

    @classmethod
    def load(cls, output=None):
        load_dotenv()
        binary = os.getenv("FFMPEG_PATH") or shutil.which("ffmpeg")
        if not binary:
            import imageio_ffmpeg
            binary = imageio_ffmpeg.get_ffmpeg_exe()
        fonts = [os.getenv("FONT_PATH"),
                 "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
                 "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                 "C:/Windows/Fonts/arialbd.ttf"]
        font = next((f for f in fonts if f and Path(f).is_file()), "")
        return cls(Path(output or os.getenv("OUTPUT_DIR", "output")).resolve(),
                   binary, os.getenv("FFPROBE_PATH") or shutil.which("ffprobe") or "",
                   font, os.getenv("GEMINI_SCRIPT_MODEL", "gemini-2.5-pro"),
                   os.getenv("GEMINI_IMAGE_MODEL", "gemini-nano-banana-3"),
                   os.getenv("GEMINI_IMAGE_SIZE", "1K"), os.getenv("IMAGE_LAYERS", "native"),
                   os.getenv("TTS_PROVIDER", "elevenlabs"),
                   os.getenv("RENDER_PRESET", "veryfast"),
                   int(os.getenv("RENDER_THREADS", "2")))
