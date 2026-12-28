import math
import re

STYLE = ("Clean editorial 3D cutaway illustration; physically coherent science visualization; "
         "crisp studio lighting; deep slate/navy background; amber and cyan accents; "
         "no text, no logos, no watermarks; subject in upper-middle canvas; lower 40 percent quiet.")


def words(text):
    return re.findall(r"\S+", text)


def validate_script(data):
    for name in ("title", "description", "narration_full"):
        if not isinstance(data.get(name), str) or not data[name].strip():
            raise ValueError(f"Script requires nonempty {name}")
    if not isinstance(data.get("tags"), list) or not all(isinstance(x, str) for x in data["tags"]):
        raise ValueError("tags must be a string array")
    scenes = data.get("scenes", [])
    if not 16 <= len(scenes) <= 20:
        raise ValueError("A script must have 16–20 distinct scenes")
    count = len(words(data["narration_full"]))
    if not 175 <= count <= 195:
        raise ValueError(f"Narration requires 175–195 words; received {count}")
    if " ".join(s["narration"].strip() for s in scenes) != data["narration_full"].strip():
        raise ValueError("Scene narration must concatenate exactly to narration_full")
    ids = set()
    for scene in scenes:
        for name in ("scene_id", "narration", "duration_sec", "nano_banana_prompt", "callout_label", "camera_motion"):
            if name not in scene:
                raise ValueError(f"Scene missing {name}")
        if scene["scene_id"] in ids:
            raise ValueError("Duplicate scene_id")
        ids.add(scene["scene_id"])
        duration = float(scene["duration_sec"])
        if not math.isfinite(duration) or duration <= 0:
            raise ValueError("Invalid scene duration")
        if scene["camera_motion"] not in ("push_in", "pull_out", "pan_left", "pan_right"):
            raise ValueError("Unsupported camera motion")
    if not 65 <= sum(float(s["duration_sec"]) for s in scenes) <= 72:
        raise ValueError("Storyboard duration must be 65–72 seconds")
    sources = data.get("sources", [])
    if not sources or not all(isinstance(s.get("url"), str) and
                              s["url"].startswith("https://") for s in sources):
        raise ValueError("Research sources with HTTPS URLs are required")
    if not data.get("claims"):
        raise ValueError("A claim-to-source ledger is required")
    for claim in data["claims"]:
        if not claim.get("text") or not claim.get("source_indices") or any(
                not isinstance(i, int) or not 0 <= i < len(sources) for i in claim["source_indices"]):
            raise ValueError("Each claim needs valid source_indices")
    return data


SCRIPT_SCHEMA = {
    "type": "object",
    "properties": {
        **{k: {"type": "string"} for k in ("title", "description", "narration_full")},
        "tags": {"type": "array", "items": {"type": "string"}},
        "scenes": {"type": "array", "items": {"type": "object", "properties": {
            "scene_id": {"type": "integer"}, "duration_sec": {"type": "number"},
            **{k: {"type": "string"} for k in
               ("narration", "nano_banana_prompt", "callout_label", "camera_motion")}},
            "required": ["scene_id", "duration_sec", "narration", "nano_banana_prompt", "callout_label", "camera_motion"]}},
        "claims": {"type": "array", "items": {"type": "object", "properties": {
            "text": {"type": "string"}, "source_indices": {"type": "array", "items": {"type": "integer"}}},
            "required": ["text", "source_indices"]}},
    },
    "required": ["title", "description", "tags", "narration_full", "scenes", "claims"],
}
