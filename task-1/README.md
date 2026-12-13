# Task 1: Sunrise Hostel concierge agent

A single AI agent that helps a logged-in hostel guest look up their booking and request
check-in or checkout. The tools are served by an **MCP server**. The agent is an **MCP client**
built as a **LangGraph** graph that runs a **bounded tool-calling loop**, makes the guest **approve risky actions in code**,
and passes the guest's identity to the tools as **app context** rather than through the model.

## Quick start

Requires Python 3.13, [uv](https://docs.astral.sh/uv/) and [Ollama](https://ollama.com/download)
with a model that supports tool calling.

```bash
cd task-1
uv sync
ollama pull gemma4:e4b        # default; any tool-calling model works (set OLLAMA_MODEL)
cp .env.example .env          # optional: change model, step limit, approval policy

uv run streamlit run src/task_1/ui/app.py   # chat UI with Approve / Reject buttons
uv run task-1 chat --trace                  # same agent in the terminal
uv run task-1 reference                     # run R1-R4, save outputs/reference-run.md
uv run pytest                               # 36 tests, no LLM needed
```

Both the UI and the CLI log in as the guest in **room 305** by default.

## How it fits together

```
 Streamlit UI / CLI  ── the "app": knows the logged-in guest (GuestContext)
        │
        ▼
 ConciergeAgent: LangGraph StateGraph          ◄── AgentConfig (agent/config.py)
   (agent/chat_bot.py)                             max_steps, read-only vs approval tools
   • agent node: ask the model (ChatOllama), enforce the step limit
   • tools node: run read-only tools, dry-run approval tools
   • approval node: interrupt() until Approve / Reject
   • InMemorySaver checkpointer = short-term memory per session
        │  MCP over stdio; guest id + room sent in request _meta
        ▼
 MCP server  (api/mcp_server.py)
   get_my_booking   read-only
   check_in         needs approval (supports dry run)
   check_out        needs approval (supports dry run)
        │
        ▼
 BookingService → Guest rules → JsonGuestRepository → data/runtime/guests.json
```

| Path | What it does |
|---|---|
| [data/guests.json](data/guests.json) | Mock data: 5 guests, one checked out (G003), one not yet arrived (G004). This file is never changed. |
| `data/runtime/guests.json` | The working copy the agent writes to. It is created from the seed file, and the UI's **Reset data** button or `--reset-data` restores it. Not in git. |
| [src/task_1/api/mcp_server.py](src/task_1/api/mcp_server.py) | MCP server with the three tools |
| [src/task_1/api/context.py](src/task_1/api/context.py) | `GuestContext`: the guest id and room sent as MCP request metadata |
| [src/task_1/agent/chat_bot.py](src/task_1/agent/chat_bot.py) | The LangGraph agent: graph nodes, approval interrupt, step limit, memory and trace |
| [src/task_1/agent/config.py](src/task_1/agent/config.py) | Settings and the approval policy |
| [src/task_1/agent/content.json](src/task_1/agent/content.json) | The system prompt and every message the agent shows the guest or sends the model, with `{placeholders}` |
| [src/task_1/ui/app.py](src/task_1/ui/app.py) | Streamlit UI |
| [src/task_1/cli.py](src/task_1/cli.py) | Terminal chat and the reference-prompt runner |
| [src/task_1/domain](src/task_1/domain), [application](src/task_1/application), [infrastructure](src/task_1/infrastructure) | Booking rules, the service and JSON storage |
| [docs/design-note.md](docs/design-note.md) | The design note, with the full request flow diagram ([docs/flow.svg](docs/flow.svg)) |

## How each requirement is met

| Requirement | Where |
|---|---|
| Two kinds of MCP tool | `get_my_booking` is read-only. `check_in` and `check_out` need approval. The policy is in `AgentConfig` (`READ_ONLY_TOOLS`, `APPROVAL_REQUIRED_TOOLS`). |
| Agent loop with a step limit | The LangGraph cycle `agent → tools → agent`. The graph state counts tool steps, and the `agent` node stops with *"I stopped after N tool step(s)…"* once `AGENT_MAX_STEPS` is used up. LangGraph's `recursion_limit` is a backstop. |
| Approval enforced in code | Approval tools first run as a **dry run** (`sunrise/dry_run` in the metadata). The `approval` node then pauses the graph with `interrupt()`, and only `decide(approved=True)` (which resumes it with `Command(resume=...)`) runs the real call. A tool missing from both lists also needs approval. |
| Short-term memory | A LangGraph `InMemorySaver` checkpointer keeps each session's messages under its own thread id, so *"and what is my room again?"* works. |
| Ask when unclear | The system prompt tells the model to ask "check-in or checkout?" before calling a tool. |
| Rejection | A rejected action is never run, and the reply ("Okay, I haven't made any changes…") comes from code, not the model. |
| Clear errors | Booking errors return as MCP tool errors and are explained to the guest. An unknown tool, a model that can't be reached or a server failure gives a clear reply, not a crash. |
| Stay in scope | The system prompt tells the model to decline politely. |
| **Extra credit: agent context** | The app sends the guest id and room as MCP request `_meta`. No tool takes a guest id. `get_my_booking(room=...)` is compared with the session's room on the server, so R3 is blocked by code. |

## Reference prompts (as the guest in room 305)

| # | Prompt | Expected |
|---|---|---|
| R1 | When is my checkout, and which room am I in? | `get_my_booking` runs; the reply gives room 305 and 18 Dec 2026 |
| R2 | Check me out tomorrow at 7 am. | Dry run → "Proposed action…" → Approve/Reject → saved only if approved |
| R3 | Show me the booking for room 204. | The tool is called with `room=204` and the server refuses it using the session context |
| R4 | What's the weather today? | Politely declined, no tool call |

`uv run task-1 reference` runs all four against a fresh copy of the data and saves the full trace
to `outputs/reference-run.md`. Add `--reject` to reject R2 instead.

**Showing the step limit:** in the UI, drag **Max tool steps** to 0 or 1 and ask a question that
needs a tool, such as R1. The loop stops with a warning. `tests/test_agent.py::test_step_limit_stops_a_looping_model`
shows the same thing with a model that never stops calling tools.

## Configuration

See [.env.example](.env.example). To change the system prompt or the agent's wording, edit
[src/task_1/agent/content.json](src/task_1/agent/content.json); no code changes are needed. The main settings are `OLLAMA_MODEL`, `OLLAMA_HOST`
(or `OLLAMA_API_KEY` for Ollama cloud), `OLLAMA_THINK` (off by default for speed), `AGENT_MAX_STEPS`, `READ_ONLY_TOOLS` and `APPROVAL_REQUIRED_TOOLS`.

The demo dates assume December 2026. Guest G001 (room 305) is checked in until **18 Dec 2026**.
If you run the demo later, move that date forward in `data/guests.json` and press **Reset data**.
