"""Documented Gemini image interactions, native decomposition, and offline diagrams."""
import base64
import logging
import math
from pathlib import Path

from PIL import Image, ImageDraw

from .common import load_json, retry, save_json
from .models import STYLE
from .script_gen import gemini_client

LOG = logging.getLogger("pipeline")
W, H = 1080, 1920


def image_blocks(interaction):
    images = []
    for step in interaction.steps or []:
        if step.type == "model_output":
            for block in step.content or []:
                if block.type == "image" and block.data:
                    images.append(base64.b64decode(block.data))
    return images


def mock_layers(scene, destination):
    """Original vector-like test art, deliberately not represented as AI output."""
    index = scene["scene_id"] - 1
    bg = Image.new("RGB", (W, H), "#0b1424")
    draw = ImageDraw.Draw(bg)
    for y in range(H):
        draw.line((0, y, W, y), fill=(10 + y // 180, 20 + y // 120, 35 + y // 90))
    for x in range(0, W, 90):
        draw.line((x, 340, x, 1540), fill="#1e3345", width=1)
    for y in range(350, 1500, 90):
        draw.line((0, y, W, y), fill="#1e3345", width=1)
    fg = Image.new("RGBA", (W, H))
    d = ImageDraw.Draw(fg)
    cx, cy = 520, 810
    # Eighteen different compositions: blade/cavities, collapsing bubble,
    # pitted surface, and blade redesign. Foreground moves independently.
    phase = index // 5
    if phase in (0, 3):
        angle = index * 0.37
        for blade in range(3):
            a = angle + blade * 2 * math.pi / 3
            points = [(cx + math.cos(a + delta) * radius, cy + math.sin(a + delta) * radius)
                      for delta, radius in [(-.2, 65), (-.4, 310), (.12, 365), (.45, 180)]]
            d.polygon(points, fill="#28677b", outline="#58e5e5", width=6)
        d.ellipse((cx - 78, cy - 78, cx + 78, cy + 78), fill="#f0ae48", outline="#fff0c0", width=7)
        for n in range(11 + index):
            x = 170 + ((n * 91 + index * 29) % 720)
            y = 500 + ((n * 117 + index * 43) % 650)
            radius = 8 + n % 5 * 7
            d.ellipse((x - radius, y - radius, x + radius, y + radius), outline="#61d9e5", width=3)
    elif phase == 1:
        radius = max(65, 270 - (index - 5) * 42)
        for r in (radius, radius + 35, radius + 75):
            d.ellipse((cx - r, cy - r, cx + r, cy + r), outline="#50cfdd", width=5)
        for j in range(12):
            a = j * math.pi / 6
            d.line((cx + math.cos(a) * 360, cy + math.sin(a) * 360,
                    cx + math.cos(a) * (radius + 25), cy + math.sin(a) * (radius + 25)), fill="#f0b44d", width=7)
        d.polygon([(490, 1060), (550, 1060), (520, 910)], fill="#f0b44d")
    else:
        d.rounded_rectangle((140, 760, 900, 1100), radius=30, fill="#365567", outline="#77bed1", width=5)
        for j in range(20):
            x, y = 185 + (j * 89 % 650), 800 + (j * 61 % 250)
            r = 7 + (j + index) % 17
            d.ellipse((x - r, y - r, x + r, y + r), fill="#0e1b2c", outline="#91b5bd", width=3)
        d.polygon([(475, 500), (535, 500), (535, 670), (570, 670), (505, 750), (440, 670), (475, 670)], fill="#eeb249")
    bg.save(destination / "layer_0.png")
    fg.save(destination / "layer_1.png")
    return [str(destination / "layer_0.png"), str(destination / "layer_1.png")]


def check_layers(paths):
    if len(paths) < 2:
        raise ValueError("Native decomposition returned fewer than two layers; use IMAGE_LAYERS=flat explicitly if needed")
    with Image.open(paths[0]) as base:
        size = base.size
    for path in paths[1:]:
        with Image.open(path) as layer:
            if layer.size != size:
                raise ValueError("Native layers are not registered to the same canvas")
            if "A" not in layer.getbands() or layer.getchannel("A").getextrema()[0] > 15:
                raise ValueError("Foreground lacks usable transparency; inspect provider response")


def generate_images(script, settings, job_dir, mock=False):
    asset_root = job_dir / "assets"
    asset_root.mkdir(exist_ok=True)
    manifest = asset_root / "manifest.json"
    if manifest.exists():
        data = load_json(manifest)
        if all((job_dir / p).exists() for scene in data for p in scene["layers"]):
            return [{**s, "layers": [str(job_dir / p) for p in s["layers"]]} for s in data]
    client = None if mock else gemini_client()
    if client and not hasattr(client, "interactions"):
        raise RuntimeError("Installed google-genai lacks interactions support; upgrade it with Python 3.10+")
    reference_id = None
    results = []
    for scene in script["scenes"]:
        destination = asset_root / f"scene_{scene['scene_id']:02d}"
        destination.mkdir(exist_ok=True)
        marker = destination / "complete.json"
        if marker.exists():
            saved = load_json(marker)
            paths = [str(destination / name) for name in saved["files"]]
            if all(Path(p).exists() for p in paths):
                reference_id = saved.get("reference_id") or reference_id
                results.append({"scene_id": scene["scene_id"], "layers": paths})
                continue
        LOG.info("Visual %s/%s (%s)", scene["scene_id"], len(script["scenes"]), "mock" if mock else settings.image_model)
        if mock:
            paths = mock_layers(scene, destination)
        else:
            kwargs = {"model": settings.image_model,
                      "input": f"{STYLE}\nCreate a distinct documentary shot: {scene['nano_banana_prompt']}. "
                               "Match the visual palette and rendering style of the previous shot, but change composition.",
                      "response_format": {"type": "image", "aspect_ratio": "9:16", "image_size": settings.image_size,
                                          "mime_type": "image/png", "background": "opaque"}}
            if reference_id:
                kwargs["previous_interaction_id"] = reference_id
            generated = retry(lambda: client.interactions.create(**kwargs))
            images = image_blocks(generated)
            if not images:
                raise ValueError("Image generation returned no image; inspect prompt/safety settings")
            (destination / "scene.png").write_bytes(images[0])
            reference_id = generated.id
            if settings.layers == "native":
                split = retry(lambda: client.interactions.create(model=settings.image_model,
                    input=[{"type": "image", "mime_type": "image/png", "data": base64.b64encode(images[0]).decode()},
                           {"type": "text", "text": "Separate this image into 3 registered full-canvas layers: "
                            "first the opaque inpainted background, then the principal subject with transparent alpha, "
                            "then secondary elements with transparent alpha. Preserve exact original coordinates and scale. "
                            "No labels or extra objects."}],
                    generation_config={"thinking_level": "high"},
                    response_format={"type": "image", "aspect_ratio": "9:16", "image_size": settings.image_size,
                                     "mime_type": "image/png"}))
                layers = image_blocks(split)
            elif settings.layers == "flat":
                layers = images[:1]
            else:
                raise ValueError("IMAGE_LAYERS must be native or flat")
            paths = []
            for i, content in enumerate(layers):
                path = destination / f"layer_{i}.png"
                path.write_bytes(content)
                # Decode now so corrupt files cannot be treated as completed assets.
                with Image.open(path) as image:
                    image.verify()
                paths.append(str(path))
            if settings.layers == "native":
                check_layers(paths)
        save_json(marker, {"files": [Path(p).name for p in paths], "reference_id": reference_id})
        results.append({"scene_id": scene["scene_id"], "layers": paths})
    save_json(manifest, [{**s, "layers": [str(Path(p).relative_to(job_dir)) for p in s["layers"]]}
                         for s in results])
    return results
