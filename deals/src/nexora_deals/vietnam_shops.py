"""Official shops in Vietnam: Hasaki, Guardian, CellphoneS.

A listing page shows the old price, the new price and the discount. An offer is kept only when the
three agree and the product's own page shows the same new price. The shop's address is read from
the footer of its own site on every run.
"""
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from .browser import BrowserUnavailable
from .fetch import FetchError
from .markets import MARKETS, today
from .places import norm
from .sources import Source, text_of

ADDRESS = re.compile(r'(?:Trụ sở(?: chính)?|Địa chỉ văn phòng)\s*:\s*(\d.{5,120}?|[A-Z]\d.{5,120}?),\s*'
                     r'(?:Thành phố|TP\.?)\s*(Hồ Chí Minh|Hà Nội|Đà Nẵng)')
LEFT = re.compile(r'còn\s*(\d+)\s*ngày\s*(\d+):(\d+):(\d+)')
ENDS_IN = re.compile(r'kết thúc trong\s*(\d+)\s*:\s*(\d+)\s*:\s*(\d+)\s*:\s*(\d+)', re.I)
MIN_PERCENT = 10
MAX_EMPTY = 4  # listings in a row without one good offer: nothing more today
MAX_MISSES = 8  # refused in a row on one listing: go on to the next listing
# What the product is, before what the shop mainly sells. First match wins.
PRODUCTS = (('pharm', r'viên uống|thực phẩm (?:bảo vệ|chức năng)'),
            ('kids', r'\bbỉm\b|\btã\b|ăn dặm|cho bé\b'),
            ('furniture', r'hút bụi|nồi|máy giặt|tủ lạnh|điều hòa|máy lạnh|quạt|lọc (?:không khí|nước)|bếp|máy sấy quần áo'),
            ('electronics', r'điện thoại|laptop|tai nghe|\bloa\b|tivi|sạc|camera|đồng hồ thông minh|máy tính'),
            ('fashion', r'\báo\b|\bquần\b|\bváy\b'))
KIND = re.compile(r'^(?:(?:điện thoại|laptop gaming|laptop|máy tính bảng|tai nghe(?: bluetooth| không dây)?|'
                  r'đồng hồ(?: thông minh)?|smart tivi|tivi|loa(?: bluetooth)?|màn hình|camera|robot hút bụi(?: lau nhà)?)\s+)+', re.I)


def dong(text):
    """An amount such as "327.000 ₫" or "202,000" as a whole number."""
    return int(re.sub(r'\D', '', text))


def last_day(left):
    """The local day on which a countdown (days, hours, minutes, seconds) reaches zero."""
    days, hours, minutes, seconds = map(int, left)
    return (datetime.now(ZoneInfo(MARKETS['VN']['zone'])) + timedelta(
        days=days, hours=hours, minutes=minutes, seconds=seconds)).date()


class Shop(Source):
    market = 'VN'
    merchant = domain = default = ''
    was = 'giá gốc'  # what the shop calls the price it compares with
    stock = ''  # what a product page says only when the product can be bought
    misses = empty = 0
    starts, more = (), ''  # pages to begin with; pattern of further listing links on them

    def batches(self, budget):
        self.address, queue, known = None, [self.home + path for path in self.starts], set()
        for url in queue:  # grows while the first pages are read
            if self.pages >= budget or self.empty >= MAX_EMPTY:
                break
            if url in known:
                continue
            known.add(url)
            self.misses, self.empty = 0, self.empty + 1
            for batch in self.read([url], 1):
                yield sorted(batch, key=lambda offer: -offer['percent'])
            queue += [link for link in self.found_links if link not in known]
            self.found_links = []

    found_links = []

    def parse(self, page, url):
        if not self.address:
            spot = ADDRESS.search(text_of(page))
            if spot:
                self.address = {'domain': self.domain, 'street': spot[1].strip(), 'city': spot[2],
                                'state': spot[2], 'country': 'VN', 'address_source': url,
                                'geocode': 'address_only', 'geocode_source': ''}
        if not self.address:
            raise ValueError('the footer shows no company address')
        self.found_links = [link if link.startswith('http') else self.home + link
                            for link in dict.fromkeys(re.findall(self.more, page))] if self.more else []
        found = {}
        for card in self.cards(page):
            offer = self.product(**card)
            if offer:
                found.setdefault(offer['id'], offer)
        return list(found.values())

    def product(self, link, name, new, old, percent, brand='', left=None):
        new, old, percent = dong(new), dong(old), int(percent)
        if not 0 < new < old or abs(round(100 - 100 * new / old) - percent) > 1 or percent < MIN_PERCENT:
            return None  # the three numbers must tell the same story
        link = link.split('?')[0]
        link = link if link.startswith('http') else self.home + link
        number = re.search(r'-(\d{4,})\.html$', link)
        slug = number[1] if number else link.rsplit('/', 1)[1].removesuffix('.html')
        industry = next((code for code, words in PRODUCTS if re.search(rf'\b(?:{words})\b', name, re.I)), self.default)
        price = f'{new:,}đ'.replace(',', '.')
        offer = self.offer(
            id=f'{self.key}-{slug}'[:200], merchant=self.merchant, chain=f'{self.key} {brand or KIND.sub("", name).split()[0]}',
            title=f'Giảm {percent}% {name}', url=link, ends=last_day(left) if left else None, checked=today('VN'), availability='online',
            terms=[f'Giá {price}, {self.was} ' + f'{old:,}đ'.replace(',', '.')],
            place=self.address, industry=(industry, 'product name' if industry != self.default else 'shop'))
        return {**offer, 'percent': percent, 'prices': {new, old}}

    def confirm(self, offer):
        if self.misses >= MAX_MISSES:
            return 'listing_skipped_after_misses'
        reason = self.look(offer)
        soon = offer['ends'] and offer['ends'] <= today('VN') + timedelta(days=1)
        self.misses = self.misses + 1 if reason or soon else 0
        if not self.misses:
            self.empty = 0
        return reason

    def look(self, offer):
        """The product's own page must show the same two prices; its countdown, if any, is the end."""
        try:
            page = self.client.page(offer['url'])  # what is visible counts, not what the HTML hides
            text = getattr(self.client, 'texts', {}).get(offer['url']) or text_of(page)
        except BrowserUnavailable:
            raise
        except FetchError:
            return 'offer_page_not_readable'
        shown = {dong(amount) for amount in re.findall(r'\d{1,3}(?:[.,]\d{3})+', text)}
        if not offer['prices'] <= shown or norm(offer['title'].split('% ', 1)[1]) not in norm(text):
            return 'price_not_shown_on_offer_page'
        if not re.search(self.stock, text, re.I):
            return 'not_in_stock'
        left = ENDS_IN.search(text)
        if left:
            offer['ends'] = last_day(left.groups())
        elif re.search(r'kết thúc trong', text, re.I):
            return 'end_stated_but_unclear'
        return ''


