"""Load decisions from the packaged markdown: thresholds and industry mapping."""
import json
import re
from functools import cache
from importlib import resources
from pathlib import Path

from .places import norm

POLICY_BOUNDS = {
    'target_per_source': (1, 100),
    'max_per_brand': (1, 20),
    'min_days_left': (0, 60),
    'near_expiry_days': (1, 60),
    'max_evidence_age_days': (1, 90),
    'max_pages_per_source': (1, 200),
    'target_openings': (0, 100),
    'opening_lookback_days': (1, 180),
    'delay_seconds': (1, 60),
    'browser_delay_seconds': (1, 60),
}
DEFAULT_CRAWL_SOURCES = {
    'US': ['tickedcodes', 'coupons', 'dealnews'],
    'VN': ['pasgo', 'hasaki', 'guardian', 'cellphones'],
}
ALLOWED_CRAWL_SOURCES = {
    'US': ('tickedcodes', 'coupons', 'dealnews', 'retailmenot', 'dontpayfull'),
    'VN': ('pasgo', 'hasaki', 'guardian', 'cellphones'),
}


def _sections(name):
    """Yield (heading, first cell, second cell, rest) for every table row."""
    text = resources.files(__package__).joinpath('rules', name).read_text('utf-8')
    heading = ''
    for line in text.splitlines():
        if line.startswith('#'):
            heading = line.lstrip('# ').strip()
        cells = [cell.strip() for cell in line.strip().strip('|').split('|')]
        if line.startswith('|') and len(cells) >= 2 and cells[0] not in ('code', 'key') \
                and not cells[0].startswith('---'):
            yield heading, cells[0], cells[1], cells[2] if len(cells) > 2 else ''


def aliases():
    return {norm(name): real for _, name, real, _ in _sections('merchants.md')}


@cache
def _brands():
    return aliases()


def brand(name):
    """One key for a company, whatever name a source uses."""
    return norm(_brands().get(norm(name), name))


def policy_specs():
    return [(key, int(value), meaning) for _, key, value, meaning in _sections('policy.md')]


def _load_json_dict(path):
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text('utf-8'))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def policy(data_dir=None):
    values = {key: default for key, default, _ in policy_specs()}
    if data_dir is not None:
        overrides = _load_json_dict(Path(data_dir) / 'policy-override.json')
        for key, raw in overrides.items():
            if key in values and type(raw) is int:
                low, high = POLICY_BOUNDS.get(key, (0, 1000))
                values[key] = max(low, min(high, raw))
    return values


def crawl_config(data_dir=None):
    markets = {'US': True, 'VN': True}
    sources = {k: list(v) for k, v in DEFAULT_CRAWL_SOURCES.items()}
    if data_dir is not None:
        raw = _load_json_dict(Path(data_dir) / 'crawl-config.json')
        raw_markets = raw.get('markets')
        if isinstance(raw_markets, dict):
            for market in ('US', 'VN'):
                if isinstance(raw_markets.get(market), bool):
                    markets[market] = raw_markets[market]
        raw_sources = raw.get('sources')
        if isinstance(raw_sources, dict):
            for market, allowed in ALLOWED_CRAWL_SOURCES.items():
                chosen = raw_sources.get(market)
                if isinstance(chosen, list):
                    deduped = []
                    for item in chosen:
                        if isinstance(item, str) and item in allowed and item not in deduped:
                            deduped.append(item)
                    sources[market] = deduped
    return {'markets': markets, 'sources': sources}


class Industry:
    def __init__(self):
        self.codes, self.keywords, self.merchants, self.categories = set(), {}, {}, {}
        self.types, self.open = {}, {}
        for heading, code, values, _ in _sections('industry.md'):
            if heading == 'Whitelist':
                self.codes.add(code)
                continue
            if heading == 'Stores open to other industries':
                self.open[code] = set(values.split('; '))
            if code not in self.codes:
                raise ValueError(f'industry.md: {code} is not in the whitelist')
            if heading == 'Stores open to other industries':
                continue
            for value in values.split('; '):
                if heading == 'Keywords':
                    self.keywords[value.lower()] = code
                elif heading == 'Merchants':
                    self.merchants[norm(value)] = code
                elif heading == 'Business types':
                    self.types[value.lower()] = code
                else:
                    self.categories[value.lower()] = code
        if len(self.codes) != 132:
            raise ValueError(f'industry.md: expected 132 codes, found {len(self.codes)}')

    def business_type(self, quote):
        """Classify a new location from the words its page uses for the business."""
        hits = [word for word in self.types
                if re.search(rf'(?<![\w-]){re.escape(word)}(?![\w-])', quote.lower())]
        if not hits:
            return '', ''
        word = max(hits, key=len)
        return self.types[word], f'business type: {word}'

    def classify(self, title, merchant, category=''):
        """Return (code, rule that decided) or ('', '')."""
        own = self.merchants.get(norm(merchant), '')
        # Phrases say more than single words ("coffee table" is not coffee).
        hits = [word for word in self.keywords
                if re.search(rf'(?<![\w-]){re.escape(word)}(?![\w-])', title.lower())
                # A known shop keeps its own industry unless it sells that kind of product.
                and (not own or self.keywords[word] in self.open.get(own, ()))]
        if own and len({self.keywords[word] for word in hits}) >= 3:
            return own, 'merchant: offer spans several industries'
        hits.sort(key=lambda word: -len(word) if ' ' in word else 0)
        if hits:
            return self.keywords[hits[0]], f'keyword: {hits[0]}'
        if own:
            return own, 'merchant'
        if category.lower() in self.categories:
            return self.categories[category.lower()], f'category: {category}'
        return '', ''
