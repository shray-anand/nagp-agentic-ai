# Task 1: Sunrise Hostel concierge agent

An AI agent that helps a logged-in hostel guest look up their booking and check in or out.
The tools run on an **MCP server**. The agent is a **LangGraph** graph that connects to them as an
**MCP client**, limits tool steps per request, and asks the guest to **approve** any change.

**Demo video:** [Google Drive](https://drive.google.com/drive/folders/1drZz4Ii1gTLgDQckJc1EMZnqfVjE0ZAn?usp=sharing)

## Run it

Needs Python 3.13, [uv](https://docs.astral.sh/uv/) and [Ollama](https://ollama.com/download).

```bash
cd task-1
uv sync
ollama pull llama3.2:3b

uv run streamlit run src/task_1/ui/app.py   # chat UI
uv run task-1                               # chat in the terminal (guest in room 305)
uv run task-1 --reference                   # run R1-R4, save outputs/reference-run.md
uv run pytest
```

Settings are in [.env.example](.env.example) (model and step limit). The system prompt and the
agent's messages are in [content.json](src/task_1/agent/content.json).

## How it works

![Request flow](docs/flow.svg)

| File | What it does |
|---|---|
| [data/guests.json](data/guests.json) | Mock guests. The app works on a copy in `data/runtime/`; **Reset data** restores it. |
| [api/mcp_server.py](src/task_1/api/mcp_server.py) | MCP server: `get_my_booking` (read-only), `check_in` and `check_out` (need approval) |
| [api/context.py](src/task_1/api/context.py) | The guest id and room the app sends with every tool call |
| [agent/chat_bot.py](src/task_1/agent/chat_bot.py) | The LangGraph agent |
| [agent/config.py](src/task_1/agent/config.py) | Model, step limit and which tools need approval |
| [ui/app.py](src/task_1/ui/app.py), [cli.py](src/task_1/cli.py) | Streamlit UI and terminal chat |
| [domain/](src/task_1/domain), [application/](src/task_1/application), [infrastructure/](src/task_1/infrastructure) | Booking rules and JSON storage |
| [docs/design-note.md](docs/design-note.md) | Design note |

| Requirement | How |
|---|---|
| Two kinds of MCP tool | `get_my_booking` is read-only; `AgentConfig.approval_tools` lists `check_in` and `check_out`. |
| Loop with a step limit | The graph loops `agent → tools → agent`. After `max_steps` tool steps the `agent` node stops with a clear message. |
| Approval in code | An approval tool first runs as a dry run, then the `approval` node pauses the graph with `interrupt()`. Only Approve resumes it and makes the real call. Reject gives a fixed reply. |
| Short-term memory | A LangGraph checkpointer keeps the chat for the session. |
| Ask when unclear, stay in scope | The system prompt. |
| Clear errors | Booking and access errors come back from the server as tool errors and are explained to the guest. |
| Extra credit: context | The guest id and room are sent as MCP request metadata, never by the model. Asking for room 204 is refused by the server (R3). |

## Reference prompts and demo

`uv run task-1 --reference` runs R1-R4 as the guest in room 305 on fresh data, approves R2 and
saves the trace to [outputs/reference-run.md](outputs/reference-run.md).

In the UI, the sidebar has a button for each of R1-R4. For the demo, press **Reset data** first. To show the step limit, set the slider to 0 and ask R1.

The demo dates assume December 2026: room 305 is checked in until 18 Dec 2026. Later than that,
move the date in `data/guests.json` and press **Reset data**.
