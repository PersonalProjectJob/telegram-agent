"""Daily activity file read by the Bot Hub (contract: bot-hub/README.md)."""
import json
from datetime import datetime
from zoneinfo import ZoneInfo

from .export import write_json
from .sources import utc_now

BOT = {'schema': 1, 'id': 'nexora-deals', 'name': 'Nexora Deals',
       'description': 'Crawl deals, coupons (Mỹ & Việt Nam) và grand opening tại Mỹ, xuất file import cho Nexora Admin.',
       'schedule': 'Hằng ngày 06:00', 'stale_after_hours': 26,
       'unit': 'nexora-deals.timer', 'unit_scope': 'user'}


class Activity:
    def __init__(self, root):
        self.folder = root / BOT['id'] if root else None
        self.day = datetime.now(ZoneInfo('Asia/Ho_Chi_Minh')).date().isoformat()
        self.run = {'id': utc_now(), 'started_at': utc_now(), 'finished_at': None,
                    'status': 'running', 'summary': 'Đang crawl', 'agent': None}
        self.metrics, self.attention, self.sections = [], [], []
        # Until this run has its own results, keep showing what still waits for the operator.
        files = sorted(self.folder.glob('20*.json')) if self.folder else []
        while files and not self._read(files[-1]):  # skip a damaged file
            files.pop()
        earlier = self._read(files[-1]) if files else {}
        self.attention = earlier.get('attention') or []
        if files and files[-1].stem == self.day:
            self.metrics, self.sections = earlier.get('metrics') or [], earlier.get('sections') or []

    @staticmethod
    def _read(path):
        try:
            data = json.loads(path.read_text('utf-8'))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def write(self):
        if not self.folder:
            return
        self.folder.mkdir(parents=True, exist_ok=True)
        write_json(self.folder / 'bot.json', BOT)
        path = self.folder / f'{self.day}.json'
        earlier = self._read(path).get('runs')
        runs = [run for run in (earlier if isinstance(earlier, list) else [])
                if isinstance(run, dict) and run.get('id') != self.run['id']] + [self.run]
        write_json(path, {'schema': 1, 'bot': BOT['id'], 'day': self.day, 'updated_at': utc_now(),
                          'runs': runs, 'metrics': self.metrics, 'attention': self.attention,
                          'sections': self.sections})

    def finish(self, status, summary, agent=None):
        self.run.update(finished_at=utc_now(), status=status, summary=summary, agent=agent)
        self.write()
