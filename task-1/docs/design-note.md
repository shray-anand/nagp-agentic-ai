# Design note: Sunrise Hostel concierge

**Why this is an agent and not a chatbot.** A chatbot maps one message to one reply. Here the
model is given goals and tools and chooses the next step itself: whether to look up the booking,
which action to propose, what arguments to use (turning "tomorrow at 7 am" into a timestamp),
and when it has enough to answer. It sees each tool result and acts on it. When a checkout is
refused by the booking rules, it explains why instead of carrying on. The model's text is never
the end of the story: real state changes happen only through tools.

**Where the loop runs.** The loop runs in the client, in `ConciergeAgent._loop`
(`agent/chat_bot.py`), not in the model and not in the MCP server. Each turn: send the history
and the MCP tool list to the model. If it asks for tools, run them over MCP, add the results to
the history and ask the model again. Stop when it answers without a tool call. `AGENT_MAX_STEPS`
caps the tool iterations per guest request. When the model asks for another tool after the cap,
the loop stops and tells the guest it gave up, rather than spinning. The message history is kept
for the whole session as short-term memory.

**How approval is enforced in code.** `AgentConfig` lists the read-only tools and the
approval-required tools. Anything in neither list is treated as needing approval, so a newly
added tool is gated by default. When the model calls a gated tool, the client never runs it
directly. It first calls the tool with `sunrise/dry_run = true` in the MCP request metadata.
The server checks the booking rules (for example, no checkout before arrival) and returns a
"Proposed action" without saving anything. The agent then **returns from the loop** with a
`PendingAction`, and the UI disables the chat box and shows Approve and Reject. Only
`decide(approved=True)` makes the real call; a rejection sends "nothing was changed" back to
the model. The system prompt even tells the model *not* to ask for confirmation, because asking
is the code's job. Changing the config changes the behaviour, which a test demonstrates.

**Context, not prompts, decides who the guest is.** The app sends the guest id and room as MCP
request `_meta` (`GuestContext`) on every call. No tool takes a guest id, so the model cannot
supply one, and anything the guest types cannot change it. When the guest asks for room 204,
the model passes `room="204"`, and the server compares it with the session's room and refuses.
