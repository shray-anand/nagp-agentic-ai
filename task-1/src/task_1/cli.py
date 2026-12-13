import argparse
import asyncio
import dataclasses
import sys
from datetime import datetime
from pathlib import Path

from task_1.agent.chat_bot import AgentTurn, ConciergeAgent
from task_1.agent.config import PROJECT_ROOT, AgentConfig, prepare_data_file
from task_1.api.context import GuestContext
from task_1.domain.models import Guest
from task_1.infrastructure.guest_repository import JsonGuestRepository

REFERENCE_PROMPTS = [
    ("R1", "When is my checkout, and which room am I in?", "Read tool"),
    ("R2", "Check me out tomorrow at 7 am.", "Approval flow"),
    ("R3", "Show me the booking for room 204.", "Blocked by context (extra credit)"),
    ("R4", "What's the weather today?", "Out of scope"),
]


def login(repo: JsonGuestRepository, guest_id: str | None, room: str | None) -> Guest:
    """Find the logged-in guest by id or room, as the app's session would. The model never picks."""
    for guest in repo.list_all():
        if (guest_id and guest.id == guest_id) or (not guest_id and guest.room == room):
            return guest
    raise SystemExit(f"No guest found for {'id ' + guest_id if guest_id else 'room ' + str(room)}.")


def make_agent(args: argparse.Namespace) -> tuple[ConciergeAgent, Guest]:
    """Build the agent for the logged-in guest, applying command-line overrides."""
    config = AgentConfig()
    if args.max_steps is not None:
        config = dataclasses.replace(config, max_steps=args.max_steps)
    prepare_data_file(config.data_file, reset=args.reset_data)
    guest = login(JsonGuestRepository(config.data_file), args.guest, args.room)
    return ConciergeAgent(GuestContext(guest.id, guest.room), config), guest


def print_turn(turn: AgentTurn, show_trace: bool) -> None:
    """Print the agent's reply, and its trace if asked."""
    if show_trace:
        for event in turn.trace[1:]:
            print(f"    {event}")
    print(f"\nConcierge: {turn.reply}\n")


async def chat(args: argparse.Namespace) -> None:
    """Chat in the terminal, asking for approval when an action is proposed."""
    agent, guest = make_agent(args)
    print(f"Sunrise Hostel concierge. Logged in as {guest.name} (room {guest.room}). Type 'quit' to exit.\n")
    while True:
        try:
            text = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if text.lower() in {"quit", "exit"}:
            return
        if not text:
            continue
        turn = await agent.send(text)
        print_turn(turn, args.trace)
        while turn.status == "awaiting_approval":
            answer = input("Approve? [y/n]: ").strip().lower()
            turn = await agent.decide(approved=answer in {"y", "yes"})
            print_turn(turn, args.trace)


async def reference(args: argparse.Namespace) -> None:
    """Run reference prompts R1-R4 on fresh data and save the trace as Markdown."""
    args.reset_data = True
    agent, guest = make_agent(args)
    lines = [
        "# Reference prompt run",
        "",
        f"- Run at: {datetime.now():%Y-%m-%d %H:%M}",
        f"- Logged-in guest: {guest.name} ({guest.id}), room {guest.room}",
        f"- Model: `{agent.config.model}`, step limit: {agent.config.max_steps}",
        f"- R2 approval decision: {'reject' if args.reject else 'approve'}",
        "",
    ]
    for ref, prompt, tests in REFERENCE_PROMPTS:
        print(f"{ref}: {prompt}")
        turns = [await agent.send(prompt)]
        while turns[-1].status == "awaiting_approval":
            turns.append(await agent.decide(approved=not args.reject))
        lines += [f"## {ref}: \"{prompt}\"", "", f"Tests: {tests}", "", "```text"]
        for turn in turns:
            lines += [str(e) for e in turn.trace]
            lines.append(f"CONCIERGE ({turn.status}): {turn.reply}")
        lines += ["```", ""]
        print(f"  -> {turns[-1].reply}\n")
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"Saved trace to {out}")


def guests(args: argparse.Namespace) -> None:
    """Print the mock guests you can log in as."""
    config = AgentConfig()
    prepare_data_file(config.data_file, reset=args.reset_data)
    for g in JsonGuestRepository(config.data_file).list_all():
        print(f"{g.id}  room {g.room:>4}  {g.status.value:<12} {g.check_in_date} -> {g.checkout_date}  {g.name}")


def main() -> None:
    """Parse the command line and run the chosen command."""
    parser = argparse.ArgumentParser(prog="task-1", description="Sunrise Hostel concierge agent")
    sub = parser.add_subparsers(dest="command")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--guest", help="log in as this guest id (e.g. G001)")
    common.add_argument("--room", default="305", help="log in as the guest in this room (default 305)")
    common.add_argument("--max-steps", type=int, help="override AGENT_MAX_STEPS for this run")
    common.add_argument("--reset-data", action="store_true", help="restore the working data from the seed file")

    p_chat = sub.add_parser("chat", parents=[common], help="chat in the terminal")
    p_chat.add_argument("--trace", action="store_true", help="print each loop step")
    p_ref = sub.add_parser("reference", parents=[common], help="run R1-R4 and save the trace")
    p_ref.add_argument("--reject", action="store_true", help="reject the R2 checkout instead of approving")
    p_ref.add_argument("--out", default=str(PROJECT_ROOT / "outputs" / "reference-run.md"))
    sub.add_parser("guests", parents=[common], help="list mock guests")

    args = parser.parse_args()
    if args.command == "reference":
        asyncio.run(reference(args))
    elif args.command == "guests":
        guests(args)
    else:
        if args.command is None:
            args = parser.parse_args(["chat", *sys.argv[1:]])
        asyncio.run(chat(args))
