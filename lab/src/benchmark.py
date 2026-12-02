from __future__ import annotations

import json
import tempfile
import unicodedata
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any
from agent_advanced import AdvancedAgent
from agent_baseline import BaselineAgent
from config import load_config

@dataclass
class BenchmarkRow:
    agent_name: str
    agent_tokens_only: int
    prompt_tokens_processed: int
    recall_score: float
    response_quality: float
    memory_growth_bytes: int
    compactions: int

def load_conversations(path: Path) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError("Conversations must be a list")
    return data

def recall_points(answer: str, expected: list[str]) -> float:
    if not expected:
        return 0.0
    norm = lambda value: unicodedata.normalize("NFC", value).casefold()
    found = sum(norm(part) in norm(answer) for part in expected)
    return 1.0 if found == len(expected) else 0.5 if found else 0.0

def heuristic_quality(answer: str, expected: list[str]) -> float:
    if not answer.strip() or "chưa có thông tin" in answer.casefold():
        return 0.0
    return min(5.0, 1.0 + 4.0 * recall_points(answer, expected))

def run_agent_benchmark(agent_name: str, agent, conversations: list[dict[str, Any]], config) -> BenchmarkRow:
    threads: list[str] = []
    users = {item["user_id"] for item in conversations}
    before = sum(agent.memory_file_size(user) for user in users)
    recall_scores: list[float] = []
    qualities: list[float] = []
    serial = 0
    for conversation in conversations:
        user = conversation["user_id"]
        train_thread = f"bench-train-{serial}"
        serial += 1
        threads.append(train_thread)
        for turn in conversation["turns"]:
            agent.reply(user, train_thread, turn)
        for question in conversation["recall_questions"]:
            recall_thread = f"bench-recall-{serial}"
            serial += 1
            threads.append(recall_thread)
            answer = agent.reply(user, recall_thread, question["question"])["response"]
            expected = question["expected_contains"]
            recall_scores.append(recall_points(answer, expected))
            qualities.append(heuristic_quality(answer, expected))
    return BenchmarkRow(
        agent_name,
        sum(agent.token_usage(thread) for thread in threads),
        sum(agent.prompt_token_usage(thread) for thread in threads),
        sum(recall_scores) / len(recall_scores) if recall_scores else 0.0,
        sum(qualities) / len(qualities) if qualities else 0.0,
        sum(agent.memory_file_size(user) for user in users) - before,
        sum(agent.compaction_count(thread) for thread in threads),
    )

def format_rows(rows: list[BenchmarkRow]) -> str:
    header = "| Agent | Agent tokens only | Prompt tokens processed | Cross-session recall | Response quality | Memory growth (bytes) | Compactions |"
    divider = "|---|---:|---:|---:|---:|---:|---:|"
    lines = [header, divider]
    for row in rows:
        lines.append(f"| {row.agent_name} | {row.agent_tokens_only} | {row.prompt_tokens_processed} | {row.recall_score:.3f} | {row.response_quality:.3f} | {row.memory_growth_bytes} | {row.compactions} |")
    return "\n".join(lines)

def main() -> None:
    root = Path(__file__).resolve().parents[2]
    config = load_config(root)
    for title, filename in (
        ("Standard", "conversations.json"),
        ("Long-context stress", "advanced_long_context.json"),
    ):
        conversations = load_conversations(root / "lab" / "raw-data" / filename)
        rows = []
        for name, agent_type in (("Baseline", BaselineAgent), ("Advanced", AdvancedAgent)):
            with tempfile.TemporaryDirectory() as state_dir:
                isolated = replace(config, state_dir=Path(state_dir), live_mode=False)
                agent = agent_type(isolated, force_offline=True)
                rows.append(run_agent_benchmark(name, agent, conversations, isolated))
        print(f"## {title}\n{format_rows(rows)}\n")

if __name__ == "__main__":
    main()
