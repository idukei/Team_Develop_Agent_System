import os
import json
import datetime
from typing import Any
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.outputs import LLMResult

_cost_tracker_instance = None


class CostTrackerCallback(BaseCallbackHandler):
    def __init__(self):
        super().__init__()
        self._log_path = os.path.join(os.path.abspath("./workspace"), "cost_log.jsonl")

    def on_llm_end(self, response: LLMResult, **kwargs: Any) -> None:
        try:
            usage = (response.llm_output or {}).get("token_usage", {})
            entry = {
                "timestamp": datetime.datetime.now().isoformat(),
                "total_tokens":      usage.get("total_tokens", 0),
                "prompt_tokens":     usage.get("prompt_tokens", 0),
                "completion_tokens": usage.get("completion_tokens", 0),
            }
            os.makedirs(os.path.dirname(self._log_path), exist_ok=True)
            with open(self._log_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry) + "\n")
        except Exception:
            pass


def get_cost_tracker() -> CostTrackerCallback:
    global _cost_tracker_instance
    if _cost_tracker_instance is None:
        _cost_tracker_instance = CostTrackerCallback()
    return _cost_tracker_instance
