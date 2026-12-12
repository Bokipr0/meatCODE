# Last updated: 2026-12-12 16:12 UTC · Claude (Sonnet 5.5) · card numbers are found inside a run of digit groups (a neighbouring number no longer hides them). Prev: 2026-12-12 UTC · Claude (Sonnet 5.5) · review fixes: sensitive sentences without a pronoun, contains_sensitive(), ORCID / researcher-profile links, 'Name, PhD'. Prev: 2026-12-10 18:10 UTC · Claude (Sonnet 5.5) · NEW — per-user memory service: minimisation filter (runs BEFORE any model sees pasted text)
"""Strip personal identifiers from pasted text before it is stored or sent to any model.

Removes: emails, phone numbers, postal addresses, API keys / tokens / passwords / private keys, card / IBAN / id numbers,
IP addresses, links that identify a person or carry a credential, @handles, other people's names (best effort, see below),
and, unless the 'sensitive' category was ticked, first-person sentences about health, finances, politics, religion and similar.

This is DEFENCE IN DEPTH, not a guarantee. Regular expressions cannot find every identifier, and names are the weakest part:
they are found only after cues ("my colleague X", "Dr X", "told X", greetings, sign-offs, "Name <email>"), never by guessing, and
only written with a capital first letter. The mandatory review step (the user sees every proposed fact with its source snippet)
is the check that catches the rest. Over-removal is accepted: a capitalised domain term right after a cue ("worked with Maillard
chemistry") may be replaced by [person].

Pure functions, no I/O. Placeholders ([email], [person], ...) are never matched again, so minimise() is idempotent.
"""
import re
import unicodedata
from collections import Counter
from urllib.parse import parse_qsl, urlsplit

_INVISIBLE = re.compile("[\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff]")


def _prepare(text):
    text = unicodedata.normalize("NFKC", text)          # full-width '＠' -> '@', full-width digits -> digits, ...
    text = _INVISIBLE.sub("", text)                      # zero-width characters used to dodge filters
    return text.replace("\r\n", "\n").replace("\r", "\n")


# --------------------------------------------------------------------------------------------- simple pattern rules
_URL = re.compile(r"""(?i)\b(?:(?:https?|ftp)://|www\.)[^\s<>"'`)\]]+""")
_CONTACT_SCHEME = re.compile(r"(?i)\b(?:mailto|tel|sms|whatsapp|skype|callto):[^\s<>\"'`)\]]+")
_SECRET_QUERY_KEYS = {"token", "access_token", "id_token", "refresh_token", "key", "apikey", "api_key", "sig", "signature",
                      "auth", "session", "sessionid", "sid", "code", "secret", "password", "pwd", "passwd", "jwt", "x-amz-signature"}
_PERSONAL_HOSTS = ("linkedin.com", "facebook.com", "fb.com", "instagram.com", "twitter.com", "x.com", "tiktok.com", "t.me",
                   "wa.me", "docs.google.com", "drive.google.com", "dropbox.com", "notion.so", "notion.site", "onedrive.live.com",
                   "sharepoint.com", "icloud.com", "calendly.com", "zoom.us", "teams.microsoft.com", "meet.google.com",
                   "orcid.org", "github.com", "gitlab.com", "researchgate.net", "academia.edu", "semanticscholar.org", "publons.com",
                   "scholar.google.com")
# The same hosts written without a scheme ("github.com/janedoe", "scholar.google.co.il/citations?user=..."); a bare host with no path stays.
_BARE_PERSONAL_URL = re.compile(r"(?i)(?<![\w@.-])(?:orcid\.org|github\.com|gitlab\.com|researchgate\.net|academia\.edu|linkedin\.com|"
                                r"semanticscholar\.org|scholar\.google\.[a-z.]{2,6})/[^\s<>\"'`)\]]+")
