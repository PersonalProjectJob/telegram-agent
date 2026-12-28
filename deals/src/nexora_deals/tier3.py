"""Tier 3 readers: RetailMeNot and DontPayFull suggest offers, the merchant's own page confirms.

SKILL v1.0 allows these sites for discovery only. An offer is kept only when the merchant's
official US page shows the same benefit and, for a code, the same complete code. The exported
source is then that merchant page. The "show code" address is opened directly, so no affiliate
link is followed.
"""
import html
import re
import urllib.parse
from datetime import datetime

from . import offers
from .browser import BrowserUnavailable
from .dates import find_date, plain, stated_end
from .fetch import FetchError
from .places import host, norm
from .sources import EASTERN, Source, shows, text_of

BENEFIT = re.compile(r'(up to |as much as )?(\$\s?\d[\d,.]*\d|\$\s?\d|\d+(?:\.\d+)?\s?%)(?=[^.\n]{0,12}\boff\b)', re.I)
FREE = re.compile(r'\bfree (?:standard |ground )?(shipping|delivery|gift|trial|returns)\b', re.I)
CODE = re.compile(r'\b(?:codes?:?|with|use|enter|apply)\s+["\']?([A-Za-z0-9][\w-]{3,39})', re.I)
FOREIGN = re.compile(r'/(?:[a-z]{2}[-_](?!us\b)[a-z]{2}|(?!us\b|en\b)(?:uk|ca|au|vn|wd|intl|international))(?:/|$)', re.I)
MONEY = re.compile(r'₫|\bVND\b|€|£|\bUS\$')  # US pages write plain dollars
# Words that do not tell which product or occasion an offer is about.
COMMON = set('off up to the a an and or of on in at for with your you this that get save extra select any all '
             'code codes promo coupon coupons discount deal deals offer offers sale shop now free from order '
             'orders purchase purchases online store sitewide everything when use more plus over by our is are '
             'today limited time only new'.split())
WHOLE = re.compile(r'\bsite-?wide\b|\beverything\b|\b(?:all|any|your|every|entire) (?:orders?|purchases?)\b', re.I)


def benefits(text):
    """Every stated benefit as (up to?, value), so "20% off" never matches "up to 20% off"."""
    text = re.sub(r'\s+', ' ', plain(text))
    found = {(bool(limit), re.sub(r'[\s,]', '', value).lower().rstrip('.'))
             for limit, value in BENEFIT.findall(text)}
    return found | {(False, 'free ' + what.lower()) for what in FREE.findall(text)}


def numbers(text):
    """Every amount and percentage, so a minimum spend of $99 never passes for one of $150."""
    return {re.sub(r'[\s,]', '', value).removesuffix('.00').rstrip('.')
            for value in re.findall(r'\$\s?\d[\d,.]*|\d+(?:\.\d+)?\s?%', plain(text))}


def subject(text, merchant):
    own = set(re.findall(r'[a-z]+', plain(merchant).lower()))
    words = {word.removesuffix('s') for word in re.findall(r"[a-z]{3,}", plain(text).lower())}
    return words - {word.removesuffix('s') for word in COMMON | own}


def passages(text):
    """Each line with its neighbours: a banner often puts benefit, code and product on three lines."""
    lines = [line.strip() for line in text.split('\n') if line.strip()]
    for at, line in enumerate(lines):
        yield line
        yield ' '.join(lines[max(0, at - 1):at + 2])


def match(title, merchant, text, coded):
    """Return [(passage, codes)] of the merchant's page that state the offer in `title`."""
    wanted, about, found = benefits(title), subject(title, merchant), []
    if not wanted:
        return []
    for passage in passages(text):
        if len(passage) > 400 or not wanted <= benefits(passage) or not numbers(title) <= numbers(passage):
            continue
        codes = [code for code in CODE.findall(passage) if offers.full_code(code)
                 and code == code.upper() and re.search(r'[A-Z]', code)]
        if coded and codes:
            found.append((passage, codes))
        elif not coded:
            # The same number may belong to another product, so the subject must agree as well.
            same = about & subject(passage, merchant)
            if len(same) >= min(2, len(about)) if about else WHOLE.search(title) and WHOLE.search(passage):
                found.append((passage, []))
    return found


