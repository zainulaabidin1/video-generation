import difflib
import re
import sqlite3


def normalize(text):
    return " ".join(re.findall(r"[a-z0-9]+", text.lower()))


def similarity(a, b):
    left, right = normalize(a), normalize(b)
    return difflib.SequenceMatcher(None, left.split(), right.split(), autojunk=False).ratio()


class History:
    def __init__(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), timeout=20)
        self.db.execute("""CREATE TABLE IF NOT EXISTS videos (
            job_id TEXT PRIMARY KEY, topic TEXT NOT NULL, narration TEXT NOT NULL,
            video_path TEXT NOT NULL, mock INTEGER NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
        self.db.commit()

    def topic_exists(self, topic):
        return self.db.execute("SELECT 1 FROM videos WHERE lower(topic)=lower(?) AND mock=0", (topic,)).fetchone() is not None

    def check(self, narration, job_id, mock=False, threshold=0.78):
        rows = self.db.execute("SELECT job_id,narration FROM videos WHERE job_id != ? AND mock=? "
                               "ORDER BY created_at DESC LIMIT 20", (job_id, int(mock))).fetchall()
        matches = [{"job_id": key, "score": round(similarity(narration, old), 4)} for key, old in rows]
        maximum = max([m["score"] for m in matches], default=0)
        return {"passed": maximum < threshold, "max_similarity": maximum, "threshold": threshold,
                "compared": len(matches), "method": "normalized_word_sequence; editorial heuristic"}

    def record(self, job_id, script, video, mock):
        self.db.execute("INSERT OR REPLACE INTO videos(job_id,topic,narration,video_path,mock) VALUES (?,?,?,?,?)",
                        (job_id, script.get("topic", script["title"]), script["narration_full"], str(video), int(mock)))
        self.db.commit()

    def episodes(self, count, include_mock=False):
        condition = "" if include_mock else " WHERE mock=0"
        return self.db.execute("SELECT video_path,topic FROM videos" + condition +
                               " ORDER BY created_at DESC LIMIT ?", (count,)).fetchall()

    def close(self):
        self.db.close()
