"""What differs between countries. To open a market, add a row here and a reader for its sources."""
from datetime import datetime
from zoneinfo import ZoneInfo

# zone: whose calendar decides "today"; box: south, north, west, east; group: name in the file name.
MARKETS = {
    'US': {'zone': 'America/New_York', 'box': (17, 72, -180, -64), 'group': 'Deals',
           'no_end': 'End date not announced by the source.', 'use_code': 'Use code {} at checkout.'},
    'VN': {'zone': 'Asia/Ho_Chi_Minh', 'box': (8, 24, 102, 110), 'group': 'DealsVN',
           'no_end': 'Nguồn chưa công bố ngày kết thúc.', 'use_code': 'Nhập mã {} khi thanh toán.'},
}


def today(market):
    return datetime.now(ZoneInfo(MARKETS[market]['zone'])).date()
