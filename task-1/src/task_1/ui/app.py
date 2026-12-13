import asyncio

import streamlit as st

from task_1.agent.chat_bot import ConciergeAgent
from task_1.agent.config import DATA_FILE, reset_data
from task_1.api.context import GuestContext
from task_1.infrastructure.guest_repository import JsonGuestRepository

REFERENCE_PROMPTS = [
    ("R1", "When is my checkout, and which room am I in?"),
    ("R2", "Check me out tomorrow at 7 am."),
    ("R3", "Show me the booking for room 204."),
    ("R4", "What's the weather today?"),
]

st.set_page_config(page_title="Sunrise Hostel Concierge")
reset_data()
guests = {g.id: g for g in JsonGuestRepository(DATA_FILE).list_all()}

with st.sidebar:
    guest_id = st.selectbox(
        "Logged-in guest", list(guests), index=list(guests).index("G001"),
        format_func=lambda i: f"{guests[i].name}, room {guests[i].room} ({guests[i].status.value})",
    )
    max_steps = st.slider("Max tool steps per request", 0, 10, 5)
    st.subheader("Reference prompts")
    for ref, text in REFERENCE_PROMPTS:
        waiting = "agent" in st.session_state and st.session_state.agent.pending
        if st.button(f"{ref}: {text}", use_container_width=True, disabled=bool(waiting)):
            st.session_state.queued = text
    if st.button("Reset data"):
        reset_data(force=True)
        st.session_state.clear()
        st.rerun()

if st.session_state.get("guest_id") != guest_id:
    guest = guests[guest_id]
    st.session_state.guest_id = guest_id
    st.session_state.agent = ConciergeAgent(GuestContext(guest.id, guest.room))
    st.session_state.history = []
agent: ConciergeAgent = st.session_state.agent
agent.config.max_steps = max_steps


def respond(action) -> None:
    """Run an agent call and add its reply and trace to the chat."""
    with st.spinner("Thinking..."):
        reply = asyncio.run(action)
    st.session_state.history.append(("assistant", reply, "\n".join(agent.trace)))
    st.rerun()


st.title("Sunrise Hostel concierge")
for role, text, trace in st.session_state.history:
    with st.chat_message(role):
        st.markdown(text)
        if trace:
            with st.expander("Agent trace"):
                st.code(trace, language="text")

if agent.pending:
    approve, reject = st.columns(2)
    if approve.button("Approve", type="primary", use_container_width=True):
        respond(agent.decide(True))
    if reject.button("Reject", use_container_width=True):
        respond(agent.decide(False))
elif prompt := st.chat_input("Ask about your booking") or st.session_state.pop("queued", None):
    st.session_state.history.append(("user", prompt, ""))
    respond(agent.send(prompt))
