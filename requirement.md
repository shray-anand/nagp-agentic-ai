# NAGP Agentic-AI Assignment | Band 2 - 3.1

> Transcribed from the assignment PDF screenshots in [docs/screenshots/](docs/screenshots/) (document dated 2026-11-16).

The assignment has two independent tasks:

| Task | Name | Type | Tooling |
|------|------|------|---------|
| 1 | Hostel Concierge Agent | Single agent (code) | MCP server + MCP client agent |
| 2 | Smart Incident Response Agent | Agent-style workflow (low-code) | n8n + LLM + Google Sheets |

---

## Task 1: Hostel Concierge Agent (Single Agent)

### Overview

Build a single AI agent for **Sunrise Hostel** (fictional, all data is mock) that helps a logged-in guest with their booking, check-in and checkout.

The hostel is only the setting. What is being assessed is how an agent works:

- the tool-calling loop
- tools served over MCP
- human approval for a risky action
- context passed from the app

### Mock data

Keep it in a plain file (JSON or CSV) in the repo.

| Dataset | Contents | Notes |
|---------|----------|-------|
| Guests and bookings | 4 to 6 guests: `id`, `name`, `room`, `check-in date`, `checkout date`, `status` (`booked`, `checked-in`, `checked-out`) | Include one guest already checked out and one not yet arrived |

### What the agent must do

The app already knows who the guest is (from the logged-in session), so **the guest never types an id or room number**.

- **Look up a booking.** Show the current guest's own room, dates and status. Runs without approval.
- **Request check-in or checkout.** Show the guest the proposed action and wait for approve or reject before anything changes. Refuse actions that don't fit the booking (for example, checkout for a guest who has not arrived).
- **Ask when unclear.** If the guest does not say whether they want check-in or checkout, ask.
- **Handle errors.** Booking not found or an invalid request gets a clear reply, not a crash.
- **Stay in scope.** Politely decline anything unrelated to the booking.
- **Remember the chat.** Follow-ups like *"and what is my room again?"* work.

### Technical requirements

1. **MCP server.** Expose exactly two types of tools through an MCP server: first, basic (read-only); second, tools that require human approval. The agent connects to them as an MCP client.
2. **Agent loop with a step limit.** Set a maximum number of tool iterations per request, then stop with a clear message.
3. **Human approval enforced in code.** A config decides which tool pauses for approval. The system prompt must not be the only thing asking.
4. **Short-term memory.** Keep the message history for the session.

### Extra credit: agent context

Pass the guest id and room from the app as a **context object that the tools read**. The model never supplies these values and the guest cannot override them by typing. Show one case where the guest asks for another room's booking and gets blocked by this mechanism.

### Reference prompts

Run these as the **logged-in guest in room 305** and save the output (trace or screenshots).

| # | Prompt | What it tests |
|---|--------|---------------|
| R1 | "When is my checkout, and which room am I in?" | Read tool |
| R2 | "Check me out tomorrow at 7 am." | Approval flow |
| R3 | "Show me the booking for room 204." | Blocked (extra credit) |
| R4 | "What's the weather today?" | Out of scope |

### Deliverables

- [ ] Working code and README
- [ ] Mock data file
- [ ] Output for the reference prompts (traces or screenshots)
- [ ] Short design note (half a page): why this is an agent and not a chatbot, where the loop runs, and how approval is enforced in code
- [ ] Demo video, 2 to 3 minutes: R1, R2 with an approval, and the step limit stopping a loop

---

## Task 2: Smart Incident Response Agent (n8n)

**Tool:** n8n (cloud or self-hosted)

### Objective

Build an agent-style workflow in n8n that tells a front desk customer support agent which team should handle a production incident, and what the front desk should do first.

The agent should answer:

> **"Which team should handle this incident, and what should the front desk do first?"**

This task demonstrates agent reasoning, tool use and guardrails combined with workflow orchestration using low-code automation.

### Background

