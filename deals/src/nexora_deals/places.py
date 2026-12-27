"""Verified US headquarters for merchants: operator registry, then Wikidata + US Census.

Everything returned carries evidence. No match means no location, and the caller
rejects the offer: an address, ZIP or coordinate is never guessed.
"""
import json
import re
import urllib.parse

from .fetch import FetchError

STATES = dict(pair.split(':') for pair in (
    'Alabama:AL|Alaska:AK|Arizona:AZ|Arkansas:AR|California:CA|Colorado:CO|Connecticut:CT|'
    'Delaware:DE|District of Columbia:DC|Florida:FL|Georgia:GA|Hawaii:HI|Idaho:ID|Illinois:IL|'
    'Indiana:IN|Iowa:IA|Kansas:KS|Kentucky:KY|Louisiana:LA|Maine:ME|Maryland:MD|'
    'Massachusetts:MA|Michigan:MI|Minnesota:MN|Mississippi:MS|Missouri:MO|Montana:MT|'
    'Nebraska:NE|Nevada:NV|New Hampshire:NH|New Jersey:NJ|New Mexico:NM|New York:NY|'
    'North Carolina:NC|North Dakota:ND|Ohio:OH|Oklahoma:OK|Oregon:OR|Pennsylvania:PA|'
    'Rhode Island:RI|South Carolina:SC|South Dakota:SD|Tennessee:TN|Texas:TX|Utah:UT|'
    'Vermont:VT|Virginia:VA|Washington:WA|West Virginia:WV|Wisconsin:WI|Wyoming:WY').split('|'))

# Two light queries: resolving states inside the first one times out on the server.
QUERY = '''SELECT ?key ?i ?iLabel ?site ?hq ?hqLabel ?street ?zip ?c ?rank WHERE {
 %s
 ?i wdt:P856 ?site ; p:P159 ?s . ?s ps:P159 ?hq ; wikibase:rank ?rank .
 FILTER(?rank != wikibase:DeprecatedRank)
 FILTER NOT EXISTS { ?s pq:P582 ?end } FILTER NOT EXISTS { ?i wdt:P576 ?gone }
 ?hq wdt:P17 wd:Q30 ; wdt:P625 ?c .
 OPTIONAL { ?s pq:P6375 ?street } OPTIONAL { ?s pq:P281 ?zip }
 SERVICE wikibase:label { bd:serviceParam wikibase:language "en,mul" } }'''
BY_NAME = 'VALUES ?name { %s } ?i rdfs:label|skos:altLabel ?name . BIND(STR(?name) AS ?key)'
BY_SITE = 'VALUES ?url { %s } ?i wdt:P856 ?url . BIND(STR(?url) AS ?key)'
STATE_QUERY = '''SELECT ?hq ?st ?stLabel WHERE { VALUES ?hq { %s }
 ?hq wdt:P131* ?st . ?st wdt:P31 wd:Q35657 .
 SERVICE wikibase:label { bd:serviceParam wikibase:language "en,mul" } }'''

CITY_QUERY = '''SELECT DISTINCT ?i ?c WHERE { ?i rdfs:label %s ; wdt:P17 wd:Q30 ; wdt:P1082 ?people ;
 wdt:P625 ?c ; wdt:P131* ?st . ?st wdt:P31 wd:Q35657 ; rdfs:label %s .
 FILTER NOT EXISTS { ?i wdt:P31 wd:Q47168 } }'''


def norm(name):
    name = re.sub(r"['’`.]", '', re.sub(r'(?<=\w)\+', ' plus ', name.lower()).replace('&', ' and '))
    short = re.sub(r'\b(inc|llc|corp|corporation|company|co|stores?|com|the)\b', ' ', name)
    return re.sub(r'[^a-z0-9]+', '', short) or re.sub(r'[^a-z0-9]+', '', name)


def host(url):
    name = urllib.parse.urlsplit(url if '//' in url else '//' + url).netloc.lower()
    return name.removeprefix('www.')


def _point(text):
    found = re.fullmatch(r'Point\((-?[\d.]+) (-?[\d.]+)\)', text)
    return (float(found[1]), float(found[2])) if found else None


def pick(rows, name, domain, curated=False):
    """Choose the single current headquarters for a merchant, or None when ambiguous.

    `curated`: a person mapped this shop to the company in merchants.md, so the company may use
    another website than the shop (gap.com and gapinc.com). The company name must still agree."""
    wanted = norm(name)
    core = norm(host(domain).rsplit('.', 1)[0]) if domain else wanted
    good = []
    for row in rows:
        site = norm(host(row['site']).rsplit('.', 1)[0])
        same_site = host(row['site']) == host(domain) if domain else site == wanted
        # Domain and name must both agree, so a defunct sibling brand sharing the
        # parent's website cannot supply its address.
        if (same_site or curated) and norm(row['iLabel']) in (wanted, core) and row['hq'] != row['st']:
            good.append(row)
    preferred = [row for row in good if row['rank'].endswith('PreferredRank')]
    good = preferred or good
    if len({(row['hqLabel'], row['stLabel']) for row in good}) != 1:
        return None
    return max(good, key=lambda row: (bool(row.get('street')), bool(row.get('zip'))))


