"""Tier 2 source readers. Each yields batches of offers observed on the actual page.

A candidate dict: source, source_name, id, merchant, domain, title, terms, code,
hidden_code, url, starts, ends, checked, category, availability, fetched_at.
`ends` is None when the source publishes no end date; ValueError means unreadable.
"""
import hashlib
import html
import json
import re
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from .dates import UNKNOWN_END, plain, stated_end
from .fetch import Blocked, FetchError
from . import offers
from .places import norm

EASTERN = ZoneInfo('America/New_York')
BATCH = 10
# The source's own testing claims and guesses must not be repeated as ours.
_CHECK = r'(?:tested|checked|verified|tried|confirmed)'
_TEAM = r'(?:we|i|(?:our |\w+ )?(?:team|editors?|staff|testers?|experts?))'
OPINION = re.compile(
    rf"\b{_TEAM}\b.{{0,40}}\b(?:{_CHECK}|expect|think|believe|found|sure|unsure|know when|recommend|noticed|"
    rf"love)\b|\b{_CHECK}\b.{{0,40}}\b(?:by us|ourselves|myself|by {_TEAM})\b|"
    rf'\b(?:hand|expert)[- ]tested\b|^(?:last )?{_CHECK} (?:and|today|on|by|working|\d)|'
    rf'\b(?:code|coupon|offer|deal)s? (?:has been |was |is )?{_CHECK}\b|\bunclear when\b', re.I)
# Conditions a shopper must meet also say "verified"; dropping one would hide a restriction.
CONDITION = re.compile(r'\b(?:must|requires?|required|need|only|eligib\w*|through|via|military|students?|'
                       r'teachers?|members?|status|id\.me)\b', re.I)


def utc_now():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def text_of(fragment):
    clean = re.sub(r'<(script|style|svg)\b.*?</\1>', ' ', fragment, flags=re.S)
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', clean))).strip()


def without_opinions(text):
    text = re.sub(r'\[([^\]]+)\]\(https?://[^)\s]+\)', r'\1', text.replace('\u2019', "'"))
    return ' '.join(part for part in re.split(r'(?<=[.!?])\s+', text)
                    if CONDITION.search(part) or not OPINION.search(part))


def us_date(stamp):
    if re.fullmatch(r'\d{4}-\d\d-\d\d', stamp):
        return date.fromisoformat(stamp)
    return datetime.fromisoformat(stamp.replace('Z', '+00:00')).astimezone(EASTERN).date()


def us_end_date(stamp):
    """Last valid day. Ends shortly after midnight Eastern belong to the day before
    (midnight Pacific is 3 am Eastern)."""
    if re.fullmatch(r'\d{4}-\d\d-\d\d', stamp):
        return date.fromisoformat(stamp)
    moment = datetime.fromisoformat(stamp.replace('Z', '+00:00')).astimezone(EASTERN)
    return (moment - timedelta(hours=3, seconds=1)).date() if moment.hour <= 3 else moment.date()


def long_date(text):
    return datetime.strptime(text.strip(), '%B %d, %Y').date()