class Tier3(Source):
    regular = False  # slow, and few offers can be confirmed on the merchant's page
    home = stores = ''

    def batches(self, budget):
        if not hasattr(self.client, 'visit'):
            raise FetchError('needs the browser: merchant pages must be seen to confirm an offer')
        front = self.client.page(self.home + '/')
        names = dict.fromkeys(re.findall(self.stores, front))
        urls = [self.store(name) for name in names if re.search(r'\.(?:com|org|net|us)$', name)]
        yield from self.read(urls, budget)

    def candidate(self, number, url, merchant, title, terms, coded, end=None):
        domain = url.rstrip('/').rsplit('/', 1)[1]
        return self.offer(id=f'{self.key}-{number}', merchant=merchant, domain=domain, title=title,
                          terms=terms, hidden_code=coded, url=url, ends=end, number=number,
                          found_at=url, availability='online',
                          checked=datetime.now(EASTERN).date())

    def official(self, domain):
        """[(address, text)] of the merchant's US home page and its own offers page, or a reason."""
        cache = self.client.official
        if domain not in cache:
            cache[domain] = self._official(domain)
        return cache[domain]

    def _official(self, domain):
        pages, todo = [], [f'https://www.{domain}/']
        while todo and len(pages) < 2:
            try:
                address, text, links = self.client.visit(todo.pop())
            except BrowserUnavailable:
                raise
            except FetchError:  # this merchant refuses or fails; the Tier 3 site itself is fine
                return pages or 'merchant_page_not_readable'
            parts = urllib.parse.urlsplit(address)
            if not host(address).endswith(domain) or FOREIGN.search(parts.path) or MONEY.search(text):
                return pages or 'merchant_page_not_us'
            if not text.strip():
                return pages or 'merchant_page_not_readable'
            pages.append((address.split('#')[0], text))
            if len(pages) == 1:
                todo = [link for link in links if host(link).endswith(domain)
                        and link.split('#')[0] != pages[0][0]][:1]
        return pages

    def confirm(self, offer):
        """Replace the Tier 3 evidence with the merchant's own page, or say why that failed."""
        pages = self.official(offer['domain'])
        if isinstance(pages, str):
            return pages
        found = [(address, *hit) for address, text in pages
                 for hit in match(offer['title'], offer['merchant'], text, offer['hidden_code'])]
        if not found:
            return 'not_confirmed_on_merchant_page'
        address, passage, _ = found[0]
        if offer['hidden_code']:
            seen = self.reveal(offer)
            both = [(where, words, code) for where, words, codes in found for code in codes if shows(seen, code)]
            if len({code for _, _, code in both}) != 1:
                return 'code_not_the_same_on_merchant_page'
            address, passage, code = both[0]
            offer.update(code=code, hidden_code=False)
        end, unclear = stated_end(passage, offer['checked'])
        if unclear and not end:
            return 'end_stated_but_unclear'
        if end:
            offer['ends'] = min(end, offer['ends']) if offer['ends'] else end
        offer.update(url=address, source_name=f'{offer["merchant"]} official website',
                     terms=[*offer['terms'], f'Stated by the merchant: {passage}'])
        return ''


class DontPayFull(Tier3):
    key, name = 'dontpayfull', 'DontPayFull'
    home = 'https://www.dontpayfull.com'
    stores = r'dontpayfull\.com/at/([a-z0-9.-]+)"'

    def store(self, name):
        return f'{self.home}/at/{name}'

    def parse(self, page, url):
        heading = re.search(r'<h1[^>]*>(.*?)</h1>', page, re.S)
        merchant = re.sub(r'\s+(?:Coupons?|Promo Codes?|Discount).*$', '', text_of(heading[1]))
        found = []
        for kind, number, card in re.findall(
                r'<article class="card obox (code|deal)[^"]*" id="c(\d+)"(.*?)</article>', page, re.S):
            title = re.search(r'<h3 class="otitle">(.*?)</h3>', card, re.S)
            if not title:
                continue
            note = re.search(r'<div class="desc">(.*?)</div>', card, re.S)
            limits = re.search(r'details-terms-box">(.*?)</div>', card, re.S)
            terms = [text_of(note[1])] if note else []
            terms += [text_of(item) for item in re.findall(r'<li>(.*?)</li>', limits[1], re.S)] if limits else []
            expiry = re.search(r'oexpire">.*?<span>(.*?)</span>', card, re.S)
            end = find_date(text_of(expiry[1]), datetime.now(EASTERN).date()) if expiry else None
            found.append(self.candidate(number, url, merchant, text_of(title[1]),
                                        list(filter(None, terms)), kind == 'code', end))
        return found

    def reveal(self, offer):
        """Text of this one card on the address that shows its code."""
        self.client.page(f'{offer["found_at"]}?hs=1#c{offer["number"]}')
        return self.client.run_script(
            'const card = document.getElementById(arguments[0]); return card ? card.innerText : ""',
            'c' + offer['number'])


class RetailMeNot(Tier3):
    key, name = 'retailmenot', 'RetailMeNot'
    home = 'https://www.retailmenot.com'
    stores = r'/view/([a-z0-9.-]+)"'

    def store(self, name):
        return f'{self.home}/view/{name}'

    def parse(self, page, url):
        heading = re.search(r'<h1[^>]*>(.*?)</h1>', page, re.S)
        merchant = re.sub(r'\s+(?:Promo|Coupons?|Discount).*$', '', text_of(heading[1]))
        found = {}
        for card in page.split('data-qa="el:offerCard"')[1:]:
            number = re.search(r"'offerUuid': '([A-Z0-9]+)'", html.unescape(card))
            kind = re.search(r"'offerType': '([A-Z_]+)'", html.unescape(card))
            title = re.search(r'data-qa="el:title"[^>]*>(.*?)</h3>', card, re.S)
            # Cash back is paid by RetailMeNot, not by the merchant.
            if not (number and kind and title) or re.search(r'cash back|reward', text_of(title[1]), re.I):
                continue
            more = re.search(r'<details.*?</details>', card, re.S)
            terms = re.sub(r'^See Details\s*|Tap offer to copy.*?check ?out\.\s*|Average savings: \S+\s*', '',
                           text_of(more[0])) if more else ''
            found.setdefault(number[1], self.candidate(
                number[1], url, merchant, text_of(title[1]), [terms] if terms else [],
                kind[1] == 'COUPON'))
        return list(found.values())

    def reveal(self, offer):
        """Text of the offer's dialog on the address the site itself uses after "Show Code"."""
        return self.client.popup(f'{offer["found_at"]}?u={offer["number"]}&outclicked=true', '')
