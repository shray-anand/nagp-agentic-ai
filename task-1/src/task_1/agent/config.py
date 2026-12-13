"""Agent settings. Values come from environment variables (or a .env file) with safe defaults.

The approval policy lives here, in code, not in the system prompt:
- READ_ONLY_TOOLS run straight away.
- APPROVAL_REQUIRED_TOOLS pause until the guest approves or rejects.
- Any tool in neither list is treated as needing approval (fail safe).
"""

import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parents[3]
SEED_DATA_FILE = PROJECT_ROOT / "data" / "guests.json"
RUNTIME_DATA_FILE = PROJECT_ROOT / "data" / "runtime" / "guests.json"


def _csv(name: str, default: str) -> frozenset[str]:
    return frozenset(t.strip() for t in os.environ.get(name, default).split(",") if t.strip())


@dataclass(frozen=True)
class AgentConfig:
    model: str = field(default_factory=lambda: os.environ.get("OLLAMA_MODEL", "gemma4:e4b"))
    ollama_host: str | None = field(default_factory=lambda: os.environ.get("OLLAMA_HOST"))
    ollama_api_key: str | None = field(default_factory=lambda: os.environ.get("OLLAMA_API_KEY"))
    think: bool = field(default_factory=lambda: os.environ.get("OLLAMA_THINK", "false").lower() in {"1", "true", "yes"})
    max_steps: int = field(default_factory=lambda: int(os.environ.get("AGENT_MAX_STEPS", "5")))
    read_only_tools: frozenset[str] = field(default_factory=lambda: _csv("READ_ONLY_TOOLS", "get_my_booking"))
    approval_required_tools: frozenset[str] = field(
        default_factory=lambda: _csv("APPROVAL_REQUIRED_TOOLS", "check_in,check_out")
    )
    data_file: Path = field(default_factory=lambda: Path(os.environ.get("SUNRISE_DATA_FILE", RUNTIME_DATA_FILE)))

    def needs_approval(self, tool_name: str) -> bool:
        if tool_name in self.approval_required_tools:
            return True
        return tool_name not in self.read_only_tools


def prepare_data_file(path: Path, reset: bool = False) -> Path:
    """Copy the committed seed data to the working data file (when missing, or on reset).

    The agent writes check-in/checkout changes to this working copy, so the seed file in
    the repo stays untouched and a demo can be re-run from a clean state.
    """
    path = Path(path)
    if reset or not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(SEED_DATA_FILE, path)
    return path