def ld_json(page):
    for raw in re.findall(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', page, re.S):
        try:
            data = json.loads(raw)
        except ValueError:
            continue
        for item in data if isinstance(data, list) else [data]:
            if isinstance(item, dict):
                yield item


def availability(text, default=''):
    text = re.sub(r'\bin[- ]store pick-?up\b', 'online', text.lower())
    text = re.sub(r'\b(?:not (?:valid|available|redeemable|applicable|eligible)|excludes?|excluding|'
                  r'except|cannot be used)\b[^.;]{0,25}?\b(?:in[- ]stores?|online)\b', ' ', text)
    if re.search(r'\bonline only\b', text):
        return 'online'
    store = re.search(r'\bin[- ](?:stores?|studios?)\b', text)
    online = re.search(r'\bonline\b|\bsitewide\b|\bshipping\b', text)
    if store:
        return 'online and in store' if online else 'in_store'
    return 'online' if online else default


def shows(text, code):
    """True when the text holds this complete code, not just a part of a longer one."""
    return bool(re.search(rf'(?<![\w-]){re.escape(code)}(?![\w-])', text, re.I))


class Source:
    key = name = ''
    market = 'US'
    regular = True  # part of every run; others only when named with --sources

    def __init__(self, client, log):
        self.client, self.log, self.pages = client, log, 0

    def read(self, urls, budget):
        """Parse pages in batches; a bad page is logged, a refusal ends the source."""
        batch = []
        for count, url in enumerate(urls[:budget], 1):
            try:
                page = self.client.page(url)
                self.pages += 1
                batch += self.parse(page, url)
            except Blocked:
                raise
            except (FetchError, ValueError, KeyError, TypeError) as error:
                self.log(f'{self.key}: skipped {url}: {type(error).__name__}: {error}')
            if count % BATCH == 0:
                yield batch
                batch = []
        yield batch

    def confirm(self, offer):
        """In a browser: '' when the page visibly shows the code, else why the offer is dropped."""
        texts = getattr(self.client, 'texts', None)
        if texts is not None and offer['code'] and not shows(texts.get(offer['url'], ''), offer['code']):
            return 'code_not_shown_on_page'
        return ''

    def offer(self, text='', **fields):
        """`text` is everything the source says about the offer, when terms hold less."""
        text = text or ' '.join([fields['title'], *fields.get('terms', [])])
        stated, unclear = stated_end(text, fields['checked'])
        ends, checked = fields.get('ends'), fields['checked']
        # Wording like "not sure when it ends", or a day years away, marks a placeholder.
        if ends and ends >= checked and (UNKNOWN_END.search(plain(text)) or (ends - checked).days > 400):
            ends = None
        if stated:  # when page data and wording disagree, the earlier day is the safe one
            ends = min(ends, stated) if ends else stated
        fields['ends'] = ends
        fields['end_unclear'] = unclear and not ends
        fields['terms'] = [kept for kept in map(without_opinions, fields.get('terms', [])) if kept]
        return {'source': self.key, 'source_name': self.name, 'domain': '', 'code': '',
                'hidden_code': False, 'starts': None, 'ends': None, 'category': '',
                'availability': '', 'terms': [], 'fetched_at': utc_now(), **fields}


class TickedCodes(Source):
    key, name = 'tickedcodes', 'TickedCodes'
    home = 'https://tickedcodes.com'

    def batches(self, budget):
        sitemap = self.client.page(self.home + '/sitemap-0.xml')
        urls = sorted(set(re.findall(
            r'<loc>(https://tickedcodes\.com/coupons/[a-z0-9-]+/)</loc>', sitemap)))
        # More stores than budget: start further along each day so every store gets read.
        start = datetime.now(EASTERN).date().toordinal() * budget % max(1, len(urls))
        yield from self.read(urls[start:] + urls[:start], budget)

    def parse(self, page, url):
        slug = url.rstrip('/').rsplit('/', 1)[1]
        crumbs = next(item for item in ld_json(page) if item.get('@type') == 'BreadcrumbList')
        names = [entry['name'] for entry in crumbs['itemListElement']]
        checked = date.fromisoformat(
            re.search(r'<dt>Last checked</dt><dd><time datetime="([\d-]+)"', page)[1])
        site = re.search(r'Checked on ([a-z0-9.-]+\.[a-z]{2,})', page) or \
            re.search(r'was read on ([a-z0-9.-]+\.[a-z]{2,})', page)
        shared = {'merchant': names[-1], 'category': names[-2], 'url': url, 'checked': checked,
                  'domain': site[1] if site else ''}
        found = []

        def ends(text):
            return None if text in ('Not announced', '') else long_date(text)

        def add(title, terms, code, end):
            identity = code or norm(title)
            digest = hashlib.sha256(identity.encode()).hexdigest()[:12]
            found.append(self.offer(
                id=f'tickedcodes-{slug}-{digest}', title=title, terms=terms, code=code,
                ends=end, availability=availability(' '.join([title, *terms]),
                                                    'online' if code else ''), **shared))

        for block in re.findall(r'<article class="crow.*?</article>', page, re.S):
            code = re.search(r'<span class="crow-code">(.*?)</span>', block, re.S)
            title = re.search(r'<h\d class="crow-title">(.*?)</h\d>', block, re.S)
            copied = re.search(r'data-copy="([^"]*)"', block)
            if not (code and title and copied):
                continue
            code = text_of(code[1])
            if code != html.unescape(copied[1]) or not offers.full_code(code):
                continue  # masked or inconsistent: never publish a guessed code
            terms = {text_of(key): text_of(value) for key, value in re.findall(
                r'<dt>(.*?)</dt>\s*<dd>(.*?)</dd>', block, re.S)}
            end = ends(terms.pop('Ends', ''))
            add(text_of(title[1]), [f'{key}: {value}' for key, value in terms.items()], code, end)
        for table in re.findall(r'<table class="deals">(.*?)</table>', page, re.S):
            for row in re.findall(r'<tr>(<td.*?)</tr>', table, re.S):
                cells = [text_of(cell) for cell in re.findall(r'<td[^>]*>(.*?)</td>', row, re.S)]
                if len(cells) == 3:
                    words = {re.sub(r'(?<![.])[.]$|[,;:!)"\'\u201d]+[.]?$', '', word.lstrip('("\'\u201c'))
                             for word in re.findall(r'\bcode:? (\S+(?:\s+(?:\.{2,}|\*{2,}|\u2026))?)',
                                                    ' '.join(cells[:2]))}
                    printed = {word for word in words if len(word) > 3 and word[0].isupper()
                               and word == word.upper()}
                    if not all(map(offers.full_code, printed)):
                        continue  # masked
                    add(cells[0], [f'Condition: {cells[1]}'] if cells[1] else [],
                        printed.pop() if len(printed) == 1 else '', ends(cells[2]))
        return found


class CouponsCom(Source):
    key, name = 'coupons', 'Coupons.com'
    home = 'https://www.coupons.com'

    def batches(self, budget):
        slugs = []
        for path in ('/', '/coupon-codes'):  # popular stores first, then A-Z
            page = self.client.page(self.home + path)
            slugs += re.findall(r'href="/coupon-codes/([a-z0-9-]+)"', page)
        urls = [f'{self.home}/coupon-codes/{slug}' for slug in dict.fromkeys(slugs)]
        yield from self.read(urls, budget)

    def confirm(self, offer):
        """Read the code in the popup a visitor gets, without the click that opens the shop."""
        if not hasattr(self.client, 'popup') or not (offer['code'] or offer['hidden_code']):
            return ''
        page, number = offer['url'].split('#')[0], offer['id'].removeprefix('coupons-')
        try:
            text = self.client.popup(f'{page}#voucher-{number}', 'Code')
        except Blocked:
            raise
        except FetchError:
            text = ''
        if offer['code']:
            return '' if shows(text, offer['code']) else 'code_not_shown_on_page'
        shown = re.search(r'\n(\S+)\s*\nCopy\b', text)
        if shown and offers.full_code(shown[1]):
            offer.update(code=shown[1], hidden_code=False)
        return ''

    def parse(self, page, url):
        payload = ''.join(json.loads(f'"{part}"') for part in re.findall(
            r'self\.__next_f\.push\(\[1,"(.*?)"\]\)', page, re.S))
        decoder, seen, found = json.JSONDecoder(), set(), []
        path = url.removeprefix(self.home + '/')
        for spot in re.finditer(r'"voucher":(?=\{"idPool")', payload):
            item = decoder.raw_decode(payload, spot.end())[0]
            retailer = item.get('retailer') or {}
            # Pages also embed similar offers from other stores; keep this store only.
            if item['idPool'] in seen or not item.get('published') or \
                    (retailer.get('landingPage') or {}).get('url') != path:
                continue
            seen.add(item['idPool'])
            kind = item.get('voucherTypeName') or ''
            terms = text_of(item.get('termsAndConditions') or '')
            title = text_of(item['title']).replace('$$', '$')
            found.append(self.offer(
                id=f'coupons-{item["idPool"]}', merchant=retailer['name'], title=title,
                terms=[terms] if terms else [], code=item.get('code') or '',
                hidden_code=not item.get('code') and 'code' in kind.lower(),
                url=f'{url}#voucher-{item["idPool"]}',  # the exact offer, not only the store page
                starts=us_date(item['startTime']) if item.get('startTime') else None,
                ends=us_end_date(item['endTime']) if item.get('endTime') else None,
                checked=datetime.now(EASTERN).date(),  # listed as live when read
                availability=availability(title + ' ' + terms, 'online')))
        return found


class DealNews(Source):
    key, name = 'dealnews', 'DealNews'
    home = 'https://www.dealnews.com'
    card = re.compile(r'data-offer-url="(https://www\.dealnews\.com/[^"/]+/\d+\.html)"'
                      r'.{0,2500}?data-expired="0"\s+data-alert-params="([^"]*)"', re.S)

    def batches(self, budget):
        front = self.client.page(self.home + '/')
        sections = list(dict.fromkeys(re.findall(
            r'href="(?:https://www\.dealnews\.com)?(/c\d+/[A-Za-z-]+/)"', front)))[:8]
        cards = {}
        for path in ['/', *sections]:
            page = front if path == '/' else self.client.page(self.home + path)
            for url, params in self.card.findall(page):
                vendor = json.loads(html.unescape(params)).get('data-vendor-name') or ''
                cards.setdefault(url, vendor)
        # Interleave merchants so one large store does not use up the page budget.
        order, used = [], {}
        for url, vendor in cards.items():
            used[vendor] = used.get(vendor, 0) + 1
            order.append((used[vendor], len(order), url))
        yield from self.read([url for _, _, url in sorted(order)], budget)

    def parse(self, page, url):
        number = re.search(r'/(\d+)\.html$', url)[1]
        items = {item.get('@type'): item for item in ld_json(page)}
        deal = items.get('Product') or items['SaleEvent']
        about = items['WebPage']
        text = text_of(deal['description'])
        if 'Product' in items:
            offer = deal['offers']
            merchant, end = offer['seller']['name'], offer.get('priceValidUntil')
            if not offer['availability'].endswith(('InStock', 'LimitedAvailability', 'OnlineOnly')):
                return []
        else:
            merchant, end = deal['organizer']['name'], deal.get('endDate')
        main = re.search(rf'data-id="{number}"[^>]*data-type="OFFER"[^>]*data-coupon="([^"]*)"', page)
        state = re.search(rf'data-offer-url="{re.escape(url)}".{{0,2500}}?data-expired="(\d)"'
                          r'\s+data-alert-params="([^"]*)"', page, re.S)
        if not main or not state or state[1] != '0':
            return []
        code = html.unescape(main[1]).strip()
        if not code and re.search(r'(promo|coupon) code', text, re.I):
            self.log(f'dealnews: skipped {url}: code mentioned but not published')
            return []
        several = [part.strip() for part in code.split(',')] if ',' in code else []
        if several:  # one field holds one code; the description lists them all
            code = ''
        title = re.sub(r'\s*\|\s*DealNews.*$', '', text_of(
            re.search(r'<title>(.*?)</title>', page, re.S)[1]))
        # Sentences that state price, eligibility, place, time, delivery or limits.
        facts = [part for part in re.split(r'(?<=[.!])\s+(?=[A-Z])', text) if re.search(
            r'\$|%|code|ship|member|minimum|limit|exclu|regular|price|expire|\bends?\b|subscri|'
            r'new cust|\bonly\b|valid|pick-?up|in[- ]store|require|until|through|today|tonight|'
            r'eligib|select|while|last day|participat|final sale|refurb|open[- ]box',
            part, re.I)]
        category = json.loads(html.unescape(state[2])).get('data-category-name') or ''
        return [self.offer(
            id=f'dealnews-{number}', merchant=merchant, title=title, code=code,
            text=title + ' ' + text, terms=facts + ([f'Codes: {", ".join(several)}'] if several else []),
            url=url, starts=us_date(about['datePublished']),
            ends=us_end_date(end) if end else None, checked=us_date(about['dateModified']),
            category=category, availability=availability(text, 'online'))]


# Tested 2026-12-23, also in a real Firefox window: these refuse or show a challenge. The
# rules forbid working around that, so they are reported, not crawled.
UNAVAILABLE = {'Slickdeals': 'refused, also in Firefox', 'Groupon Coupons': 'refused, also in Firefox'}
