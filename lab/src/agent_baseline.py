from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from config import LabConfig, load_config
from memory_store import estimate_tokens, extract_profile_updates
from model_provider import build_chat_model, input_tokens_from_usage, message_text

@dataclass
class SessionState:
    messages: list[dict[str, str]] = field(default_factory=list)
    token_usage: int = 0
    prompt_tokens_processed: int = 0

class BaselineAgent:
    def __init__(self, config: LabConfig | None = None, force_offline: bool = False) -> None:
        self.config = config or load_config()
        self.force_offline = force_offline
        self.sessions: dict[str, SessionState] = {}
        self.langchain_agent = None
        self._chat_model = None

    def reply(self, user_id: str, thread_id: str, message: str) -> dict[str, Any]:
        if self.config.live_mode and not self.force_offline:
            return self._reply_live(thread_id, message)
        return self._reply_offline(thread_id, message)

    def token_usage(self, thread_id: str) -> int:
        return self.sessions.get(thread_id, SessionState()).token_usage

    def prompt_token_usage(self, thread_id: str) -> int:
        return self.sessions.get(thread_id, SessionState()).prompt_tokens_processed

    def compaction_count(self, thread_id: str) -> int:
        return 0

    def memory_file_size(self, user_id: str) -> int:
        return 0

    def _reply_offline(self, thread_id: str, message: str) -> dict[str, Any]:
        state = self.sessions.setdefault(thread_id, SessionState())
        state.messages.append({"role": "user", "content": message})
        prompt = sum(estimate_tokens(item["content"]) for item in state.messages)
        facts: dict[str, str] = {}
        for item in state.messages:
            if item["role"] == "user":
                facts.update(extract_profile_updates(item["content"]))
        response = answer_from_facts(message, facts)
        state.messages.append({"role": "assistant", "content": response})
        state.token_usage += estimate_tokens(message) + estimate_tokens(response)
        state.prompt_tokens_processed += prompt
        return {"response": response, "prompt_tokens": prompt, "mode": "offline"}

    def _reply_live(self, thread_id: str, message: str) -> dict[str, Any]:
        state = self.sessions.setdefault(thread_id, SessionState())
        state.messages.append({"role": "user", "content": message})
        prompt_estimate = sum(estimate_tokens(item["content"]) for item in state.messages)
        if self._chat_model is None:
            self._chat_model = build_chat_model(self.config.model)
        output = self._chat_model.invoke(
            [{"role": "system", "content": "Bạn là trợ lý tiếng Việt. Chỉ dùng lịch sử thread hiện tại."}]
            + state.messages
        )
        response = message_text(output)
        state.messages.append({"role": "assistant", "content": response})
        prompt = input_tokens_from_usage([output]) or prompt_estimate
        state.token_usage += estimate_tokens(message) + estimate_tokens(response)
        state.prompt_tokens_processed += prompt
        return {"response": response, "prompt_tokens": prompt, "mode": "live"}

def answer_from_facts(question: str, facts: dict[str, str]) -> str:
    q = question.casefold()
    if "?" not in question and not any(x in q for x in ("nhắc lại", "tóm tắt", "bạn biết", "style trả lời mình thích", "đồ uống yêu thích của mình")):
        return "Mình đã ghi nhận."
    keys = []
    for key, words in {
        "name": ("tên", "bạn biết", "tóm tắt"),
        "location": ("ở đâu", "nơi ở", "nơi mình đang sống", "đang sống", "ở huế", "ở đà nẵng", "hiện đang ở"),
        "profession": ("nghề", "làm gì", "là ai", "tóm tắt"),
        "response_style": ("style", "kiểu trả lời", "trả lời mình thích"),
        "interests": ("mối quan tâm", "kỹ thuật chính", "tóm tắt"),
        "favorite_drink": ("đồ uống",),
        "favorite_food": ("món ăn",),
        "pet": ("nuôi con gì", "nuôi con",),
    }.items():
        if any(word in q for word in words) and key in facts:
            keys.append(key)
    if not keys and "nhắc lại" in q:
        keys = list(facts)
    return "; ".join(facts[key] for key in keys) if keys else "Mình chưa có thông tin chắc chắn."