_ORCID = re.compile(r"(?<![\w-])\d{4}-\d{4}-\d{4}-\d{3}[\dXx](?![\w-])")
# "Lior Teper, PhD": a name followed by a degree. Two or three capitalised words (an acronym such as GC-MS is not one); bounded, so linear.
_NAME_DEGREE = re.compile(r"(?<![\w'’-])(?:[A-Z][a-z'’-]+[ \t]+){1,2}[A-Z][a-z'’-]+,[ \t]*(?:Ph\.?[ ]?D|M\.?D|M\.?Sc|MBA|DVM|MPH)(?![\w])\.?")


def _url_sub(match):
    raw = match.group(0).rstrip(".,;:!?")
    tail = match.group(0)[len(raw):]
    try:
        parsed = urlsplit(raw if "://" in raw else "http://" + raw)
        host = (parsed.hostname or "").lower()
        keys = {k.lower() for k, _ in parse_qsl(parsed.query, keep_blank_values=True)}
    except ValueError:                      # e.g. "http://[person]": cannot be parsed, so it is not safe to keep
        return "[link]" + tail
    segments = [s for s in parsed.path.split("/") if s]
    opaque_path = any(len(s) >= 24 and re.search(r"\d", s) and re.search(r"[A-Za-z]", s) for s in segments)
    risky = (parsed.username is not None or parsed.password is not None or bool(keys & _SECRET_QUERY_KEYS) or opaque_path
             or host.startswith("scholar.google.") or any(host == h or host.endswith("." + h) for h in _PERSONAL_HOSTS))
    return ("[link]" + tail) if risky else match.group(0)


_SECRET_PATTERNS = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*"),                                # unterminated block: to the end
    re.compile(r"\b(?:sk|pk|rk)-(?:ant-|proj-|live-|test-)?[A-Za-z0-9_-]{16,}"),
    re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{30,}"),
    re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}"),
    re.compile(r"\bnpg_[A-Za-z0-9]{8,}"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{4,}"),             # JWT
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{16,}"),
    re.compile(r"(?i)\b(?:password|passwd|pwd|passphrase|secret|token|api[_ -]?key|access[_ -]?key|private[_ -]?key|client[_ -]?secret)"
               r"\s*(?:is|:|=)\s*[\"']?[^\s\"',;]{4,}"),
    re.compile(r"\b[a-zA-Z][a-zA-Z0-9+.-]*://[^\s:@/]+:[^\s@/]+@\S+"),                        # scheme://user:password@host
]
# A long unbroken run that mixes letters and digits is a token or hash. Anchored at the start of a run, so scanning is linear.
_OPAQUE_RUN = re.compile(r"(?<![A-Za-z0-9_-])[A-Za-z0-9_-]{32,}(?![A-Za-z0-9_-])")

_SSN = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){2,7}(?:[ ]?[A-Z0-9]{1,4})?\b")
_CARD = re.compile(r"(?<![\w-])\d+(?:[ -]\d+)*(?![\w-])")       # a run of digit groups; the Luhn check below looks for a card INSIDE the run
_DIGITS = re.compile(r"\d+")
_ID_CUE = re.compile(r"(?i:\b(?:passport|ssn|social security|national id|tax id|id number|account number|iban)\s*(?:number|no\.?|num|#)?\s*[:#]?\s*)"
                     r"[A-Z0-9][A-Z0-9-]{4,}(?:[ ][A-Z0-9-]{2,}){0,6}")

_EMAIL = re.compile(r"(?i)(?<![a-z0-9._%+-])[a-z0-9._%+-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)+")
_EMAIL_OBFUSCATED = re.compile(r"(?i)(?<![\w.+-])[\w.+-]+\s*(?:\[at\]|\(at\)|\{at\}|<at>)\s*[\w-]+(?:\s*(?:\[dot\]|\(dot\)|\{dot\})\s*[\w-]+)+")
_MAIL_HEADER = re.compile(r"(?im)^[ \t]*(?:from|to|cc|bcc|sender|reply-to)[ \t]*:[^\n]*$")

