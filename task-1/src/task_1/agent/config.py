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
    """Read a comma-separated list of tool names from an environment variable."""
    return frozenset(t.strip() for t in os.environ.get(name, default).split(",") if t.strip())


@dataclass(frozen=True)
class AgentConfig:
    """Agent settings and approval policy, from environment variables or .env."""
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
        """Return True if the tool must wait for approval. Tools in neither list do too."""
        if tool_name in self.approval_required_tools:
            return True
        return tool_name not in self.read_only_tools


def prepare_data_file(path: Path, reset: bool = False) -> Path:
    """Copy the seed data to the working data file the agent writes to, if missing or on reset."""
    path = Path(path)
    if reset or not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(SEED_DATA_FILE, path)
    return path
