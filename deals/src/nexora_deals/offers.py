"""Guideline v1.0 rows: discount parsing, building and independent validation."""
import math
import re
from datetime import date, datetime, timedelta, timezone

from .places import STATES

KEYS = ('deal_id business title description availability discount_type discount_value '
        'discount_label code image_key industry starts_at ends_at source_url source_name '
        'external_id fetched_at').split()
BUSINESS = ('name street city state zip country longitude latitude logo_url opening_date '
            'directory_only').split()
BENEFIT = re.compile(r'\d\s*%|\$\s*\d|\bfree\b|\bbogo\b|\bbuy (one|\d)|\bhalf (off|price)\b', re.I)


def full_code(code):
    """True for a complete code; dots, stars, hashes and XXX are how sites mask one."""
    return bool(re.fullmatch(r'[A-Za-z0-9][\w%&+-]{2,39}', code)) and not re.search(r'xxx|--|__', code, re.I)


CAP = re.compile(  # a cap changes what the number is worth
    r'\bmax(?:imum)?\b[^.]{0,25}(?:discount|savings?|\boff\b|\$)|\bcapped\b|\bup to \$[\d.,]+ (?:value|max)|'
    r'(?:discount|savings?|\boff\b)[^.]{0,25}(?:\bmax(?:imum)?\b|up to \$)', re.I)


def discount(title, terms=''):
    """Return (type, value, label). Anything one number would misstate stays text."""
    percents = set(re.findall(r'(\d+(?:\.\d+)?)\s*%', title))
    amounts = re.findall(r'\$\s*([\d,]+(?:\.\d+)?)\s+off\b', title, re.I)
    vague = re.search(r'\bup to\b|\bfrom \$?\d|\bstarting\b|\bas low as\b|\boff or more\b|\bbuy\b|\bbogo\b|\bfree\b|'
                      r'\bcash ?back\b|\bgift card|\bplus\b|\+\s*\$|\d\s*(?:-|–|to)\s*\$?\d+\s*%?\s*off',
                      title, re.I) or re.search(
        r'\b(?:as much as|at least|over|under|more than|less than|nearly|almost|about|around)\s+'
        r'(?:\d+(?:\.\d+)?\s*%|\$\s*[\d,.]+\s+off)|\b(?:second|2nd|third|3rd|another)\b',
        title, re.I) or CAP.search(title) or CAP.search(terms)
    if not vague and len(percents) == 1 and not amounts:
        value = float(next(iter(percents)))
        if 0 < value <= 100 and re.search(r'%\s*(?:off|discount)\b', title, re.I):
            return 'percent', int(value) if value.is_integer() else value, ''
    if not vague and not percents and len(amounts) == 1:
        value = float(amounts[0].replace(',', ''))
        if value > 0:
            return 'amount', int(value) if value.is_integer() else value, ''
    return 'text', '', title


def build(offer, place, industry, logo, today):
    kind, value, label = discount(offer['title'], ' '.join(offer['terms']))
    notes = [offer['title'].rstrip('.') + '.']
    notes += [term.rstrip('.') + '.' for term in offer['terms']]
    if offer['code'] and offer['code'] not in ' '.join(notes):
        notes.append(f'Use code {offer["code"]} at checkout.')
    if offer['hidden_code']:
        notes.append('Get code on source page.')
    if not offer['ends']:
        notes.append('End date not announced by the source.')
    business = {'name': offer['merchant']}
    for key in ('street', 'city', 'state', 'zip'):
        if place.get(key):
            business[key] = place[key]
    business.update(country='US', longitude=place['longitude'], latitude=place['latitude'])
    if logo:
        business['logo_url'] = logo
    return {'deal_id': '', 'business': business, 'title': offer['title'],
            'description': ' '.join(notes), 'availability': offer['availability'],
            'discount_type': kind, 'discount_value': value, 'discount_label': label,
            'code': offer['code'], 'image_key': '', 'industry': industry,
            'starts_at': (offer['starts'] or today).isoformat(),
            'ends_at': offer['ends'].isoformat() if offer['ends'] else '',
            'source_url': offer['url'], 'source_name': offer['source_name'],
            'external_id': offer['id'], 'fetched_at': offer['fetched_at']}


