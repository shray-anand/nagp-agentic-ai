"""Streamlit chat UI for the Sunrise Hostel concierge.

Run with:  uv run streamlit run src/task_1/ui/app.py

The sidebar stands in for the app's login: the selected guest's id and room become the
GuestContext sent with every tool call. The chat box is disabled while an action waits for
approval, so the only way forward is the Approve / Reject buttons.
"""

import asyncio
import dataclasses

import streamlit as st

from task_1.agent.chat_bot import AgentTurn, ConciergeAgent
from task_1.agent.config import AgentConfig, prepare_data_file
from task_1.api.context import GuestContext
from task_1.cli import REFERENCE_PROMPTS
from task_1.infrastructure.guest_repository import JsonGuestRepository

st.set_page_config(page_title="Sunrise Hostel Concierge", page_icon="🌅")

config = AgentConfig()
prepare_data_file(config.data_file)
repo = JsonGuestRepository(config.data_file)
state = st.session_state


def reset_chat(guest_id: str) -> None:
    guest = repo.get_by_id(guest_id)
    state.guest_id = guest_id
    state.agent = ConciergeAgent(GuestContext(guest.id, guest.room), config)
    state.history = []
    state.queued = None


def record(turn: AgentTurn) -> None:
    state.history.append({"role": "assistant", "text": turn.reply, "status": turn.status,
                          "trace": "\n".join(str(e) for e in turn.trace[1:])})


# --- sidebar: the app's session -------------------------------------------------------------
with st.sidebar:
    st.header("App session")
    guests = repo.list_all()
    labels = {g.id: f"{g.name} · room {g.room} · {g.status.value}" for g in guests}
    ids = list(labels)
    default = next((i for i, g in enumerate(guests) if g.room == "305"), 0)
    guest_id = st.selectbox("Logged-in guest", ids, index=default, format_func=labels.get)
    if state.get("guest_id") != guest_id:
        reset_chat(guest_id)

    max_steps = st.slider("Max tool steps per request", 0, 10, config.max_steps,
                          help="Lower this to see the step limit stop the loop.")
    show_trace = st.toggle("Show agent trace", value=True)

    st.subheader("Reference prompts")
    for ref, prompt, _ in REFERENCE_PROMPTS:
        if st.button(f"{ref}: {prompt}", use_container_width=True, disabled=state.agent.pending is not None):
            state.queued = prompt

    st.subheader("Demo controls")
    c1, c2 = st.columns(2)
    if c1.button("New chat", use_container_width=True):
        reset_chat(guest_id)
        st.rerun()
    if c2.button("Reset data", use_container_width=True, help="Restore guests from data/guests.json"):
        prepare_data_file(config.data_file, reset=True)
        reset_chat(guest_id)
        st.rerun()
    st.caption(
        f"Model: `{config.model}`  \n"
        f"Needs approval: `{', '.join(sorted(config.approval_required_tools))}`  \n"
        f"Read-only: `{', '.join(sorted(config.read_only_tools))}`"
    )

agent: ConciergeAgent = state.agent
agent.config = dataclasses.replace(agent.config, max_steps=max_steps)
guest = repo.get_by_id(guest_id)

# --- chat -------------------------------------------------------------------------------------
st.title("🌅 Sunrise Hostel concierge")
st.caption(f"Logged in as **{guest.name}**, room **{guest.room}**. "
           "The app passes your guest id and room to the tools, so you never need to type them.")

for item in state.history:
    with st.chat_message(item["role"]):
        if item.get("status") == "step_limit":
            st.warning(item["text"])
        elif item.get("status") == "error":
            st.error(item["text"])
        else:
            st.markdown(item["text"])
        if show_trace and item.get("trace"):
            with st.expander("Agent trace"):
                st.code(item["trace"], language="text")

if agent.pending:
    with st.container(border=True):
        st.markdown(f"**Approval needed: `{agent.pending.tool}`**")
        st.write(agent.pending.preview)
        a, r = st.columns(2)
        approve = a.button("✅ Approve", type="primary", use_container_width=True)
        reject = r.button("❌ Reject", use_container_width=True)
        if approve or reject:
            state.history.append({"role": "user", "text": "*Approved*" if approve else "*Rejected*"})
            with st.spinner("Working…"):
                record(asyncio.run(agent.decide(approved=approve)))
            st.rerun()

typed = st.chat_input("Ask about your booking…", disabled=agent.pending is not None)
prompt = typed or state.pop("queued", None)
if prompt:
    state.history.append({"role": "user", "text": prompt})
    with st.spinner("Thinking…"):
        record(asyncio.run(agent.send(prompt)))
    st.rerun()
