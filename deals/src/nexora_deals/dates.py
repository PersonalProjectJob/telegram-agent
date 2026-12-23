"""Read end dates that a source states only in its text.

Principle: wording that speaks of an end must yield one clear day. When it does not, the
caller is told so and drops the offer, instead of publishing it as "not announced".
"""
import re
from datetime import date

MONTHS = ('january february march april may june july august september october november '
          'december').split()
_MONTH = r'(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]{0,6}'
_DAY = r'\d{1,2}(?:st|nd|rd|th)?'
_DATE = (rf'(?:\b\d{{4}}-\d\d-\d\d\b|\b{_MONTH} {_DAY}\b(?:,? \d{{4}}\b)?|'
         rf'\b{_DAY} (?:of )?{_MONTH}\b(?:,? \d{{4}}\b)?|\b\d{{1,2}}/\d{{1,2}}(?:/(?:\d{{4}}|\d\d))?\b(?!/|"|-[a-z]|'
         r' (?:zip|sleeves?|inch|cup|cut|length|size|pound|lb|carat|ct)\b)|'
         r'\b\d{1,2}[-.]\d{1,2}[-.](?:\d{4}|\d\d)\b)')
_TO = r'\s?(?:-|to|through|thru|until|till|and|&)\s?'
_CUE = (r'\b(?:ends|ending|ended|expires?|expiring|expiration|expiry|deadline|through|thru|until|till|valid|'
        r'exp|end date|closes|runs|last day|(?:will|to|must|sales?|offers?|deals?|promotions?) end)\b')
END_WORDS = re.compile(_CUE + r'|\b(?:good|by|before|only)\b', re.I)
_DATED = re.compile(rf'{_CUE}(.{{0,60}}?)({_DATE})', re.I)
# "by" also introduces brands, so the date must follow at once; "Dec 20 only" is its own end.
_DATED_BY = re.compile(rf'\b(?:by|before|prior to|later than) (?:\w+day,? )?({_DATE})', re.I)
_DATE_ONLY = re.compile(rf'({_DATE}) only\b', re.I)
# These always speak of an end, with or without a date.
_ENDS = re.compile(
    r'\b(?:ends|expires?|expiring|deadline|(?:will|sales?|offers?|deals?|promotions?) end)\b'
    r'(?! \d+ (?:days?|weeks?|months?) (?:after|from))|\bending (?:soon|today|tonight|in|on|this|next)\b|'
    r'\b(?:today|tonight|one day|\d+ (?:hours|days)|(?:this )?week(?:end)?|(?:mon|tues|wednes|thurs|fri|satur|sun)day) only\b|'
    r'\btonight\b|\blast (?:day|chance)\b|'
    r'\b(?:by|before) (?:the end of|midnight|tomorrow)\b|'  # "by Christmas" is about delivery
    r'\b(?:through|thru|until|till)\b (?:the )?(?:end of|midnight|noon|today|tomorrow|this|next|weekend|\d+(?:st|nd|rd|th)\b|'
    r'black friday|cyber|(?:january|february|march|april|may|june|july|august|september|october|'
    r'november|december)\b|(?:mon|tues|wednes|thurs|fri|satur|sun)day|christmas|new year|easter|thanksgiving|labor|memorial)', re.I)
_OFFER = r'\b(?:offer|deal|sale|promotion|promo|coupon|code|discount)s?\b[^.]{0,25}?'
UNKNOWN_END = re.compile(
    r"(?:not|n't) (?:sure|know|certain) (?:exactly )?when\b.{0,40}\b(?:ends?|expires?)\b|"
    r'\b(?:unclear|unsure) when\b.{0,40}\b(?:ends?|expires?)\b|\buntil further notice\b|'
    + _OFFER + r"\b(?:does not|doesn't) (?:expire|have an? (?:\w+ )?(?:end|ending|expiration|expiry) date)|"
    + _OFFER + r'\b(?:is|are) ongoing\b|'
    + _OFFER + r'\bhas no (?:\w+ )?(?:end|ending|expiration|expiry) date', re.I)


def plain(text):
    """Unify dashes, quotes and dotted abbreviations so that a dot means a sentence end."""
    text = text.translate(str.maketrans('\u2019\u2018\u201c\u201d\u2013\u2014\xa0', '\'\'""-- '))
    text = re.sub(r'\b([ap])\.\s?m\b\.?', r'\1m', text, flags=re.I)
    text = re.sub(r'\b(exp)\.', r'\1', text, flags=re.I)
    return re.sub(rf'\b({_MONTH})\.(?= ?\d)', r'\1', text, flags=re.I)


def _read(text, near):
    """One matched date text as a day; None when it does not exist or its year is unclear."""
    iso = re.fullmatch(r'(\d{4})-(\d\d)-(\d\d)', text)
    slash = re.fullmatch(r'(\d{1,2})[/.-](\d{1,2})(?:[/.-](\d+))?', text)
    if iso:
        year, month, day = map(int, iso.groups())
    elif slash:
        month, day, year = int(slash[1]), int(slash[2]), int(slash[3] or 0)
        year += 2000 if 0 < year < 100 else 0
    else:
        word = re.search(r'[a-z]{3,9}', re.sub(r'\d+(?:st|nd|rd|th)|\bof\b', ' ', text.lower()))[0]
        month = next((index for index, name in enumerate(MONTHS, 1)
                      if name.startswith(word) or word == 'sept' and index == 9), 0)
        numbers = [int(number) for number in re.findall(r'\d+', text)]
        day, year = numbers[0], numbers[1] if len(numbers) > 1 else 0
    try:
        if year:
            return date(year, month, day)
        options = [date(near.year + step, month, day) for step in (-1, 0, 1)] if near else []
    except ValueError:
        return None
    options = [option for option in options if -30 <= (option - near).days <= 150]
    return options[0] if len(options) == 1 else None


def find_date(quote, near):
    """Read the one date in a quote; None for none, several, or a range."""
    quote = plain(quote)
    if re.search(rf'{_MONTH} {_DAY}{_TO}{_DAY}\b(?!/)', quote, re.I):
        return None
    days = {_read(found, near) for found in re.findall(_DATE, quote, re.I)}
    return days.pop() if len(days) == 1 else None


def stated_end(text, near):
    """Return (last day or None, True when an end is stated but cannot be read)."""
    text = plain(text)
    # A range ends on its second day: "Dec 1-24", "12/1 - 12/24", "December 1 to January 3".
    text = re.sub(rf'({_DATE}){_TO}(?={_DATE})', ' until ', text, flags=re.I)
    text = re.sub(rf'\b({_MONTH}) {_DAY}{_TO}({_DAY})\b(?!/)', r' until \1 \2', text, flags=re.I)
    days, unclear = set(), False
    for part in re.split(r'(?<=[.!?])\s+|\n', text):
        found = [match[2] for match in _DATED.finditer(part)] + _DATED_BY.findall(part) \
            + _DATE_ONLY.findall(part)
        days |= {_read(item, near) for item in found}
        unclear |= not found and bool(_ENDS.search(part)) and not UNKNOWN_END.search(part)
    if len(days) == 1 and None not in days:
        return days.pop(), False
    return None, bool(days) or unclear
