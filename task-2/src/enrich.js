// Thresholds are explained in the README, "Enrichment thresholds".
const SEVERITY_THRESHOLDS = { high: 500, highRevenueCritical: 100, medium: 50 };
const URGENCY_MINUTES = { ongoing: 15, prolonged: 60 };

// Paying or ordering problems.
const REVENUE_CRITICAL = /check ?out|payment|pay\b|paying|charged|refund|\bcard|\border|can'?t buy|cannot buy|basket|cart/i;
// Whole site or app unavailable.
const SITE_DOWN = /site (?:is )?down|website (?:is )?down|app (?:is )?down|nothing (?:is )?loading|not loading at all|completely down|outage/i;
// "everyone" or "all customers" written instead of a number.
const EVERYONE = /\b(everyone|everybody|all (?:customers|users)|nobody can|no one can)\b/i;

/** Reads the customer count from free text ("about 300", "1,200"); "everyone" counts as 1000, unknown as 0. */
function parseUsers(value, text) {
  const match = String(value ?? '').replace(/,/g, '').match(/\d+/);
  if (match) return Number(match[0]);
  if (EVERYONE.test(`${value} ${text}`)) return 1000;
  return 0;
}

// Adds severity_hint, urgency and a short reason to each incident.
return $input.all().map((item) => {
  const j = item.json;
  const text = `${j.error_summary} ${j.specific_error}`;
  const users = parseUsers(j.users_affected, text);
  const minutes = Number(String(j.minutes_since_start ?? '').match(/\d+/)?.[0] ?? 0);
  const revenueCritical = REVENUE_CRITICAL.test(text);
  const siteDown = SITE_DOWN.test(text);

  let severity_hint = 'low';
  if (
    siteDown ||
    users >= SEVERITY_THRESHOLDS.high ||
    (revenueCritical && users >= SEVERITY_THRESHOLDS.highRevenueCritical)
  ) {
    severity_hint = 'high';
  } else if (users >= SEVERITY_THRESHOLDS.medium || revenueCritical) {
    severity_hint = 'medium';
  }

  let urgency = 'new';
  if (minutes > URGENCY_MINUTES.prolonged) urgency = 'prolonged';
  else if (minutes >= URGENCY_MINUTES.ongoing) urgency = 'ongoing';

  const reasons = [];
  if (siteDown) reasons.push('whole site or app reported down');
  if (revenueCritical) reasons.push('affects paying or ordering');
  reasons.push(`about ${users} customers affected`);
  reasons.push(`${minutes} minutes since first report`);

  return {
    json: {
      ...j,
      users_affected: users,
      minutes_since_start: minutes,
      severity_hint,
      urgency,
      enrichment_reason: reasons.join('; '),
    },
  };
});
