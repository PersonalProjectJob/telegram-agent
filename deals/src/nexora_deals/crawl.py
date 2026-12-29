"""One crawl run: discover, verify, enrich, validate, deduplicate, export, report."""
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

from . import export, offers
from .fetch import FetchError
from .places import Logos, Places, norm
from .rules import aliases, brand
from .sources import EASTERN, UNAVAILABLE, CouponsCom, DealNews, TickedCodes, utc_now
from .tier3 import DontPayFull, RetailMeNot
from .vietnam import PasGo
from .vietnam_shops import CellphoneS, Guardian, Hasaki

SOURCES = {source.key: source for source in
           (TickedCodes, CouponsCom, DealNews, RetailMeNot, DontPayFull,
            PasGo, Hasaki, Guardian, CellphoneS)}


def in_market(market, regular=False):
    return [key for key, source in SOURCES.items()
            if source.market == market and (source.regular or not regular)]


def marks(number, merchant, title, code):
    """Keys that make two offers the same one, across sources and days."""
    owner = brand(merchant)
    keys = {('id', number), ('title', owner, norm(title))}
    return keys | {('code', owner, code.upper())} if code else keys


def imported_marks(imported):
    keys = set()
    for number, item in imported.items():
        if isinstance(item, dict) and 'merchant' in item:
            keys |= marks(number, item['merchant'], item['title'], item['code'])
    return keys


