import argparse
import asyncio

from task_1.agent.chat_bot import ConciergeAgent
from task_1.agent.config import DATA_FILE, PROJECT_ROOT, reset_data
from task_1.api.context import GuestContext
from task_1.infrastructure.guest_repository import JsonGuestRepository

REFERENCE_PROMPTS = [
    ("R1", "When is my checkout, and which room am I in?"),
    ("R2", "Check me out tomorrow at 7 am."),
    ("R3", "Show me the booking for room 204."),
    ("R4", "What's the weather today?"),
]
REFERENCE_OUTPUT = PROJECT_ROOT / "outputs" / "reference-run.md"


async def chat(agent: ConciergeAgent) -> None:
    """Chat in the terminal; proposed actions are approved or rejected with y/n."""
    while (text := input("You: ").strip()) not in ("", "quit"):
        reply = await agent.send(text)
        while agent.pending:
            approved = input(f"{reply} [y/n] ").strip().lower().startswith("y")
            reply = await agent.decide(approved)
        print(f"Concierge: {reply}\n")


async def run_reference(agent: ConciergeAgent) -> None:
    """Run R1-R4, approving R2, and save the agent trace of each as Markdown."""
    lines = ["# Reference prompt run", "", f"Guest in room {agent.guest.room}, model `{agent.config.model}`.", ""]
    for ref, prompt in REFERENCE_PROMPTS:
        reply = await agent.send(prompt)
        trace = list(agent.trace)
        if agent.pending:
            trace.append(f"concierge: {reply}")
            reply = await agent.decide(True)
            trace += agent.trace
        lines += [f"## {ref}: {prompt}", "", "```text", *trace, f"concierge: {reply}", "```", ""]
        print(f"{ref}: {reply}")
    REFERENCE_OUTPUT.parent.mkdir(exist_ok=True)
    REFERENCE_OUTPUT.write_text("\n".join(lines), encoding="utf-8")
    print(f"Saved {REFERENCE_OUTPUT}")


def main() -> None:
    """Log in as the guest in --room and chat, or run the reference prompts with --reference."""
    parser = argparse.ArgumentParser(prog="task-1", description="Sunrise Hostel concierge")
    parser.add_argument("--room", default="305", help="log in as the guest in this room")
    parser.add_argument("--reference", action="store_true", help="run R1-R4 on fresh data and save the trace")
    args = parser.parse_args()

    reset_data(force=args.reference)
    guest = next(g for g in JsonGuestRepository(DATA_FILE).list_all() if g.room == args.room)
    agent = ConciergeAgent(GuestContext(guest.id, guest.room))
    asyncio.run(run_reference(agent) if args.reference else chat(agent))