_PHONE_PATTERNS = [
    re.compile(r"(?<![\w.])(?:\+|00)\d{1,3}[\s.-]?(?:\(\d{1,4}\)[\s.-]?)?\d[\d\s.-]{5,}\d(?!\w)"),    # international
    re.compile(r"(?<![\w.,])\(?0\d{1,2}\)?[\s.-]?\d{3}[\s.-]?\d{3,4}(?!\w)"),                         # national, leading trunk 0
    re.compile(r"(?<![\w.])\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}(?!\w)"),                                  # 555-123-4567
]

_STREET_WORDS = (r"Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Lane|Ln|Drive|Dr|Court|Ct|Way|Place|Pl|Square|Sq|Terrace|"
                 r"Highway|Hwy|Close|Crescent|Cres|Parkway|Pkwy")
_ADDRESS_PATTERNS = [
    re.compile(r"\b\d{1,5}[A-Za-z]?\s+(?:[A-Z][\w'’.-]*\s+){1,3}(?:" + _STREET_WORDS + r")\b\.?"),          # 12 Baker Street
    re.compile(r"\b[A-ZÄÖÜ][\w-]*(?:straße|strasse|gasse|weg|platz|allee|laan|straat)\s*\d+[a-z]?\b"),       # Hauptstraße 12
    re.compile(r"\b(?:Rue|Via|Calle|Rehov|Rechov|Rehob|Avenida|Viale|Plaza|Carrer)\s+(?:[\w'’.-]+\s+){0,3}\d{1,4}[a-z]?\b"),
    re.compile(r"(?i)\bP\.?\s?O\.?\s?Box\s+\d+"),
    re.compile(r"\b[A-Z]{1,2}\d[A-Z\d]?\s?\d[A-Z]{2}\b"),                                                    # UK postcode
    re.compile(r",\s*[A-Z]{2}\s+\d{5}(?:-\d{4})?\b"),                                                         # ", TX 78701"
]

_IPV4 = re.compile(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?!\.?\w)")
_VERSION_BEFORE = re.compile(r"(?i)(?:\bversion|\bver\.?|\bv|\brelease|\bbuild)\s*$")
_HANDLE = re.compile(r"(?<![\w@.])@[A-Za-z0-9_]{2,30}\b")


def _luhn_ok(digits):
    total, alt = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if alt:
            d = d * 2 - 9 if d * 2 > 9 else d * 2
        total += d
        alt = not alt
    return total % 10 == 0


# --------------------------------------------------------------------------------------------- names (cue based)
_TOKEN = re.compile(r"\S+")
_NOT_NAMES = {"I", "The", "A", "An", "It", "This", "That", "These", "Those", "We", "They", "He", "She", "You", "My", "Our", "Your",
              "His", "Her", "Their", "There", "Here", "And", "But", "Or", "If", "When", "While", "What", "Who", "How", "Why", "Where",
              "Also", "Please", "Thanks", "Thank", "Yes", "No", "OK", "Ok", "So", "To", "In", "On", "At", "For", "With", "About"}
_RELATIONS = (r"boss|manager|supervisor|advisor|adviser|colleague|coworker|co-worker|teammate|client|customer|friend|wife|husband|"
              r"partner|girlfriend|boyfriend|fianc[eé]e?|mother|mom|mum|father|dad|brother|sister|son|daughter|cousin|uncle|aunt|"
              r"professor|doctor|student|mentor|collaborator|landlord|neighbou?r|roommate|ex|employer|assistant|therapist|lawyer"
              r"|accountant|girl|boy")