def _day(value):
    try:
        return date.fromisoformat(value) if re.fullmatch(r'\d{4}-\d\d-\d\d', value) else None
    except (TypeError, ValueError):
        return None


def validate(row, codes, today, min_days=3, grand_opening=False):
    """List every rule the row breaks; an empty list means it may be exported."""
    if not isinstance(row, dict) or set(row) != set(KEYS):
        return ['top-level keys differ from the 17 required']
    bad, place = [], row['business']
    if not isinstance(place, dict) or set(place) - set(BUSINESS):
        return ['business has unexpected fields']
    for key in KEYS:
        if key not in ('business', 'discount_value') and not isinstance(row[key], str):
            return [f'{key} must be a string']
    for key in 'title description industry starts_at source_url source_name external_id fetched_at'.split():
        if not row[key].strip():
            bad.append(f'{key} is empty')
    if row['deal_id'] or row['image_key']:
        bad.append('deal_id and image_key must be empty for new offers')
    kind, value, label = row['discount_type'], row['discount_value'], row['discount_label']
    if kind in ('percent', 'amount'):
        number = isinstance(value, (int, float)) and not isinstance(value, bool)
        if not number or not math.isfinite(value) or value <= 0 or (kind == 'percent' and value > 100):
            bad.append('discount_value out of range')
        if label:
            bad.append('discount_label must be empty for a numeric discount')
    elif kind != 'text' or value != '' or not label.strip():
        bad.append('discount type, value and label disagree')
    if row['industry'] not in codes:
        bad.append('industry is not in the whitelist')
    if not re.match(r'https?://[^/\s]+\.[^/\s]+', row['source_url']):
        bad.append('source_url is not a web link')
    if row['code'] and not full_code(row['code']):
        bad.append('code looks masked or incomplete')
    try:
        seen = datetime.strptime(row['fetched_at'], '%Y-%m-%dT%H:%M:%SZ')
        if seen.replace(tzinfo=timezone.utc) > datetime.now(timezone.utc) + timedelta(minutes=5):
            bad.append('fetched_at is in the future')
    except ValueError:
        bad.append('fetched_at is not UTC ISO 8601')
    start, end = _day(row['starts_at']), _day(row['ends_at'])
    if not start:
        bad.append('starts_at is not a date')
    elif start > today and not grand_opening:
        bad.append('offer has not started')
    if row['ends_at']:
        if not end:
            bad.append('ends_at is not a date')
        elif end < today + timedelta(days=max(0, min_days)):
            bad.append('expired or expires too soon')
        elif start and end < start:
            bad.append('ends before it starts')
    return bad + _location(place, grand_opening)


def _location(place, grand_opening):
    bad = []
    if not str(place.get('name', '')).strip():
        bad.append('business name is empty')
    if any(value in ('', None) for value in place.values()):
        bad.append('unknown business fields must be omitted')
    if 'zip' in place and not re.fullmatch(r'\d{5}', str(place['zip'])):
        bad.append('zip is not five digits')
    if 'opening_date' in place and (not grand_opening or not _day(place['opening_date'])):
        bad.append('opening_date is only for Grand Opening and must be a date')
    if 'directory_only' in place:
        if place['directory_only'] is not True or grand_opening or 'zip' not in place:
            bad.append('directory_only needs true, a verified zip and no local opening')
        return bad
    if place.get('country') != 'US' or (
            'state' in place and place['state'] not in STATES.values()):
        bad.append('not a US location')
    if not (place.get('street') and place.get('zip')) and not (place.get('city') and place.get('state')):
        bad.append('needs street and zip, or city and state')
    if grand_opening and not (place.get('street') and place.get('city') and place.get('state')):
        bad.append('Grand Opening needs the address of the new location')
    lon, lat = place.get('longitude'), place.get('latitude')
    if not all(isinstance(at, (int, float)) and not isinstance(at, bool) for at in (lon, lat)):
        bad.append('coordinates must be numbers')
    elif not (17 < lat < 72 and -180 < lon < -64):
        bad.append('coordinates are outside the US')
    return bad
