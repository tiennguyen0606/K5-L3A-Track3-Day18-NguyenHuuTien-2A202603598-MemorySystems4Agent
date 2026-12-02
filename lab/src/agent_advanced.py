from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable
from typing import Any
from agent_baseline import answer_from_facts
from config import LabConfig, load_config
from memory_store import CompactMemoryManager, UserProfileStore, estimate_tokens, extract_profile_updates_with_confidence
from model_provider import build_chat_model, message_text, input_tokens_from_usage

@dataclass
class AgentContext:
    user_id: str
    memory_path: str

class AdvancedAgent:
    def __init__(self, config: LabConfig | None = None, force_offline: bool = False) -> None:
        self.config = config or load_config()
        self.force_offline = force_offline
        self.profile_store = UserProfileStore(self.config.state_dir / "profiles")
        self.compact_memory = CompactMemoryManager(
            threshold_tokens=self.config.compact_threshold_tokens,
            keep_messages=self.config.compact_keep_messages,
        )
        self.thread_tokens: dict[str, int] = {}
        self.thread_prompt_tokens: dict[str, int] = {}
        self.langchain_agent = None
        self._chat_model = None
        self.decay_half_life_days: float | None = None
        self.decay_min_score = 0.1
        self.clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc)

    def reply(self, user_id: str, thread_id: str, message: str) -> dict[str, Any]:
        if self.config.live_mode and not self.force_offline:
            return self._reply_live(user_id, thread_id, message)
        return self._reply_offline(user_id, thread_id, message)

    def enable_decay(self, half_life_days: float, min_score: float = 0.1,
                     clock: Callable[[], datetime] | None = None) -> None:
        if half_life_days <= 0 or not 0 <= min_score <= 1:
            raise ValueError("Decay parameters are out of range")
        self.decay_half_life_days = half_life_days
        self.decay_min_score = min_score
        if clock is not None:
            self.clock = clock

    def token_usage(self, thread_id: str) -> int:
        return self.thread_tokens.get(thread_id, 0)

    def prompt_token_usage(self, thread_id: str) -> int:
        return self.thread_prompt_tokens.get(thread_id, 0)

    def memory_file_size(self, user_id: str) -> int:
        return self.profile_store.file_size(user_id)

    def compaction_count(self, thread_id: str) -> int:
        return self.compact_memory.compaction_count(thread_id)

    def _reply_offline(self, user_id: str, thread_id: str, message: str) -> dict[str, Any]:
        self._remember(user_id, message)
        self.compact_memory.append(thread_id, "user", message)
        prompt = self._estimate_prompt_context_tokens(user_id, thread_id)
        response = self._offline_response(user_id, thread_id, message)
        self.compact_memory.append(thread_id, "assistant", response)
        self.thread_tokens[thread_id] = self.token_usage(thread_id) + estimate_tokens(message) + estimate_tokens(response)
        self.thread_prompt_tokens[thread_id] = self.prompt_token_usage(thread_id) + prompt
        return {"response": response, "prompt_tokens": prompt, "mode": "offline"}

    def _estimate_prompt_context_tokens(self, user_id: str, thread_id: str) -> int:
        ctx = self.compact_memory.context(thread_id)
        return (estimate_tokens(self.profile_store.read_text(user_id))
                + estimate_tokens(ctx["summary"])
                + sum(estimate_tokens(m["content"]) for m in ctx["messages"]))

    def _offline_response(self, user_id: str, thread_id: str, message: str) -> str:
        facts = self._facts_for_recall(user_id)
        return answer_from_facts(message, facts)

    def _remember(self, user_id: str, message: str) -> None:
        candidates = extract_profile_updates_with_confidence(message)
        updates = {key: value for key, (value, score) in candidates.items()
                   if score >= self.config.confidence_threshold}
        if updates:
            self.profile_store.upsert_facts(user_id, updates)
            if self.decay_half_life_days is not None:
                self.profile_store.record_fact_observations(user_id, updates, self.clock())

    def _facts_for_recall(self, user_id: str) -> dict[str, str]:
        if self.decay_half_life_days is None:
            return self.profile_store.facts(user_id)
        return self.profile_store.active_facts(
            user_id, self.clock(), self.decay_half_life_days, self.decay_min_score
        )

    def _reply_live(self, user_id: str, thread_id: str, message: str) -> dict[str, Any]:
        self._remember(user_id, message)
        self.compact_memory.append(thread_id, "user", message)
        context = self.compact_memory.context(thread_id)
        facts = self._facts_for_recall(user_id)
        profile = "\n".join(f"{key}: {value}" for key, value in facts.items())
        system = ("Bạn là trợ lý tiếng Việt. Dùng hồ sơ đã xác nhận và tóm tắt để trả lời. "
                  "Nếu chưa biết, nói rõ là chưa biết.\nHồ sơ:\n" + profile
                  + "\nTóm tắt hội thoại cũ:\n" + str(context["summary"]))
        messages = [{"role": "system", "content": system}] + list(context["messages"])
        prompt_estimate = sum(estimate_tokens(item["content"]) for item in messages)
        if self._chat_model is None:
            self._chat_model = build_chat_model(self.config.model)
        output = self._chat_model.invoke(messages)
        response = message_text(output)
        self.compact_memory.append(thread_id, "assistant", response)
        prompt = input_tokens_from_usage([output]) or prompt_estimate
        self.thread_tokens[thread_id] = self.token_usage(thread_id) + estimate_tokens(message) + estimate_tokens(response)
        self.thread_prompt_tokens[thread_id] = self.prompt_token_usage(thread_id) + prompt
        return {"response": response, "prompt_tokens": prompt, "mode": "live"}