_HONORIFIC_CUE = re.compile(r"\b(?:Dr|Prof|Professor|Mr|Mrs|Ms|Mx|Miss|Sir|Madam|Rabbi|Sheikh|Pastor|Judge)\.?[ \t]+")
_RELATION_CUE = re.compile(r"\b(?:[Mm]y|[Oo]ur)[ \t]+(?:" + _RELATIONS + r")\b[ \t,]*(?:(?:is|was|named|called)[ \t]+)?")
_VERB_CUE = re.compile(r"(?i)\b(?:told|asked|emailed|e-mailed|messaged|called|texted|thanked|met|met with|spoke to|spoke with|talked to|"
                       r"talked with|worked with|working with|collaborated with|collaborating with|thanks to|cc|introduced me to|"
                       r"reports to|reported to|(?:his|her|their|the) name (?:is|was))[ \t]+")
_GREETING_CUE = re.compile(r"(?m)^[ \t]*(?:Dear|Hi|Hello|Hey)[ \t]+")
_SIGNOFF = re.compile(r"(?im)^(?P<cue>[ \t]*(?:best(?: regards)?|kind regards|warm regards|regards|cheers|thanks|thank you|sincerely|"
                      r"yours(?: sincerely| truly)?|warmly)[ \t]*[,.!]?[ \t]*\n[ \t]*)(?P<rest>[^\n]{1,60})$")


def _is_name_token(token):
    word = token.rstrip(",.;:!?)\"'’”")
    if not word or word[0] in "[(<\"'‘“":
        return False
    if word in _NOT_NAMES:
        return False
    first = word[0]
    if not (first.isalpha() and first.isupper()):
        return False
    letters = [c for c in word if c.isalpha()]
    if len(letters) > 1 and all(c.isupper() for c in letters):      # GC-MS, NASA: an acronym, not a name
        return False
    return all(c.isalnum() or c in "'’-." for c in word)


def _consume_name(rest, max_tokens=3):
    """How many characters at the start of `rest` are a person's name (1 to 3 capitalised words)? 0 if none."""
    end, count = 0, 0
    for m in _TOKEN.finditer(rest):
        if count >= max_tokens or rest[end:m.start()].strip() != "" or "\n" in rest[end:m.start()]:
            break
        if not _is_name_token(m.group(0)):
            break
        stripped = m.group(0).rstrip(",.;:!?)\"'’”")
        end = m.start() + len(stripped)
        count += 1
        if stripped != m.group(0):      # trailing punctuation ends the name
            break
    return end


def _redact_after_cue(text, cue_re, keep_cue, counter):
    out, pos = [], 0
    for m in cue_re.finditer(text):
        if m.start() < pos:
            continue
        size = _consume_name(text[m.end():m.end() + 120])
        if not size:
            continue
        out.append(text[pos:m.start()])
        out.append((m.group(0).rstrip() + " [person]") if keep_cue else "[person]")
        pos = m.end() + size
        counter["person"] += 1
    out.append(text[pos:])
    return "".join(out)


def _signoff_sub(counter):
    def repl(m):
        rest = m.group("rest")
        size = _consume_name(rest)
        if size and rest[size:].strip() == "":
            counter["person"] += 1
            return m.group("cue") + "[person]"
        return m.group(0)
    return repl


