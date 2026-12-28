"""Vietnam readers. Text stays in Vietnamese, as the source words it; nothing is translated.

Each offer carries its own shop address, so no headquarters lookup is needed. Coordinates are left
out: Nexora Admin looks the address up, and a guessed point would be worse than none.
"""
import re
from datetime import date

from .markets import today
from .sources import Source, text_of

# First match wins: what the restaurant says it serves, then the industry code.
KINDS = (('chay', 'vegan'), ('hải sản', 'seafood'), ('lẩu', 'hotpot'), ('nướng', 'hotpot'), ('buffet', 'hotpot'),
         ('nhậu', 'bar'), ('bia', 'bar'), ('karaoke', 'bar'), ('cafe', 'drink'), ('cà phê', 'drink'),
         ('tiệc cưới', 'banquet'))
_DAY = r'(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})'


def end_date(text):
    """Return (last day or None, True when an end is mentioned but no full date can be read)."""
    found = re.findall(rf'(?:đến|tới|hết)\D{{0,15}}{_DAY}', text, re.I)
    try:
        days = {date(int(year), int(month), int(day)) for day, month, year in found}
    except ValueError:
        return None, True
    if days:
        return min(days), False
    return None, bool(re.search(r'(?:đến|tới) (?:hết|ngày)|hết hạn|còn \d+ ngày|kết thúc', text, re.I))


class PasGo(Source):
    """Restaurant offers redeemed at the restaurant after booking a table on PasGo."""

    key, name, market = 'pasgo', 'PasGo', 'VN'
    home = 'https://pasgo.vn'
    cities = {'ho-chi-minh': 'Hồ Chí Minh', 'ha-noi': 'Hà Nội', 'da-nang': 'Đà Nẵng'}

    def batches(self, budget):
        self.city, lists = {}, []
        for path, city in self.cities.items():
            page = self.client.page(f'{self.home}/{path}')
            links = dict.fromkeys(re.findall(r'href="(?:https://pasgo\.vn)?(/nha-hang/[^"#?]+)"', page))
            urls = [self.home + link for link in links if self.home + link not in self.city]
            self.city.update(dict.fromkeys(urls, city))
            lists.append(urls)
        # Take turns between cities, so that a small page budget still covers each of them.
        turns = [urls[at] for at in range(max(map(len, lists))) for urls in lists if at < len(urls)]
        yield from self.read(turns, budget)

    def parse(self, page, url):
        name = text_of(re.search(r'<h1[^>]*>(.*?)</h1>', page, re.S)[1])
        street = text_of(re.search(r'class="star-address">(.*?)</div>', page, re.S)[1])
        if not re.search(r'\d', street):
            return []  # without a house number the shop cannot be told from another branch
        visible = text_of(page)
        kind = (re.search(r'Loại hình:\s*(.{0,120}?)\s*Khoảng giá', visible) or ['', ''])[1]
        industry = next((code for word, code in KINDS if word in kind.lower()), 'food')
        city = self.city[url]
        place = {'domain': '', 'street': street, 'city': city, 'state': city, 'country': 'VN',
                 'address_source': url, 'geocode': 'address_only', 'geocode_source': ''}
        found = {}
        for card in page.split('rec-item-container product__item')[1:]:
            number = re.search(r'openPopupNote\((\d+)\)', card)
            title = re.search(r'<h4[^>]*>(.*?)</h4>', card, re.S)
            if not number or not title or number[1] in found:
                continue
            price = re.search(r'<span class="initial">(.*?)</span>', card, re.S)
            needs = re.search(r'<div class="items-text-sale[^>]*>(.*?)</div>', card, re.S)
            rules = re.search(r'<div class="items-child-info-rule[^>]*>(.*?)</div>', card, re.S)
            limits = text_of(rules[1]) if rules else ''
            # A link's own words mean nothing once the link is gone.
            limits = re.sub(r'\s*Xem chi tiết(?: ưu đãi)? tại đây\.?', '', limits, flags=re.I).strip()
            terms = [f'Giá tham khảo: {text_of(price[1])}' if price and text_of(price[1]) else '',
                     text_of(needs[1]) if needs else '', limits, 'Đặt chỗ qua PasGo để nhận ưu đãi']
            end, unclear = end_date(f'{text_of(title[1])} {limits}')
            offer = self.offer(id=f'pasgo-{number[1]}', merchant=name, chain=name.split(' - ')[0],
                               title=text_of(title[1]), terms=list(filter(None, terms)), url=url,
                               ends=end, checked=today('VN'), availability='in_store', place=place,
                               industry=(industry, f'restaurant type: {kind or "not stated"}'))
            offer['end_unclear'] = offer['end_unclear'] or unclear
            found[number[1]] = offer
        return list(found.values())
