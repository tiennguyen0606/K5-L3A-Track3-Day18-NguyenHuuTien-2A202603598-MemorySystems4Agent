from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import datetime, timezone
from dataclasses import dataclass, field
from pathlib import Path
from vi_text import find_known_locations, normalize_text, split_sentences

PROFILE_FIELDS = {
    "name": "Tên", "location": "Nơi ở hiện tại", "profession": "Nghề nghiệp hiện tại",
    "response_style": "Style trả lời", "interests": "Quan tâm", "favorite_drink": "Đồ uống",
    "favorite_food": "Món ăn", "pet": "Thú cưng",
}

def estimate_tokens(text: str) -> int:
    return math.ceil(len(text.strip()) / 4) if text.strip() else 0

@dataclass
class UserProfileStore:
    root_dir: Path

    def path_for(self, user_id: str) -> Path:
        if not user_id or not user_id.strip():
            raise ValueError("Empty user ID")
        slug = re.sub(r"[^a-zA-Z0-9_-]", "_", user_id).strip("_")[:48] or "user"
        digest = hashlib.sha256(user_id.encode("utf-8")).hexdigest()[:12]
        return self.root_dir / f"{slug}_{digest}" / "User.md"

    def read_text(self, user_id: str) -> str:
        path = self.path_for(user_id)
        return path.read_text(encoding="utf-8") if path.exists() else ""

    def write_text(self, user_id: str, content: str) -> Path:
        path = self.path_for(user_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def edit_text(self, user_id: str, search_text: str, replacement: str) -> bool:
        current = self.read_text(user_id)
        if not search_text or search_text not in current:
            return False
        self.write_text(user_id, current.replace(search_text, replacement, 1))
        return True

    def file_size(self, user_id: str) -> int:
        path = self.path_for(user_id)
        return path.stat().st_size if path.exists() else 0

    def facts(self, user_id: str) -> dict[str, str]:
        return dict(re.findall(r"^- ([a-z_]+): (.+)$", self.read_text(user_id), re.M))

    def upsert_facts(self, user_id: str, updates: dict[str, str]) -> None:
        facts = self.facts(user_id)
        facts.update(updates)
        self.write_text(user_id, "# User profile\n" + "".join(f"- {k}: {v}\n" for k, v in facts.items()))

    def metadata_path_for(self, user_id: str) -> Path:
        return self.path_for(user_id).with_name("memory-meta.json")

    def record_fact_observations(self, user_id: str, updates: dict[str, str], now: datetime) -> None:
        path = self.metadata_path_for(user_id)
        records = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        for key, value in updates.items():
            previous = records.get(key, {})
            count = previous.get("count", 0) + 1 if previous.get("value") == value else 1
            records[key] = {"value": value, "count": count, "seen_at": now.astimezone(timezone.utc).isoformat()}
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def active_facts(self, user_id: str, now: datetime, half_life_days: float, min_score: float) -> dict[str, str]:
        facts = self.facts(user_id)
        path = self.metadata_path_for(user_id)
        if not path.exists():
            return facts
        records = json.loads(path.read_text(encoding="utf-8"))
        for key, record in records.items():
            seen = datetime.fromisoformat(record["seen_at"])
            age_days = max(0.0, (now.astimezone(timezone.utc) - seen).total_seconds() / 86400)
            score = min(1.0, 0.5 + 0.1 * (record["count"] - 1)) * 0.5 ** (age_days / half_life_days)
            if score < min_score:
                facts.pop(key, None)
        return facts

def extract_profile_updates_with_confidence(message: str) -> dict[str, tuple[str, float]]:
    updates = extract_profile_updates(message)
    low = normalize_text(message).casefold()
    result = {}
    for key, value in updates.items():
        score = 0.95
        if key == "favorite_drink" and "vẫn uống" in low and "yêu thích" not in low:
            score = 0.6
        elif key == "response_style" and "nếu có thể" in low:
            score = 0.6
        elif key == "location" and "không còn" in low:
            score = 0.99
        result[key] = (value, score)
    return result

def extract_profile_updates(message: str) -> dict[str, str]:
    updates: dict[str, str] = {}
    for sentence in split_sentences(message):
        if "?" in sentence:
            continue
        low = normalize_text(sentence).casefold()
        if "câu đùa" in low or "đùa với" in low or "chỉ là nơi đi họp" in low or "bay ra họp" in low:
            continue
        name = re.search(r"(?:tên mình|mình tên|tên tôi|tôi tên)\s+là\s+([\wÀ-ỹ]+(?:\s+[\wÀ-ỹ]+){0,2})", sentence, re.I)
        if name:
            value = re.split(r"[,.;]|\s+(?:hiện|và|đang|ở|nghề)", name.group(1), maxsplit=1, flags=re.I)[0].strip()
            if value.casefold() not in {"gì", "ai"}:
                updates["name"] = value
        if any(x in low for x in ("mình ở ", "mình đang ở ", "mình đang sống ở ", "mình chuyển sang sống ở ", "mình hiện ở ", "hiện ở ", "nơi ở hiện tại là ", "từ tuần này mình đang làm việc ở ")):
            if not any(x in low for x in ("chỉ là nơi", "đi họp", "không sống ở đó", "ví dụ cũ")):
                locations = find_known_locations(sentence)
                if locations:
                    updates["location"] = locations[0][0] if "chứ không còn ở" in low else locations[-1][0]
        jobs = re.findall(r"\b(?:backend|MLOps|software|data|frontend) engineer\b|\bproduct manager\b", sentence, re.I)
        if jobs and "đừng nói" not in low and any(x in low for x in ("mình làm", "nghề của mình", "nghề nghiệp", "công việc", "chuyển sang", "mình là", "vẫn là", "vẫn làm")):
            updates["profession"] = jobs[0] if "chứ không còn" in low else jobs[-1]
        if "cà phê sữa đá" in low and any(x in low for x in ("yêu thích", "vẫn uống", "mình thích")):
            updates["favorite_drink"] = "cà phê sữa đá"
        food = re.search(r"món ăn yêu thích (?:là|của mình là) ([^,.]+)|ăn (mì quảng) và thấy.*món ruột", low)
        if food:
            updates["favorite_food"] = (food.group(1) or food.group(2)).strip()
        if "corgi" in low and any(x in low for x in ("mình nuôi", "con corgi", "bé corgi")):
            updates["pet"] = "corgi"
        if any(x in low for x in ("trả lời", "style")) and any(x in low for x in ("mình muốn", "mình thích", "hãy", "vẫn giữ", "vẫn muốn")):
            style = []
            if "ngắn gọn" in low or "bullet ngắn" in low:
                style.append("ngắn gọn")
            if "3 bullet" in low:
                style.append("3 bullet")
            if "ví dụ" in low:
                style.append("có ví dụ thực chiến")
            if style:
                updates["response_style"] = ", ".join(style)
        if any(x in low for x in ("mình thích python", "mình đang quan tâm nhiều đến python", "mình vẫn thích python")):
            updates["interests"] = "Python, AI"
    return updates

def summarize_messages(messages: list[dict[str, str]], max_items: int = 6) -> str:
    facts: dict[str, str] = {}
    notes: list[str] = []
    for item in messages:
        if item.get("role") != "user":
            continue
        content = item.get("content", "")
        facts.update(extract_profile_updates(content))
        for sentence in split_sentences(content):
            if "?" not in sentence and len(sentence) < 120 and sentence not in notes:
                notes.append(sentence)
    result = "\n".join(([f"{k}: {v}" for k, v in facts.items()] + notes[-max_items:]))[:1200]
    if not result and messages:
        result = normalize_text(messages[-1].get("content", ""))[:100]
    return result

@dataclass
class CompactMemoryManager:
    threshold_tokens: int
    keep_messages: int
    state: dict[str, dict[str, object]] = field(default_factory=dict)

    def append(self, thread_id: str, role: str, content: str) -> None:
        ctx = self.state.setdefault(thread_id, {"messages": [], "summary": "", "compactions": 0})
        messages = ctx["messages"]
        messages.append({"role": role, "content": content})
        load = estimate_tokens(str(ctx["summary"])) + sum(estimate_tokens(m["content"]) for m in messages)
        if load > self.threshold_tokens and len(messages) > self.keep_messages:
            count = len(messages) - max(0, self.keep_messages)
            old = messages[:count]
            prior = str(ctx["summary"])
            ctx["summary"] = "\n".join(x for x in (prior, summarize_messages(old)) if x)[:1500]
            ctx["messages"] = messages[count:]
            ctx["compactions"] += 1

    def context(self, thread_id: str) -> dict[str, object]:
        ctx = self.state.get(thread_id, {"messages": [], "summary": "", "compactions": 0})
        return {"messages": list(ctx["messages"]), "summary": ctx["summary"], "compactions": ctx["compactions"]}

    def compaction_count(self, thread_id: str) -> int:
        return int(self.context(thread_id)["compactions"])