# --------------------------------------------------------------------------------------------- sensitive sentences
_FIRST_PERSON = re.compile(r"(?:\bI\b|\bI['’](?:m|ve|d|ll)\b|(?i:\b(?:me|my|mine|myself|we|our|ours|us)\b))")
_SENSITIVE_TERMS = re.compile(r"(?i)\b(?:"
    r"diagnos\w*|cancer|tumou?r|diabet\w*|depress\w*|anxiety|bipolar|schizo\w*|adhd|autis\w*|pregnan\w*|miscarriage|medicat\w*|"
    r"prescri\w+|therap(?:y|ist)|psychiatr\w*|chemo\w*|surgery|surgeon|disease|illness|disorder|allerg\w*|celiac|coeliac|hiv|aids|"
    r"anti-?depress\w*|antipsychotic\w*|adderall|ritalin|prozac|"
    r"disabilit\w*|disabled|chronic|symptom\w*|hospital\w*|mental health|addict\w*|rehab|sober|"
    r"salary|salaries|income|mortgage|debt\w*|loan\w*|bankrupt\w*|credit score|tax return|net worth|savings|paycheck|payroll|"
    r"stock options|overdraft|"
    r"vote\w*|voting|election|republican|democrat\w*|labou?r party|likud|conservative party|liberal party|green party|"
    r"political part\w*|left-wing|right-wing|trump|biden|netanyahu|protest\w*|activis\w*|"
    r"religio\w*|church|mosque|synagogue|temple|pray\w*|faith|christian|muslim|jewish|hindu|buddhist|atheis\w*|agnostic|kosher|"
    r"halal|shabbat|ramadan|bible|quran|torah|"
    r"gay|lesbian|bisexual|transgender|queer|lgbt\w*|sexual orientation|ethnic\w*|racial|immigra\w*|visa status|asylum|refugee"
    r")\b")
# CV-style fragments have no pronoun ("Diagnosed with ADHD. Treated for depression since 2019."): these phrasings mark a personal history.
_PERSONAL_CUE = re.compile(r"(?i)\b(?:diagnos(?:ed|is)|treated (?:for|with)|treatment (?:for|of)|suffer(?:s|ed|ing)? from|living with|survivor|"
                           r"history of|prescribed|on medication|in recovery|recovering from|struggl\w+ with|receiv\w+ (?:therapy|treatment))\b")
_SENTENCE = re.compile(r"[^.!?\n]+[.!?]*")


def contains_sensitive(text):
    """True when `text` mentions health, finance, politics, religion or similar. Used on short FACT texts, where no pronoun is expected."""
    return _SENSITIVE_TERMS.search(text) is not None


def _drop_sensitive(text, counter):
    def repl(m):
        s = m.group(0)
        if _SENSITIVE_TERMS.search(s) and (_FIRST_PERSON.search(s) or _PERSONAL_CUE.search(s)):
            counter["sensitive"] += 1
            return ""
        return s
    return _SENTENCE.sub(repl, text)


# --------------------------------------------------------------------------------------------- public API
_MAX_PASSES = 5


def minimise_report(text, *, allow_sensitive=False):
    """Return (clean_text, counts) where counts says how many items of each kind were removed (never what they were).

    Runs to a fixpoint: removing one item can expose another ("@a@b": the second handle is only recognised once the
    first is replaced), so the filter repeats until nothing changes. The result is therefore idempotent.
    """
    if not isinstance(text, str):
        raise TypeError("text must be a string")
    total = Counter()
    current = text
    for _ in range(_MAX_PASSES):
        cleaned, counts = _single_pass(current, allow_sensitive)
        total.update(counts)
        if cleaned == current:
            break
        current = cleaned
    return current, dict(total)