class Hasaki(Shop):
    key, name, merchant, domain, default = 'hasaki', 'Hasaki', 'Hasaki', 'hasaki.vn', 'cosmetic'
    home, was = 'https://hasaki.vn', 'giá thị trường'
    stock = 'Còn hàng'
    starts = ('/', '/deals-dang-dien-ra.html')
    more = r'href="((?:https://hasaki\.vn)?/danh-muc/[^"?#]+\.html)'

    def cards(self, page):
        for card in page.split('<a aria-label="View ')[1:]:
            link = re.search(r'href="([^"]+/san-pham/[^"]+)"', card)
            name = re.search(r'<h3[^>]*>(.*?)</h3>', card, re.S)
            brand = re.search(r'<strong[^>]*>(.*?)</strong>', card, re.S)
            words = text_of(card)
            prices = re.findall(r'(\d[\d.]*)\s*₫', words)
            percent = re.search(r'-\s?(\d+)\s?%', words)
            if link and name and percent and len(prices) >= 2:
                left = LEFT.search(words)
                name = text_of(name[1])
                shown = re.search(r'₫\s*([^₫]{2,40}?)\s+' + re.escape(name), words)
                yield {'link': link[1], 'name': name, 'new': prices[0], 'old': prices[1], 'percent': percent[1],
                       'brand': text_of(brand[1]) if brand else shown[1] if shown else '',
                       'left': left.groups() if left else None}


class Guardian(Shop):
    key, name, merchant, domain, default = 'guardian', 'Guardian', 'Guardian Việt Nam', 'guardian.com.vn', 'cosmetic'
    home, stock = 'https://www.guardian.com.vn', 'MUA NGAY'
    starts = ('/', '/khuyen-mai/500-deals-hoi-cam.html')
    more = r'href="(https://www\.guardian\.com\.vn/(?:khuyen-mai|homepage)[^"?#]*/[^"?#]+\.html)'

    def cards(self, page):
        for card in re.split(r'<(?:div|li)[^>]*class="[^"]*\bproduct-item-info\b[^"]*"', page)[1:]:
            link = re.search(r'<a[^>]*class="[^"]*product-item-link[^"]*"[^>]*>(.*?)</a>', card, re.S)
            address = re.search(r'href="(https://www\.guardian\.com\.vn/[^"]+\.html)', card)
            words = text_of(card)
            prices = [amount for amount in re.findall(r'\d{1,3}(?:[.,]\d{3})+', words)]
            percent = re.search(r'-\s?(\d+)\s?%', words)
            if link and address and percent and len(prices) >= 2:
                name = text_of(link[1])
                brand = re.match(r"\s*([A-ZÀ-Ỹ0-9][A-ZÀ-Ỹ0-9 .&'’-]+?)\s+(?=" + re.escape(name[:12]) + ')',
                                 words.split('>', 1)[-1])
                yield {'link': address[1], 'name': name, 'new': prices[0], 'old': prices[1],
                       'percent': percent[1], 'brand': brand[1] if brand else ''}


class CellphoneS(Shop):
    key, name, merchant, domain, default = 'cellphones', 'CellphoneS', 'CellphoneS', 'cellphones.com.vn', 'electronics'
    home, stock = 'https://cellphones.com.vn', r'Có \d+ chi nhánh có hàng'
    starts = ('/danh-sach-khuyen-mai', '/')
    more = r'href="((?:https://cellphones\.com\.vn)?/(?:mobile|tablet|laptop|thiet-bi-am-thanh|phu-kien|do-choi-cong-nghe|nha-thong-minh|tivi)\.html)'

    def cards(self, page):
        for link, card in re.findall(r'<a class="group[^"]*"[^>]*href="([^"]+\.html)"[^>]*>(.*?)</a>', page, re.S):
            name = re.search(r'<(?:p|h3) title="([^"]+)"', card)
            now = re.search(r'text-primary-600[^>]*>([\d.]+)đ', card)
            old = re.search(r'line-through[^>]*>([\d.]+)đ', card)
            percent = re.search(r'Giảm (\d+)\s*%', text_of(card))
            if name and now and old and percent:
                yield {'link': link, 'name': text_of(name[1]), 'new': now[1], 'old': old[1], 'percent': percent[1]}
