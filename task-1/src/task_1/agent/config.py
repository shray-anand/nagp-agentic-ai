import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parents[3]
SEED_FILE = PROJECT_ROOT / "data" / "guests.json"
DATA_FILE = PROJECT_ROOT / "data" / "runtime" / "guests.json"


@dataclass
class AgentConfig:
    """Agent settings. approval_tools lists the tools that wait for the guest's approval."""

    model: str = os.getenv("OLLAMA_MODEL", "llama3.2:3b")
    max_steps: int = int(os.getenv("AGENT_MAX_STEPS", "5"))
    approval_tools: tuple[str, ...] = ("check_in", "check_out")


def reset_data(force: bool = False) -> None:
    """Copy the seed guests to the working data file if it is missing, or always when force is set."""
    if force or not DATA_FILE.exists():
        DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(SEED_FILE, DATA_FILE)
