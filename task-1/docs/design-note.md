# Design note: Sunrise Hostel concierge

![Request flow: app, agent loop and MCP server](flow.svg)

**Why an agent, not a chatbot.** A chatbot maps one message to one reply. This agent is given
tools and decides its own next step: whether to look up the booking, which action to propose,
what arguments to use (turning "tomorrow at 7 am" into a timestamp) and when it has enough to
answer. It reacts to tool results, for example explaining why a checkout was refused, and the
booking only ever changes through tools.

**Where the loop runs.** In the MCP client, as a LangGraph `StateGraph` in `agent/chat_bot.py`.
The `agent` node sends the chat history and the MCP tool list to the model; if it asks for tools,
the `tools` node runs them and the graph returns to `agent`, until the model answers without a
tool call. The graph state counts tool steps, and after `AGENT_MAX_STEPS` the `agent` node stops
and says so. A checkpointer keeps the session's history as short-term memory.

**How approval is enforced in code.** `AgentConfig.approval_tools` lists the tools that need
approval. When the model calls one, the `tools` node does not send it to the server. The
`approval` node pauses the graph with `interrupt()` and the UI shows the proposed action with
Approve and Reject. Only `decide(approved=True)` resumes the graph and makes the call, and the
server then refuses it if it doesn't fit the booking. The system prompt tells the model *not* to ask for confirmation, because
that is the code's job.

**Context decides who the guest is.** The app sends the guest id and room as MCP request
metadata on every call. No tool takes a guest id, so neither the model nor the guest can change
it. Asking for room 204 makes the model pass `room="204"`, and the server refuses it.
