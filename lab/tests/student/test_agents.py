from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from agent_advanced import AdvancedAgent
from agent_baseline import BaselineAgent
from config import load_config
from memory_store import UserProfileStore

def make_config(tmp_path: Path):
    config = load_config(Path(__file__).resolve().parents[3])
    return replace(config, state_dir=tmp_path / "state", compact_threshold_tokens=80, compact_keep_messages=2, live_mode=False)

def test_user_markdown_read_write_edit(tmp_path: Path) -> None:
    store = UserProfileStore(tmp_path / "profiles")
    path = store.write_text("person", "Huế và Huế")
    assert path.is_file()
    assert store.read_text("person") == "Huế và Huế"
    assert store.edit_text("person", "Huế", "Đà Nẵng")
    assert store.read_text("person") == "Đà Nẵng và Huế"
    assert not store.edit_text("person", "không có", "x")
    assert store.read_text("other") == ""

def test_compact_trigger(tmp_path: Path) -> None:
    agent = AdvancedAgent(make_config(tmp_path), force_offline=True)
    agent.reply("u", "long", "Mình tên là Ngọc An.")
    for _ in range(8):
        agent.reply("u", "long", "Một đoạn văn dài về hệ thống và ngữ cảnh. " * 12)
    context = agent.compact_memory.context("long")
    assert context["compactions"] > 0
    assert "Ngọc An" in context["summary"]
    assert len(context["messages"]) <= 2

def test_cross_session_recall(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    baseline = BaselineAgent(config, force_offline=True)
    advanced = AdvancedAgent(config, force_offline=True)
    for agent in (baseline, advanced):
        agent.reply("u", "learn", "Mình tên là Lan Anh. Mình ở Huế.")
    forgotten = baseline.reply("u", "fresh", "Tên mình và nơi ở của mình là gì?")["response"]
    remembered = AdvancedAgent(config, force_offline=True).reply("u", "fresh", "Tên mình và nơi ở của mình là gì?")["response"]
    assert "Lan Anh" not in forgotten
    assert "Lan Anh" in remembered and "Huế" in remembered

def test_compact_reduces_prompt_load_on_long_thread(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    baseline = BaselineAgent(config, force_offline=True)
    advanced = AdvancedAgent(config, force_offline=True)
    for index in range(25):
        message = ("Bối cảnh kỹ thuật dài cho một hệ thống phần mềm. " * 10) + str(index)
        baseline.reply("u", "long", message)
        advanced.reply("u", "long", message)
    assert advanced.compaction_count("long") > 0
    assert advanced.prompt_token_usage("long") < baseline.prompt_token_usage("long")

def test_correction_keeps_current_facts_after_restart(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    agent = AdvancedAgent(config, force_offline=True)
    agent.reply("u", "learn", "Mình đang ở Đà Nẵng. Mình làm backend engineer.")
    agent.reply("u", "learn", "Giờ mình đang ở Huế chứ không còn ở Đà Nẵng.")
    agent.reply("u", "learn", "Mình không còn làm backend engineer nữa, giờ chuyển sang MLOps engineer.")
    agent.reply("u", "learn", "Hà Nội chỉ là nơi đi họp. Product manager chỉ là câu đùa.")
    answer = AdvancedAgent(config, force_offline=True).reply(
        "u", "fresh", "Hiện tại mình ở đâu và làm nghề gì?"
    )["response"]
    assert "Huế" in answer and "MLOps engineer" in answer
    assert all(old not in answer for old in ("Đà Nẵng", "backend engineer", "Hà Nội", "Product manager"))
