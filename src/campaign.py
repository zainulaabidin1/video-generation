from .common import load_json


def read_campaign(path):
    data = load_json(path)
    if not isinstance(data, dict) or not isinstance(data.get("campaign_id"), str):
        raise ValueError("Campaign brief requires campaign_id")
    if not data.get("topic"):
        raise ValueError("Campaign brief requires topic")
    for key in ("required_hashtags", "required_mentions", "banned_words", "accepted_platforms"):
        data.setdefault(key, [])
        if not isinstance(data[key], list) or not all(isinstance(x, str) for x in data[key]):
            raise ValueError(f"Campaign {key} must be an array of strings")
    if any(not s.startswith("#") for s in data["required_hashtags"]):
        raise ValueError("required_hashtags must begin with #")
    if any(not s.startswith("@") for s in data["required_mentions"]):
        raise ValueError("required_mentions must begin with @")
    for key in ("disclosure_text", "cta_overlay"):
        if len(data.get(key, "")) > 70:
            raise ValueError(f"{key} is limited to 70 characters for safe overlay placement")
    if not isinstance(data.get("rights_confirmed", False), bool):
        raise ValueError("rights_confirmed must be a boolean")
    return data


def campaign_checks(campaign, pack, narration, duration):
    if not campaign:
        return {"passed": True, "issues": []}
    issues = []
    for platform in ("youtube", "tiktok", "instagram"):
        if campaign.get("accepted_platforms") and platform not in campaign["accepted_platforms"]:
            continue
        caption = pack[platform].get("caption", pack[platform].get("description", ""))
        for tag in campaign["required_hashtags"] + campaign["required_mentions"]:
            if tag not in caption:
                issues.append(f"{platform}: missing {tag}")
        disclosure = campaign.get("disclosure_text", "")
        if disclosure and disclosure not in caption:
            issues.append(f"{platform}: missing disclosure")
    metadata_text = " ".join(str(pack[p]) for p in ("youtube", "tiktok", "instagram"))
    for term in campaign.get("banned_words", []):
        if term.lower() in (narration + " " + metadata_text).lower():
            issues.append(f"Banned phrase present: {term}")
    if not campaign.get("min_duration", 63) <= duration <= campaign.get("max_duration", 75):
        issues.append("Campaign duration rule failed")
    if not campaign.get("rights_confirmed"):
        issues.append("Campaign rights must be confirmed in the brief")
    return {"passed": not issues, "issues": issues,
            "manual_checks": ["account/territory eligibility", "campaign acceptance", "submission deadline and rights scope"]}
