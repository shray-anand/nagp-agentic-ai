# Task 2: ShopNow Smart Incident Response Agent (n8n)

An n8n workflow for ShopNow's front desk. They enter what customers or colleagues have reported,
and the agent answers: **"Which team should handle this incident, and what should the front desk
do first?"**

**GitHub repo:** [shray-anand/nagp-agentic-ai](https://github.com/shray-anand/nagp-agentic-ai)

**Demo video:** [Google Drive](https://drive.google.com/drive/folders/1drZz4Ii1gTLgDQckJc1EMZnqfVjE0ZAn?usp=sharing)

```
Start → Incident Input → Redact Sensitive Text → Enrich Context → AI Agent → Read Team Directory → Validate Decision → Final Summary
                                                                   ├─ Ollama Chat Model (qwen2.5:7b)
                                                                   └─ Team Directory (Google Sheets tool)
```

| Node | Type | What it does |
|---|---|---|
| Start | Manual Trigger | Starts a run |
| Incident Input | Set | `error_summary`, `specific_error`, `users_affected`, `minutes_since_start`, written the way the front desk would |
| Redact Sensitive Text | Code | Guardrail: masks emails, phone numbers, card/account numbers and tokens. Only the masked fields go on, so the raw text never reaches the agent |
| Enrich Context | Code | Derives `severity_hint` (low / medium / high) and `urgency` (new / ongoing / prolonged) |
| AI Agent | AI Agent | Incident Routing Agent. Calls the Team Directory tool, picks one team and the first action, and replies in JSON |
| Team Directory | Google Sheets tool | Reads the *Team Directory* tab. The agent decides to call it from its description |
| Read Team Directory | Google Sheets | Reads the same tab again so validation can check the agent against it |
| Validate Decision | Code | Is the team in the sheet? Does the action fit the severity? Does the tone fit the urgency? Corrects and notes anything that fails |
| Final Summary | Code | A short plain-text brief for a non-technical reader |

## Setup

Needs Docker Desktop and [Ollama](https://ollama.com/download).

### 1. Model

```bash
ollama pull qwen2.5:7b
```

`llama3.2:3b`, used in Task 1, does not work here. With a tool that takes no input, such as the
Sheets "Get rows" tool, it keeps calling the tool until it runs out of tokens, so the run hangs.
`qwen2.5:7b` makes one tool call and returns clean JSON (about 15 s a run on a Mac). To use OpenAI
instead, replace the Ollama Chat Model node with an OpenAI Chat Model node.

### 2. Start n8n

```bash
cd task-2
docker compose up -d        # n8n on http://localhost:5678
```

Open http://localhost:5678 and create the owner account (local only). The Ollama credential
(`http://host.docker.internal:11434`) is already set up if you use the import in step 5. If you
build by hand, create it yourself: **Credentials → Add → Ollama**, with that base URL.

### 3. Google Sheet

1. Create a Google Sheet named **ShopNow Support Data**.
2. Rename the first tab to exactly **Team Directory**.
3. **File → Import → Upload** [data/team-directory.csv](data/team-directory.csv) and choose
   *Replace current sheet*. Row 1 is the header row:
   `team | owns | typical_symptoms_reported | on_call_contact | escalation_channel`.
   There are six teams: the two from the brief plus Accounts and login, Orders and delivery,
   Platform and infrastructure, and Mobile app. With six, the agent has a real choice to make and
   can name an additional team.

### 4. Google Sheets credential (self-hosted n8n)

1. In [Google Cloud Console](https://console.cloud.google.com/), pick or create a project.
   Search the top bar for **Google Sheets API** and click **Enable**, then do the same for
   **Google Drive API**.
2. Open **Google Auth Platform** (search "OAuth"). If it shows *Get started*, fill in the app name
   and your email.
3. **Audience**: the user type must be *External*. If it says *Internal*, click **Make external**.
   Under **Test users**, click **+ Add users** and add your own Gmail address. While the app is in
   *Testing*, only test users can sign in.
4. **Clients → + Create client**, type *Web application*, with **Authorized redirect URI**
   `http://localhost:5678/rest/oauth2-credential/callback`. Copy the Client ID and Client
   secret.
5. In n8n: **Credentials → Add → Google Sheets OAuth2 API**. Paste the Client ID and Client
   secret, click **Sign in with Google**, and click **Continue** past the "Google hasn't
   verified this app" warning. You don't need to add scopes under **Data Access**; n8n asks for
   them when you sign in.

On n8n Cloud, step 5 alone is enough: click *Sign in with Google*.

### 5. Get the workflow into n8n

Choose one:

- **Import** (fastest). The workflow is already in your local n8n as *ShopNow Smart Incident
  Response Agent*. To import it again: `docker exec task2-n8n n8n import:workflow --input=/home/node/workflow/incident-response-agent.json`,
  or in the UI use **Workflows → ⋯ → Import from File** →
  [workflow/incident-response-agent.json](workflow/incident-response-agent.json).
  Then open **Team Directory** and **Read Team Directory**, select your Google credential and
  choose *ShopNow Support Data* from the document list.
- **Build it by hand in the UI**. See [Building it in the UI](#building-it-in-the-ui) below.

### 6. Run it

Click **Execute workflow**, then open **Final Summary**. For another case, edit **Incident Input**
with a scenario from [data/scenarios.json](data/scenarios.json).

## Building it in the UI

Everything above can be clicked together by hand. The JSON file is only what n8n saves. Add the
nodes in this order and connect each one to the next:

1. **Manual Trigger.** Rename it *Start*.
2. **Edit Fields (Set).** Name it *Incident Input*. Add four fields: `error_summary` (String),
   `specific_error` (String), `users_affected` (String) and `minutes_since_start` (Number). Fill
   them with scenario S1 from [data/scenarios.json](data/scenarios.json).
3. **Code.** Name it *Redact Sensitive Text*. Mode *Run Once for All Items*, JavaScript. Paste
   [src/redact.js](src/redact.js).
4. **Code.** Name it *Enrich Context*. Paste [src/enrich.js](src/enrich.js).
5. **AI Agent.** Name it *AI Agent*.
   - Source for Prompt: **Define below**. Paste [prompts/user-prompt.txt](prompts/user-prompt.txt)
     into *Prompt (User Message)* and switch the field to **Expression** so the `{{ }}` parts are
     filled in.
   - **Options → System Message**: paste [prompts/system-prompt.md](prompts/system-prompt.md).
   - **Options → Max Iterations**: 5. **Return Intermediate Steps**: on, so the tool call shows
     in the output.
   - **Chat Model +** → **Ollama Chat Model**: credential *Ollama*, model `qwen2.5:7b`.
     Options: Sampling Temperature 0, Think off, Context Length 8192, Num Predict 800.
   - **Tool +** → **Google Sheets**: name it *Team Directory*.
     - Tool Description: *Set Manually*, and paste [prompts/tool-description.txt](prompts/tool-description.txt).
     - Resource *Sheet Within Document*, Operation **Get Row(s)**.
     - Document *ShopNow Support Data*, Sheet *Team Directory*. No filters.
6. **Google Sheets.** Name it *Read Team Directory*. Operation **Get Row(s)**, same document and
   sheet.
7. **Code.** Name it *Validate Decision*. Paste [src/validate.js](src/validate.js).
8. **Code.** Name it *Final Summary*. Paste [src/format-summary.js](src/format-summary.js).

Keep the node names exactly as written. The Code nodes look up earlier nodes by name
(`$('AI Agent')`, `$('Enrich Context')`, `$('Redact Sensitive Text')`).

## Enrichment thresholds

| Value | Rule | Why |
|---|---|---|
| severity **high** | whole site/app down, **or** 500+ customers, **or** 100+ customers on a revenue-critical flow | An outage hits everyone, however many have reported it. 500+ is a large share of active shoppers. When people can't pay or order, every minute costs money, so the bar is lower |
| severity **medium** | 50+ customers, **or** any report about paying or ordering | Enough people to be a pattern rather than one customer's problem. Payment problems are never treated as low |
| severity **low** | everything else | A few customers with a non-blocking problem |
| urgency **new** | under 15 min | It could still be a blip. Confirm it and report it |
| urgency **ongoing** | 15 to 60 min | Clearly real. The owning team must be working on it |
| urgency **prolonged** | over 60 min | Customers have waited too long. Escalate and keep them updated |

"Revenue-critical" means the text mentions checkout, payment, charged, refund, card, order, cart
or basket. "everyone" or "all customers" with no number counts as 1000. The constants are at the
top of [src/enrich.js](src/enrich.js).

## Guardrails and validation

- **Redaction (before the agent).** Masks emails as `[EMAIL]`, phone numbers as `[PHONE]` (8 to
  15 digits, with or without `+`), card/account numbers of 12 to 19 digits as `[NUMBER]`, and
  tokens of 20+ characters mixing letters and digits (API keys, `sk_live_…`, `AKIA…`) as
  `[TOKEN]`. It keeps error codes such as `PAYMENT_GATEWAY_TIMEOUT_504`, normal counts such as
  "300" and dates. Only the four masked fields leave the node.
- **Grounding.** The agent must use the tool, and the system prompt says so. Validation also
  re-reads the sheet. If the team isn't in it, the incident goes to *Platform and
  infrastructure*. The contact and channel shown are **always taken from the sheet**, never from
  the model.
- **Action fits severity.** high → escalate; medium → notify or escalate (escalate if prolonged);
  low → monitor or notify (no monitor if prolonged). A mismatch is corrected, and the first action
  is rewritten with the sheet's channel and email.
- **Tone fits urgency.** prolonged → urgent (firm if low severity); ongoing → firm or urgent
  (urgent if high severity); new → calm (calm or firm if medium or high severity). A mismatch
  replaces the customer message with one in the right tone.
- **Severity.** The agent can raise the code-derived `severity_hint` but not lower it.

Each correction appears in the summary as *⚠️ corrected*, with a one-line reason.

## Test scenarios

| # | Report | Expected | Tested result |
|---|---|---|---|
| S1 | Checkout fails, ~300, 35 min, email, phone and card pasted in | high / ongoing → Payments backend, escalate | ✅ 3 details masked; tone corrected firm → urgent |
| S2 | Wrong prices in search, 10–20, 5 min | low / new → Catalog and search | ✅ tone corrected firm → calm |
| S3 | Whole site down, "everyone", 90 min | high / prolonged → Platform and infrastructure, urgent | ✅ |
| S4 | OTP not arriving, ~80, 25 min, API key pasted in | medium / ongoing → Accounts and login, notify | ✅ key masked |
| S5 | Vague: "app keeps closing", 120 min | one clear team → Mobile app | ✅ action monitor → notify, tone calm → firm |

These were run end to end in n8n 3.5.6 with `qwen2.5:7b`. The Google Sheets nodes were swapped
for Code nodes serving the same CSV rows. Each run made one tool call and took 15 to 25 s.

## Files

| Path | What |
|---|---|
| [workflow/incident-response-agent.json](workflow/incident-response-agent.json) | Importable n8n workflow |
| [src/](src) | The four Code node scripts, also pasted into the workflow's Code nodes |
| [prompts/](prompts) | System prompt, user prompt and tool description for the AI Agent |
| [data/team-directory.csv](data/team-directory.csv) | Team Directory tab contents |
| [data/scenarios.json](data/scenarios.json) | Test inputs S1 to S5 |
| [docker-compose.yml](docker-compose.yml) | Local n8n |

## Deliverables

- [ ] **Workflow JSON.** After the Google credential and sheet are set and a run works, export
  from n8n (**⋯ → Download**) to `workflow/incident-response-agent.json`. The export carries
  credential names and IDs, not secrets.
- [x] **Demo video** ([Google Drive](https://drive.google.com/drive/folders/1drZz4Ii1gTLgDQckJc1EMZnqfVjE0ZAn?usp=sharing)):
  1. Walk the canvas.
  2. Run S1 and open *Redact Sensitive Text*: masked text.
  3. Open *AI Agent*: the Team Directory tool call in the logs.
  4. Show *Final Summary* with the tone correction.
  5. Run S3: prolonged, urgent.
