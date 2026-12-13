const d = $input.first().json;
const ICON = { high: '🔴', medium: '🟠', low: '🟢' };
const customers = d.users_affected > 0 ? `~${d.users_affected} customers` : 'number of customers unknown';

const lines = [
  `${ICON[d.severity] || '⚪'} SEVERITY: ${d.severity.toUpperCase()}  (${d.urgency}, ${d.minutes_since_start} min, ${customers})`,
  '',
  `CONTACT: ${d.primary_team}`,
  `  • Email:   ${d.on_call_contact}`,
  `  • Channel: ${d.escalation_channel}`,
];
if (d.additional_team) {
  lines.push(`ALSO INFORM: ${d.additional_team}  (${d.additional_channel}, ${d.additional_contact})`);
}
lines.push('', 'DO THIS FIRST:', `  ${d.first_action}`);
lines.push('', 'TELL CUSTOMERS:', `  "${d.customer_message}"`);
if (d.reasoning) lines.push('', `Why: ${d.reasoning}`);

/** Shows a passed check as a tick and a failed one as corrected. */
const tick = (ok) => (ok ? '✅' : '⚠️ corrected');
lines.push(
  '',
  `Checks: ${tick(d.checks.team_in_directory)} team from directory · ` +
    `${tick(d.checks.action_fits_severity)} action fits severity · ` +
    `${tick(d.checks.tone_fits_urgency)} tone fits urgency · ` +
    `🔒 ${d.redactions} private detail(s) hidden`,
);
for (const note of d.validation_notes) lines.push(`  - ${note}`);

return [{ json: { summary: lines.join('\n') } }];