class Places:
    def __init__(self, client, registry=(), log=print, aliases=None):
        self.aliases = aliases or {}
        self.client, self.log, self.failed = client, log, set()
        self.registry = {norm(item['name']): item for item in registry}
        self.found, self.domains = {}, {}

    def lookup(self, merchants):
        """Resolve [(name, domain-or-empty)] in batches; results land in self.found."""
        todo = []
        for name, domain in merchants:
            key = norm(name)
            learned = domain and not self.domains.get(key)
            if key in self.found and (self.found[key] or not learned):
                continue
            self.found[key], self.domains[key] = None, domain  # a new domain earns a retry
            if key in self.registry:
                item = self.registry[key]
                self.found[key] = self._finish(
                    item['name'], item['domain'], item.get('street', ''), item['city'],
                    item['state'], item.get('zip', ''), None, item['address_source'])
            else:
                real = self.aliases.get(key, name).translate({0x2019: "'"})
                todo.append((name, real, domain))
        for start in range(0, len(todo), 25):
            self._wikidata(todo[start:start + 25])

    def _sparql(self, query):
        body = urllib.parse.urlencode({'query': query, 'format': 'json'}).encode()
        reply = json.loads(self.client.api('https://query.wikidata.org/sparql', data=body)[2])
        try:
            return [{key: cell['value'] for key, cell in item.items()}
                    for item in reply['results']['bindings']]
        except (KeyError, TypeError, AttributeError):
            raise FetchError('Wikidata: unexpected reply') from None

    def _wikidata(self, batch):
        names = ' '.join(json.dumps(name, ensure_ascii=False) + tag for _, name, _ in batch
                         for tag in ('@en', '@mul'))
        urls = ' '.join(f'<{scheme}://{www}{host(domain)}{end}>' for _, _, domain in batch if domain
                        and re.fullmatch(r'[a-z0-9.-]+', host(domain))
                        for scheme in ('https', 'http') for www in ('www.', '') for end in ('/', ''))
        try:
            rows = self._sparql(QUERY % (BY_NAME % names))
            if urls:
                rows += self._sparql(QUERY % (BY_SITE % urls))
            places = {row['hq'] for row in rows}
            states = {row['hq']: row for row in self._sparql(STATE_QUERY % ' '.join(
                f'<{place}>' for place in sorted(places)))} if places else {}
        except (FetchError, ValueError) as error:
            self.failed |= {norm(name) for name, _, _ in batch}
            self.log(f'headquarters lookup failed for {len(batch)} merchants: {error}')
            return
        rows = [{**row, 'st': states[row['hq']]['st'], 'stLabel': states[row['hq']]['stLabel']}
                for row in rows if row['hq'] in states]
        for name, real, domain in batch:
            urls = {host(domain)} if domain else set()
            mine = [row for row in rows if row['key'] == real or
                    (row['key'].startswith('http') and host(row['key']) in urls)]
            row = pick(mine, real, domain, norm(name) in self.aliases)
            state = STATES.get(row['stLabel']) if row else None
            if state:
                self.found[norm(name)] = self._finish(
                    name, domain or host(row['site']), row.get('street', ''),
                    row['hqLabel'], state, row.get('zip', ''), _point(row['c']), row['i'])

    def _finish(self, name, domain, street, city, state, postcode, centroid, source):
        city = {'New York City': 'New York'}.get(city, city)
        postcode = postcode[:5] if re.fullmatch(r'\d{5}(-\d{4})?', postcode) else ''
        place = {'name': name, 'domain': host(domain), 'city': city, 'state': state,
                 'address_source': source, 'geocode': 'city_centroid', 'geocode_source': source}
        point = centroid
        if street:
            full = street if re.search(r'\b\d{5}\b', street.split(',', 1)[-1]) and ',' in street \
                else f'{street}, {city}, {state} {postcode}'
            match = self._census(full.strip(), state)
            street = street.split(',')[0].strip()
            if match:
                point = match['point']
                place.update(city=match['city'], geocode='street',
                             geocode_source='US Census geocoder', street=street, zip=match['zip'])
            elif postcode and not city.endswith('County'):
                place.update(street=street, zip=postcode)
        if point is None or place['city'].endswith('County'):
            return None
        place['longitude'], place['latitude'] = round(point[0], 6), round(point[1], 6)
        return place

    def city_point(self, city, state):
        """Centre of a named US city, or None unless exactly one place matches."""
        name = next(key for key, code in STATES.items() if code == state)
        try:
            rows = self._sparql(CITY_QUERY % (json.dumps(city) + '@en', json.dumps(name) + '@en'))
        except (FetchError, ValueError):
            return None
        points = {row['i']: _point(row['c']) for row in rows}
        return points.popitem()[1] if len(points) == 1 else None

    def _census(self, address, state):
        query = urllib.parse.urlencode(
            {'address': address, 'benchmark': 'Public_AR_Current', 'format': 'json'})
        try:
            reply = json.loads(self.client.api(
                'https://geocoding.geo.census.gov/geocoder/locations/onelineaddress?' + query)[2])
            found = reply['result']['addressMatches']
        except (FetchError, ValueError, KeyError, TypeError):
            return None  # falls back to the approximate, clearly labelled centroid
        matches = [item for item in found
                   if item['addressComponents']['state'] == state]
        if len(matches) != 1:
            return None
        parts, at = matches[0]['addressComponents'], matches[0]['coordinates']
        return {'point': (at['x'], at['y']), 'city': parts['city'].title(), 'zip': parts['zip']}


class Logos:
    """Favicon by verified domain; the service answers 404 when it has no real icon."""

    def __init__(self, client):
        self.client, self.seen = client, {}

    def url(self, domain):
        if domain not in self.seen:
            link = f'https://www.google.com/s2/favicons?domain={domain}&sz=128'
            try:
                status, kind, body = self.client.api(link, accept='image/*')
                usable = status == 200 and kind.startswith('image/') and len(body) > 100
            except FetchError:
                usable = False
            self.seen[domain] = link if usable else ''
        return self.seen[domain]
