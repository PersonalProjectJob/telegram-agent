"""Load decisions from the packaged markdown: thresholds and industry mapping."""
import re
from functools import cache
from importlib import resources

from .places import norm


def _sections(name):
    """Yield (heading, first cell, second cell) for every table row."""
    text = resources.files(__package__).joinpath('rules', name).read_text('utf-8')
    heading = ''
    for line in text.splitlines():
        if line.startswith('#'):
            heading = line.lstrip('# ').strip()
        cells = [cell.strip() for cell in line.strip().strip('|').split('|')]
        if line.startswith('|') and len(cells) >= 2 and cells[0] not in ('code', 'key') \
                and not cells[0].startswith('---'):
            yield heading, cells[0], cells[1]


def aliases():
    return {norm(name): real for _, name, real in _sections('merchants.md')}


@cache
def _brands():
    return aliases()


def brand(name):
    """One key for a company, whatever name a source uses."""
    return norm(_brands().get(norm(name), name))


def policy():
    return {key: int(value) for _, key, value in _sections('policy.md')}


class Industry:
    def __init__(self):
        self.codes, self.keywords, self.merchants, self.categories = set(), {}, {}, {}
        self.types, self.open = {}, {}
        for heading, code, values in _sections('industry.md'):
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
