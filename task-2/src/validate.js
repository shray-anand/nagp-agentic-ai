const SEVERITY_RANK = { low: 1, medium: 2, high: 3 };
const FALLBACK_TEAM = 'Platform and infrastructure';

/** Returns the action types that fit a severity and urgency; the first one is the default. */
function allowedActions(severity, urgency) {
  if (severity === 'high') return ['escalate'];
  if (severity === 'medium') return urgency === 'prolonged' ? ['escalate'] : ['notify', 'escalate'];
  return urgency === 'prolonged' ? ['notify', 'escalate'] : ['monitor', 'notify'];
}

/** Returns the tones that fit a severity and urgency; the first one is the default. */
function allowedTones(severity, urgency) {
  if (urgency === 'prolonged') return severity === 'low' ? ['firm', 'urgent'] : ['urgent'];
  if (urgency === 'ongoing') return severity === 'high' ? ['urgent'] : ['firm', 'urgent'];
  return severity === 'low' ? ['calm'] : ['firm', 'calm', 'urgent'];
}

/** Writes a first action for the front desk using the team's channel and contact from the sheet. */
function actionText(type, row) {
  const where = `post in ${row.escalation_channel} and email ${row.on_call_contact}`;
  if (type === 'escalate') {
    return `Contact the ${row.team} on-call team now: ${where}. Say what customers see and roughly how many are affected.`;
  }
  if (type === 'notify') {
    return `Let the ${row.team} team know: ${where} with what customers are reporting, then keep logging new reports.`;
  }
  return `Log each report and watch for 15 minutes. If more customers report it, notify ${row.team} in ${row.escalation_channel}.`;
}

const CUSTOMER_MESSAGE = {
  calm: "Thanks for letting us know. We're looking into it and will update you shortly.",
  firm: "We're aware of the problem and the right team is working on it. We'll update you as soon as it's fixed.",
  urgent: "We know this is affecting you right now and fixing it is our top priority. Our engineers are on it and we'll update you within 30 minutes.",
};

/** Parses the agent's JSON reply, even inside prose or a code fence; plain text becomes the reasoning. */
function parseDecision(raw) {
  if (raw && typeof raw === 'object') return raw;
  const text = String(raw ?? '');
  const start = text.indexOf('{');
  const end = text.lastIndexOf('}');
  if (start !== -1 && end > start) {
    try {
      return JSON.parse(text.slice(start, end + 1));
    } catch (e) {
    }
  }
  return { reasoning: text.trim() };
}

/** Lower-cases text and collapses punctuation, for loose name matching. */
const norm = (s) => String(s ?? '').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();

/** Finds a directory row by team name (exact, then partial), or by on-call contact. */
function findTeam(rows, name, contact) {
  const n = norm(name);
  if (n) {
    const exact = rows.find((r) => norm(r.team) === n);
    if (exact) return exact;
    const partial = rows.find((r) => norm(r.team).includes(n) || n.includes(norm(r.team)));
    if (partial) return partial;
  }
  const c = norm(contact);
  if (c) return rows.find((r) => norm(r.on_call_contact) === c);
  return undefined;
}

/** Turns a sheet header into a column key: "On Call Contact" -> on_call_contact. */
const normKey = (k) => String(k).trim().toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '');
const rows = $input
  .all()
  .map((i) => Object.fromEntries(Object.entries(i.json).map(([k, v]) => [normKey(k), v])))
  .filter((r) => r.team);
if (rows.length === 0) {
  const got = $input.all().length;
  throw new Error(
    got === 0
      ? 'Read Team Directory returned no rows. Select the "ShopNow Support Data" document and the "Team Directory" sheet in that node.'
      : `Read Team Directory returned ${got} row(s) but none has a "team" column. Row 1 of the sheet must be the headers: team, owns, typical_symptoms_reported, on_call_contact, escalation_channel. Got: ${Object.keys($input.first().json).join(', ')}`,
  );
}
const context = $('Enrich Context').first().json;
const agentReply = $('AI Agent').first().json.output;
const decision = parseDecision(agentReply);
const notes = [];
const checks = {};

// 1. Grounding
let primary = findTeam(rows, decision.primary_team, decision.on_call_contact);
if (!primary && !decision.primary_team) {
  primary = rows.find((r) => norm(agentReply).includes(norm(r.team)));
}
if (primary) {
  checks.team_in_directory = true;
} else {
  checks.team_in_directory = false;
  primary = findTeam(rows, FALLBACK_TEAM) || rows[0];
  notes.push(
    `The agent's team "${decision.primary_team || 'none'}" is not in the Team Directory, so the incident goes to ${primary.team}.`,
  );
}
if (decision.on_call_contact && norm(decision.on_call_contact) !== norm(primary.on_call_contact)) {
  notes.push(`Contact corrected to the Team Directory value for ${primary.team}.`);
}
let additional = decision.additional_team ? findTeam(rows, decision.additional_team) : undefined;
if (decision.additional_team && !additional) {
  notes.push(`Additional team "${decision.additional_team}" is not in the Team Directory and was dropped.`);
}
if (additional && additional.team === primary.team) additional = undefined;

// 2. Severity
let severity = String(decision.severity || '').toLowerCase();
if (!SEVERITY_RANK[severity]) severity = context.severity_hint;
if (SEVERITY_RANK[severity] < SEVERITY_RANK[context.severity_hint]) {
  notes.push(`Severity kept at ${context.severity_hint}: the agent suggested ${severity}, but code-derived severity is never lowered.`);
  severity = context.severity_hint;
}
const urgency = context.urgency;

// 3. Action fits severity
let actionType = String(decision.action_type || '').toLowerCase();
let firstAction = String(decision.first_action || '').trim();
const actions = allowedActions(severity, urgency);
checks.action_fits_severity = actions.includes(actionType);
if (!checks.action_fits_severity) {
  notes.push(`First action changed from "${actionType || 'none'}" to "${actions[0]}" to fit ${severity} severity (${urgency}).`);
  actionType = actions[0];
  firstAction = actionText(actionType, primary);
} else if (
  actionType !== 'monitor' &&
  !firstAction.includes(primary.escalation_channel) &&
  !firstAction.toLowerCase().includes(String(primary.on_call_contact).toLowerCase())
) {
  firstAction = actionText(actionType, primary);
}

// 4. Tone fits urgency
let tone = String(decision.tone || '').toLowerCase();
let customerMessage = String(decision.customer_message || '').trim();
const tones = allowedTones(severity, urgency);
checks.tone_fits_urgency = tones.includes(tone);
if (!checks.tone_fits_urgency) {
  notes.push(`Tone changed from "${tone || 'none'}" to "${tones[0]}" because the incident is ${urgency}.`);
  tone = tones[0];
  customerMessage = CUSTOMER_MESSAGE[tone];
}
if (!customerMessage) customerMessage = CUSTOMER_MESSAGE[tone];

return [
  {
    json: {
      severity,
      urgency,
      users_affected: context.users_affected,
      minutes_since_start: context.minutes_since_start,
      primary_team: primary.team,
      on_call_contact: primary.on_call_contact,
      escalation_channel: primary.escalation_channel,
      additional_team: additional ? additional.team : '',
      additional_contact: additional ? additional.on_call_contact : '',
      additional_channel: additional ? additional.escalation_channel : '',
      action_type: actionType,
      first_action: firstAction,
      tone,
      customer_message: customerMessage,
      reasoning: String(decision.reasoning || '').trim(),
      checks,
      validation_notes: notes,
      redactions: $('Redact Sensitive Text').first().json.redactions || 0,
    },
  },
];