class Run:
    def __init__(self, client, policy, industry, registry=(), imported=None, only_industry=(),
                 only_state=(), today=None, log=print):
        self.client, self.policy, self.industry, self.log = client, policy, industry, log
        self.places, self.logos = Places(client, registry, log, aliases()), Logos(client)
        imported = imported or {}
        self.imported, self.only_industry = set(imported), set(only_industry)
        self.only_state = set(only_state)
        self.today = today or datetime.now(EASTERN).date()
        self.rows, self.evidence, self.per_source = [], {}, {}
        self.rejected, self.gaps = [], {'no_us_location': set(), 'industry_unmapped': set()}
        self.readers = {}
        self.brands, self.seen = Counter(), imported_marks(imported)
        self.lock = threading.Lock()

    def reject(self, offer, reason):
        self.per_source[offer['source']]['rejected'][reason] += 1
        self.rejected.append({'external_id': offer['id'], 'merchant': offer['merchant'],
                              'title': offer['title'], 'url': offer['url'], 'reason': reason})
        if reason in self.gaps:
            self.gaps[reason].add(offer['merchant'])

    def consider(self, offer):
        """Accept or reject one observed offer. Runs under the lock."""
        policy, key, owner = self.policy, norm(offer['merchant']), brand(offer.get('chain') or offer['merchant'])
        if offer['id'] in self.imported:
            return self.reject(offer, 'already_imported')
        if (self.today - offer['checked']).days > policy['max_evidence_age_days']:
            return self.reject(offer, 'stale_evidence')
        if offer['starts'] and offer['starts'] > self.today:
            return self.reject(offer, 'not_started')
        if offer['ends'] and offer['ends'] < self.today + timedelta(days=policy['min_days_left']):
            return self.reject(offer, 'expired_or_too_soon')
        if offer.get('end_unclear'):
            return self.reject(offer, 'end_stated_but_unclear')
        if not offers.BENEFIT.search(offer['title']):
            return self.reject(offer, 'no_concrete_benefit')
        place = offer.get('place') or self.places.found.get(key)
        if not place:
            return self.reject(offer, 'location_lookup_failed' if key in self.places.failed
                               else 'no_us_location')
        if self.only_state and place['state'] not in self.only_state:
            return self.reject(offer, 'outside_requested_state')
        code, rule = offer.get('industry') or self.industry.classify(
            offer['title'], offer['merchant'], offer['category'])
        if not code:
            return self.reject(offer, 'industry_unmapped')
        if self.only_industry and code not in self.only_industry:
            return self.reject(offer, 'outside_requested_industry')
        keys = marks(offer['id'], offer['merchant'], offer['title'], offer['code'])
        if keys & self.seen:
            return self.reject(offer, 'duplicate')
        if self.brands[owner] >= policy['max_per_brand']:
            return self.reject(offer, 'brand_limit')
        reader = self.readers.get(offer['source'])
        reason = reader.confirm(offer) if reader else ''  # may also reveal a hidden code
        if reason:
            return self.reject(offer, reason)
        revealed = marks(offer['id'], offer['merchant'], offer['title'], offer['code']) - keys
        if revealed & self.seen:
            return self.reject(offer, 'duplicate')
        keys |= revealed
        logo = self.logos.url(place['domain']) if place['domain'] else ''
        row = offers.build(offer, place, code, logo, self.today)
        problems = offers.validate(row, self.industry.codes, self.today, policy['min_days_left'])
        if problems:
            return self.reject(offer, 'invalid: ' + '; '.join(problems))
        self.brands[owner] += 1
        self.seen |= keys
        self.rows.append(row)
        self.per_source[offer['source']]['accepted'] += 1
        self.evidence[offer['id']] = {
            'source_url': offer['url'], 'discovered_at': offer.get('found_at', offer['url']),
            'observed_title': offer['title'],
            'observed_terms': offer['terms'], 'observed_code': offer['code'],
            'source_start': row['starts_at'] if offer['starts'] else None,
            'source_end': row['ends_at'] or None, 'source_checked': offer['checked'].isoformat(),
            'code_seen_in_browser': bool(offer['code'] and hasattr(self.client, 'texts')),
            'fetched_at': offer['fetched_at'], 'industry_rule': rule,
            'address_source': place['address_source'], 'geocode': place['geocode'],
            'geocode_source': place['geocode_source'], 'checkout_tested': False}

    def source(self, key):
        stats = self.per_source[key] = {'candidates': 0, 'accepted': 0, 'pages': 0,
                                        'rejected': Counter(), 'status': 'ok'}
        reader = self.readers[key] = SOURCES[key](self.client, self.log)
        try:
            for batch in reader.batches(self.policy['max_pages_per_source']):
                with self.lock:
                    self.places.lookup({(item['merchant'], item['domain']) for item in batch if not item.get('place')})
                    # Round-robin over merchants keeps one store from filling the target.
                    turn, order = Counter(), []
                    for index, item in enumerate(batch):
                        turn[item['merchant']] += 1
                        order.append((turn[item['merchant']], index))
                    for _, index in sorted(order):
                        if stats['accepted'] >= self.policy['target_per_source']:
                            break
                        stats['candidates'] += 1
                        self.consider(batch[index])
                if stats['accepted'] >= self.policy['target_per_source']:
                    break
        except FetchError as error:
            stats['status'] = str(error)
        except Exception as error:  # one broken source must not lose the others' rows
            stats['status'] = f'{type(error).__name__}: {error}'
        stats['pages'] = reader.pages
        if stats['status'] == 'ok' and not stats['candidates']:
            stats['status'] = 'no offers could be read; the page layout may have changed'
        self.log(f"{key}: {stats['accepted']} accepted of {stats['candidates']} ({stats['status']})")

    def crawl(self, keys):
        started = utc_now()
        pool = ThreadPoolExecutor(len(keys))
        try:
            list(pool.map(self.source, keys))
            self.client.close()  # frees memory; it opens again if the agent phase needs it
        finally:  # on SIGTERM do not wait here, so the caller can still record the stop
            pool.shutdown(wait=False, cancel_futures=True)
        return self.report(started)

    def report(self, started):
        near = self.today + timedelta(days=self.policy['near_expiry_days'])
        rows = self.rows
        return {
            'started_at': started, 'finished_at': utc_now(), 'us_date': self.today.isoformat(),
            'requested': self.policy['target_per_source'] * len(self.per_source),
            'accepted': len(rows), 'rejected': len(self.rejected),
            'rejected_reasons': dict(Counter(item['reason'] for item in self.rejected)),
            'read_with': f'Firefox {self.client.version}' if getattr(self.client, 'version', '') else 'HTTP',
            'sources': self.per_source, 'sources_not_crawled': UNAVAILABLE,
            'coupons': {'code': sum(bool(row['code']) for row in rows),
                        'redirect': sum('Get code on source page' in row['description'] for row in rows),
                        'no_code': sum(not row['code'] and 'Get code on source page'
                                       not in row['description'] for row in rows)},
            'unknown_expiry': [row['external_id'] for row in rows if not row['ends_at']],
            'near_expiry': [row['external_id'] for row in rows
                            if row['ends_at'] and row['ends_at'] <= near.isoformat()],
            'missing_logo': [row['external_id'] for row in rows if 'logo_url' not in row['business']],
            'approximate_location': [key for key, item in self.evidence.items()
                                     if item['geocode'] != 'street'],
            'gaps': {key: sorted(names) for key, names in self.gaps.items()},
            'validation': 'DATA_VALIDATED' if rows else 'REVIEW_REQUIRED',
            'import': 'IMPORT_SKIPPED'}


def save(folder, group, day, rows, evidence, report, rejected):
    """Write the batch and its companions; returns the report with file details."""
    folder.mkdir(parents=True, exist_ok=True)
    stem = export.reserve_stem(folder, group, day)
    report['files'] = {}
    if rows:
        path = export.write_batch(folder, stem, rows)
        for item in (path, path.with_suffix('.csv')):
            report['files'][item.name] = {'sha256': export.sha256(item), 'bytes': item.stat().st_size}
    report['batch'] = stem
    export.write_json(folder / f'{stem}.evidence.json', {'accepted': evidence, 'rejected': rejected})
    export.write_json(folder / f'{stem}.report.json', report)
    return report
