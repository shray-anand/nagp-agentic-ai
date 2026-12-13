const EMAIL = /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g;
// Card and account numbers; a number starting with "+" is left to PHONE.
const LONG_NUMBER = /(?<!\+)\b\d(?:[ -]?\d){11,18}\b/g;
// API keys, access tokens and session ids.
const TOKEN = /\b(?=[A-Za-z0-9_-]*\d)(?=[A-Za-z0-9_-]*[A-Za-z])[A-Za-z0-9_-]{20,}\b/g;
// ERROR_CODE_STYLE names are not secrets, so they are kept.
const ERROR_CODE = /^[A-Z]+(?:_[A-Z0-9]+)+$/;
const PHONE = /(?:\+\d{1,3}[\s.-]?)?(?:\(\d{2,5}\)[\s.-]?)?\d{2,5}(?:[\s.-]?\d{2,5}){1,3}/g;
const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;

/** Returns [PHONE] when the match has 8 to 15 digits; dates and short numbers are returned unchanged. */
function maskPhone(match) {
  if (ISO_DATE.test(match.trim())) return match;
  const digits = match.replace(/\D/g, '');
  return digits.length >= 8 && digits.length <= 15 ? '[PHONE]' : match;
}

/** Masks emails, card numbers, tokens and phone numbers in one text field. */
function redact(text) {
  if (text === undefined || text === null) return '';
  return String(text)
    .replace(EMAIL, '[EMAIL]')
    .replace(LONG_NUMBER, '[NUMBER]')
    .replace(TOKEN, (m) => (ERROR_CODE.test(m) ? m : '[TOKEN]'))
    .replace(PHONE, maskPhone);
}

// Only the masked fields are passed on, so the raw text never reaches the agent.
return $input.all().map((item) => {
  const j = item.json;
  const errorSummary = redact(j.error_summary);
  const specificError = redact(j.specific_error);
  const masked = [errorSummary, specificError].join(' ').match(/\[(EMAIL|NUMBER|TOKEN|PHONE)\]/g) || [];
  return {
    json: {
      error_summary: errorSummary,
      specific_error: specificError,
      users_affected: j.users_affected,
      minutes_since_start: j.minutes_since_start,
      redactions: masked.length,
    },
  };
});
