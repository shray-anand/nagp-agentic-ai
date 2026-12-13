# Design note: Sunrise Hostel concierge

![Request flow: app, agent loop and MCP server](flow.svg)

**Why an agent, not a chatbot.** A chatbot maps one message to one reply. This agent is given
tools and decides its own next step: whether to look up the booking, which action to propose,
what arguments to use (turning "tomorrow at 7 am" into a timestamp) and when it has enough to
answer. It reacts to tool results, for example explaining why a checkout was refused, and the
booking only ever changes through tools.

**Where the loop runs.** In the MCP client, in `ConciergeAgent._loop` (`agent/chat_bot.py`).
The loop sends the chat history and the MCP tool list to the model, runs any tools it asks for,
adds the results and asks again, until the model answers without a tool call. `AGENT_MAX_STEPS`
caps tool iterations per request; beyond it the loop stops and says so. The history is kept for
the session as short-term memory.

**How approval is enforced in code.** `AgentConfig` lists read-only tools and approval tools,
and a tool in neither list needs approval. The client never runs an approval tool directly: it
first calls it with `sunrise/dry_run` in the request metadata, so the server checks the booking
rules and returns a "Proposed action" without saving. The loop then returns a `PendingAction`,
the UI shows Approve and Reject, and only `decide(approved=True)` makes the real call. The
system prompt tells the model *not* to ask for confirmation, because that is the code's job.

**Context decides who the guest is.** The app sends the guest id and room as MCP request
metadata on every call. No tool takes a guest id, so neither the model nor the guest can change
it. Asking for room 204 makes the model pass `room="204"`, and the server refuses it.