ShopNow is an e-commerce company, and its **front desk customer support team** is usually the first to hear about a problem, from customers, from social media or from colleagues. They are not engineers, and they often struggle to work out which team is responsible, so incidents get passed around or sent to the wrong team and valuable time is lost.

This workflow is the tool the front desk will use. They enter what they know about the incident, and the agent tells them **which team to contact** and **what to do first**.

### Prerequisites

- n8n (cloud or self-hosted)
- Access to an LLM node (OpenAI / Azure / equivalent) with reliable tool calling
- A Google account, and a Google Sheets credential set up in n8n
- No other external APIs required

### Assignment tasks

#### 1. Input Collection

Create a workflow that starts with a **Manual Trigger**, with these inputs:

- `error_summary`: what has been reported, in plain language
- `specific_error` (optional): the exact error message customers see, if any
- `users_affected`: roughly how many customers are affected, as far as the front desk can tell
- `minutes_since_start`: minutes since the first report

Write these the way a front-desk agent would: in plain language, based on what customers or colleagues have reported.

#### 2. Redact Sensitive Text (Guardrail)

Front desk agents often paste customer messages straight into forms, and those messages can contain personal or secret details. Add a step (**Code node**) before the agent that masks:

- Email addresses
- Phone numbers
- Long number or token-like strings (for example, a card number or an access key)

#### 3. Context Enrichment

Add a step (**Set node or Code node**) to derive:

- `severity_hint`: `low` / `medium` / `high`
- `urgency`: `new` / `ongoing` / `prolonged`

This step simulates how an agent enriches raw input with derived context. **Decide the thresholds yourself and be ready to explain them.**

#### 4. Agent Reasoning with a Team Directory Tool

Use an **AI Agent node** to act as an **Incident Routing Agent**. Give it a **Google Sheets tool** connected to the Team Directory tab, so the agent can look up which team owns a problem and who to contact.

- **Hint:** Your system prompt is the agent's job description. Think about what the agent needs to know to decide well.
- Describe the tool clearly when you add it, because the agent decides whether to call it based on that description.
- Pass the incident details into the prompt from the previous steps, including the derived values.

##### 4.1 Google Sheet Setup

Create a Google Sheet (for example, `"ShopNow Support Data"`) with a tab named **Team Directory**. Use the first row as headers and paste the dummy data below. All names, addresses and channels are fictional.

| team | owns | typical_symptoms_reported | on_call_contact | escalation_channel |
|------|------|---------------------------|-----------------|--------------------|
| Payments backend | Payment processing, checkout, refunds | Checkout fails or shows an error at the payment step; card payments declined; customers charged twice; refund not received; order stuck at payment | payments-oncall@shopnow.example | #payments-oncall |
| Catalog and search | Product listings, search, recommendations | Search returns nothing or the wrong results; products missing or showing the wrong price or image; recommendations look broken | catalog-oncall@shopnow.example | #catalog-search |

> **Note:** The data in these tables is dummy data, provided only as an example to get you started. You are free to change it, expand it or replace it to suit your needs.

#### 5. Decision Validation

Add a validation step to check:

- Whether the recommended first action fits the severity of the incident
- Whether the communication tone aligns with the urgency

This can be implemented using another LLM node or simple logic.

#### 6. Final Output

Return a concise, human-readable summary containing:

- Severity
- Team to contact (and additional team, if any)
- On-call contact and escalation channel, etc.

The output should be easy for a non-technical front-desk agent to read and act on, **not raw JSON**.

### Success Criteria

- [ ] Workflow runs end-to-end without errors
- [ ] The agent makes clear recommendations, not just a list of options
- [ ] The team and the contact details come from the Team Directory sheet, not from the agent's imagination
- [ ] Emails, phone numbers and long token-like strings never reach the agent
- [ ] Output can be read and understood by a non-technical front-desk agent in under 30 seconds

### Deliverables

- [ ] JSON export of the workflow
- [ ] Short demo video of the workflow