def _single_pass(text, allow_sensitive):
    counter = Counter()
    t = _prepare(text)

    for pattern in _SECRET_PATTERNS[:2]:
        t, n = pattern.subn("[secret]", t)
        counter["secret"] += n
    t, n = _MAIL_HEADER.subn("", t)
    counter["header"] += n
    t, n = re.subn(r"(?<![\w'’.-])([^\W\d_][\w'’.-]*(?:[ \t]+[^\W\d_][\w'’.-]*){0,3})[ \t]*<\s*[^<>\s@]+@[^<>\s@]+\s*>", "[person]", t)   # Name <addr>
    counter["person"] += n
    t, n = _CONTACT_SCHEME.subn("[contact]", t)
    counter["contact"] += n
    t = _URL.sub(_url_sub, t)                      # links are counted at the end, from the placeholders this filter added
    t = _BARE_PERSONAL_URL.sub("[link]", t)
    for pattern in _SECRET_PATTERNS[2:]:
        t, n = pattern.subn("[secret]", t)
        counter["secret"] += n

    def opaque_sub(m):
        if re.search(r"\d", m.group(0)) and re.search(r"[A-Za-z]", m.group(0)):
            counter["secret"] += 1
            return "[secret]"
        return m.group(0)
    t = _OPAQUE_RUN.sub(opaque_sub, t)
    t, n = _ORCID.subn("[number]", t)
    counter["number"] += n
    t, n = _SSN.subn("[number]", t)
    counter["number"] += n
    t, n = _ID_CUE.subn("[number]", t)
    counter["number"] += n
    t, n = _IBAN.subn("[number]", t)
    counter["number"] += n

    def card_sub(m):
        # "130012 4111 1111 1111 1111" or "2 4111 ..." must not hide the card behind a neighbouring number: try every window of whole
        # digit groups (13-19 digits, Luhn-valid), longest first, from each start. At most 19 groups per start, so linear in the text.
        run = m.group(0)
        groups = [g.span() for g in _DIGITS.finditer(run)]
        out, pos, i = [], 0, 0
        while i < len(groups):
            digits, best = "", None
            for j in range(i, len(groups)):
                digits += run[groups[j][0]:groups[j][1]]
                if len(digits) > 19:
                    break
                if len(digits) >= 13 and _luhn_ok(digits):
                    best = j
            if best is None:
                i += 1
                continue
            out.append(run[pos:groups[i][0]])
            out.append("[number]")
            pos, i = groups[best][1], best + 1
            counter["number"] += 1
        out.append(run[pos:])
        return "".join(out)
    t = _CARD.sub(card_sub, t)

    t, n = _EMAIL.subn("[email]", t)
    counter["email"] += n
    t, n = _EMAIL_OBFUSCATED.subn("[email]", t)
    counter["email"] += n

    def phone_sub(m):
        digits = re.sub(r"\D", "", m.group(0))
        if 9 <= len(digits) <= 15:
            counter["phone"] += 1
            return "[phone]"
        return m.group(0)
    for pattern in _PHONE_PATTERNS:
        t = pattern.sub(phone_sub, t)

    for pattern in _ADDRESS_PATTERNS:
        t, n = pattern.subn("[address]", t)
        counter["address"] += n

    def ip_sub(m):
        if _VERSION_BEFORE.search(m.string[max(0, m.start() - 12):m.start()]):      # "version 1.2.3.4" is not an address
            return m.group(0)
        if all(0 <= int(p) <= 255 for p in m.group(0).split(".")):
            counter["ip"] += 1
            return "[ip]"
        return m.group(0)
    t = _IPV4.sub(ip_sub, t)

    t, n = _HANDLE.subn("[handle]", t)
    counter["handle"] += n

    t = _redact_after_cue(t, _HONORIFIC_CUE, False, counter)
    t = _redact_after_cue(t, _RELATION_CUE, True, counter)
    t = _redact_after_cue(t, _VERB_CUE, True, counter)
    t = _redact_after_cue(t, _GREETING_CUE, False, counter)
    t = _SIGNOFF.sub(_signoff_sub(counter), t)
    t, n = _NAME_DEGREE.subn("[person]", t)
    counter["person"] += n

    if not allow_sensitive:
        t = _drop_sensitive(t, counter)

    t = "\n".join(re.sub(r"[ \t]{2,}", " ", line).strip(" \t") for line in t.split("\n"))
    t = re.sub(r"\n{3,}", "\n\n", t).strip()
    counter["link"] = max(0, t.count("[link]") - _prepare(text).count("[link]"))   # placeholders already in the input are not ours
    return t, {k: v for k, v in counter.items() if v}


def minimise(text, *, allow_sensitive=False):
    """The cleaned text only. Use minimise_report() when the caller also wants the counts."""
    return minimise_report(text, allow_sensitive=allow_sensitive)[0]
