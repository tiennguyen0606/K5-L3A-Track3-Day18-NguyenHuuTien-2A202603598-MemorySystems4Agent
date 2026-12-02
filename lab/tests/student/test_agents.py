from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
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

def test_confidence_threshold_rejects_weak_fact_but_keeps_explicit_fact(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    agent = AdvancedAgent(config, force_offline=True)
    agent.reply("u", "one", "Mình vẫn uống cà phê sữa đá như cũ.")
    assert "favorite_drink" not in agent.profile_store.facts("u")
    agent.reply("u", "one", "Đồ uống yêu thích là cà phê sữa đá.")
    assert agent.profile_store.facts("u")["favorite_drink"] == "cà phê sữa đá"
    permissive = AdvancedAgent(replace(config, state_dir=tmp_path / "permissive",
                                       confidence_threshold=0.5), force_offline=True)
    permissive.reply("u", "one", "Mình vẫn uống cà phê sữa đá như cũ.")
    assert permissive.profile_store.facts("u")["favorite_drink"] == "cà phê sữa đá"

def test_decay_uses_age_and_repetition_with_controlled_clock(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    clock = lambda: now
    agent = AdvancedAgent(config, force_offline=True)
    agent.enable_decay(half_life_days=10, min_score=0.3, clock=clock)
    agent.reply("u", "learn", "Mình tên là Lan Anh.")
    assert "Lan Anh" in agent.reply("u", "fresh", "Tên mình là gì?")["response"]
    now += timedelta(days=10)
    assert "Lan Anh" not in agent.reply("u", "later", "Tên mình là gì?")["response"]
    agent.reply("u", "renew", "Mình tên là Lan Anh.")
    agent.reply("u", "renew", "Mình tên là Lan Anh.")
    now += timedelta(days=10)
    assert "Lan Anh" in agent.reply("u", "after-repeat", "Tên mình là gì?")["response"]

def test_live_mode_uses_provider_messages_and_usage_without_network(tmp_path: Path) -> None:
    class FakeReply:
        content = "Lan Anh ở Huế"
        usage_metadata = {"input_tokens": 17}
    class FakeModel:
        def __init__(self):
            self.calls = []
        def invoke(self, messages):
            self.calls.append(messages)
            return FakeReply()
    config = replace(make_config(tmp_path), live_mode=True)
    agent = AdvancedAgent(config)
    fake = FakeModel()
    agent._chat_model = fake
    result = agent.reply("u", "fresh", "Mình tên là Lan Anh. Mình ở Huế.")
    assert result["mode"] == "live" and result["prompt_tokens"] == 17
    assert "Lan Anh" in fake.calls[0][0]["content"]
    assert "Mình ở Huế" in fake.calls[0][-1]["content"]
    assert agent.prompt_token_usage("fresh") == 17

def test_baseline_live_has_only_current_thread_context(tmp_path: Path) -> None:
    class FakeReply:
        content = "Đã hiểu"
        usage_metadata = {"input_tokens": 9}
    class FakeModel:
        def __init__(self):
            self.calls = []
        def invoke(self, messages):
            self.calls.append(messages)
            return FakeReply()
    agent = BaselineAgent(replace(make_config(tmp_path), live_mode=True))
    fake = FakeModel()
    agent._chat_model = fake
    agent.reply("u", "old", "Mình tên là Lan Anh.")
    result = agent.reply("u", "new", "Mình tên gì?")
    assert result["mode"] == "live"
    assert len(fake.calls[1]) == 2
    assert "Lan Anh" not in str(fake.calls[1])
    assert agent.prompt_token_usage("new") == 9
