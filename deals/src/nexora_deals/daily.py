"""The unattended daily run: deals, grand openings, learned addresses, activity report."""
import json
import os
from collections import Counter
from datetime import datetime, timedelta

from . import crawl, export
from .activity import Activity
from .agent import Agent, recorder
from .markets import MARKETS, today
from .places import Places
from .research import Research
from .sources import EASTERN, utc_now


def load(path, default):
    return json.loads(path.read_text('utf-8')) if path.exists() else default


def registry(data):
    """Operator entries win over addresses learned by the agent."""
    return load(data / 'merchants-learned.json', []) + load(data / 'merchants.json', [])


def waiting(data, today, imported):
    """The newest recent batch of each group that holds rows Admin has not confirmed.

    Unimported offers are collected again each day, so older files are superseded."""
    newest = {}
    for path in sorted((data / 'batches').glob('Nexora_*.json')):
        if path.name.endswith(('.evidence.json', '.report.json')):
            continue
        fresh = datetime.fromtimestamp(path.stat().st_mtime, EASTERN).date() >= today - timedelta(days=2)
        if fresh and any(row['external_id'] not in imported for row in load(path, [])):
            group, when = path.name.split('_')[1], path.stat().st_mtime
            newest[group] = max(newest.get(group, (0, '')), (when, path.name))
    return sorted(name for _, name in newest.values())


def run(data, activity_dir, client, policy, industry, sources, log, vietnam=()):
    note = Activity(activity_dir)
    note.write()
    try:
        return _run(data, note, client, policy, industry, sources, log, vietnam)
    except BaseException as error:
        note.finish('failed', f'Dừng vì lỗi {type(error).__name__}')
        raise


def _together(first, second):
    """One report of two markets; `first` keeps its batch name."""
    both = {**first, 'accepted': first['accepted'] + second['accepted'],
            'rejected': first['rejected'] + second['rejected'],
            'rejected_reasons': dict(Counter(first['rejected_reasons']) + Counter(second['rejected_reasons'])),
            'coupons': {key: count + second['coupons'][key] for key, count in first['coupons'].items()},
            'sources': {**first['sources'], **second['sources']}, 'files': {**first['files'], **second['files']},
            'gaps': {key: sorted({*names, *second['gaps'][key]}) for key, names in first['gaps'].items()}}
    for key in ('unknown_expiry', 'near_expiry', 'missing_logo', 'approximate_location'):
        both[key] = first[key] + second[key]
    return both


def _empty_report():
    return {
        'started_at': utc_now(),
        'finished_at': utc_now(),
        'accepted': 0,
        'rejected': 0,
        'rejected_reasons': {},
        'coupons': {'code': 0, 'no_code': 0},
        'sources': {},
        'files': {},
        'gaps': {'no_us_location': [], 'industry_unmapped': []},
        'unknown_expiry': [],
        'near_expiry': [],
        'missing_logo': [],
        'approximate_location': [],
    }


def _run(data, note, client, policy, industry, sources, log, vietnam=()):
    imported = load(data / 'imported.json', {})
    deals = crawl.Run(client, policy, industry, registry(data), imported, log=log)
    report = None
    counts_parts = []
    if sources:
        report = crawl.save(data / 'batches', 'Deals', deals.today, deals.rows, deals.evidence,
                            deals.crawl(sources), deals.rejected)
        counts_parts.append(f'{len(deals.rows)} deal Mỹ' if vietnam else f'{len(deals.rows)} deal')
    if vietnam:
        local = crawl.Run(client, policy, industry, registry(data), imported, today=today('VN'), log=log)
        found = local.crawl(vietnam)
        vn_report = crawl.save(data / 'batches', MARKETS['VN']['group'], local.today,
                               local.rows, local.evidence, found, local.rejected)
        report = _together(report, vn_report) if report is not None else vn_report
        counts_parts.append(f'{len(local.rows)} deal Việt Nam')
    if report is None:
        report = _empty_report()
    counts = ', '.join(counts_parts) if counts_parts else '0 deal (không có nguồn nào được bật)'
    problem = ''
    managed = bool(os.environ.get('LISTENER_AI_CONFIG'))
    try:
        settings = load(data / 'agent.json', {'vendors': []})
        telemetry = None
        if managed:
            from agentfleet_common.listener_ai import configured
            telemetry = configured('deals', note.run['id'])
        vendors = telemetry.tasks['research'] if managed else settings['vendors']
        agent = Agent(vendors, settings.get('timeout_seconds', 900),
                      settings.get('total_seconds', 2400), log=log, telemetry=telemetry,
                      usage=None if managed else recorder(data, note.run['id']))
    except Exception as error:
        # Research is optional. Never revert to local vendors on a managed outage.
        problem = 'Không thể lấy cấu hình AI từ Listener.' if managed else 'Không đọc được cấu hình agent.'
        log(f'agent setup: {type(error).__name__}')
        agent = Agent([], log=log)
    openings, learned = Research(agent, client, Places(client, log=log), industry, policy), []
    if agent.vendors:
        try:
            started = utc_now()
            openings.openings(imported)
            crawl.save(data / 'batches', 'GrandOpening', openings.today, openings.rows,
                       openings.evidence, {
                           'started_at': started, 'finished_at': utc_now(), 'agent': agent.used,
                           'accepted': len(openings.rows), 'rejected': len(openings.rejected),
                           'validation': 'DATA_VALIDATED' if openings.rows else 'REVIEW_REQUIRED',
                           'import': 'IMPORT_SKIPPED'}, openings.rejected)
            learned = openings.headquarters(deals.gaps['no_us_location'],
                                            deals.places.domains)
            if learned:
                export.write_json(data / 'merchants-learned.json',
                                  load(data / 'merchants-learned.json', []) + learned)
        except Exception as error:  # the finished deals file must still be reported
            log(f'agent phase: {type(error).__name__}: {error}')
            problem = str(error) or type(error).__name__
    _describe(note, report, openings, learned, agent, problem, waiting(data, deals.today, imported))
    total_sources = len(sources) + len(vietnam)
    broken = [key for key, item in report['sources'].items() if item['status'] != 'ok']
    if not total_sources:
        note.attention.append({'level': 'warning', 'text': 'Chưa bật thị trường hoặc nguồn crawl nào trong cấu hình.',
                               'hint': 'Mở tab Cấu hình Crawl trên Bot Hub để bật nguồn Mỹ hoặc Việt Nam.'})
        note.finish('warning', counts, agent.used)
        return report, 0
    status = 'failed' if len(broken) == total_sources else 'warning' if broken or problem else 'ok'
    summary = f'{counts} và {len(openings.rows)} grand opening đạt kiểm tra'
    if status == 'ok' and not report['accepted']:
        summary = 'Không có deal mới: các offer đọc được đã import hoặc không đạt'
    note.finish(status, summary,
                agent.used)
    return report, 1 if status == 'failed' else 0


def _describe(note, report, openings, learned, agent, problem, files):
    note.metrics, note.attention, note.sections = [], [], []

    def metric(key, label, value):
        note.metrics.append({'key': key, 'label': label, 'value': value, 'unit': ''})

    metric('accepted', 'Deal đạt', report['accepted'])
    metric('openings', 'Grand opening', len(openings.rows))
    metric('codes', 'Có mã', report['coupons']['code'])
    metric('rejected', 'Bị loại', report['rejected'] + len(openings.rejected))
    metric('near_expiry', 'Sắp hết hạn', len(report['near_expiry']))
    metric('unknown_expiry', 'Không rõ hạn', len(report['unknown_expiry']))
    metric('learned', 'Trụ sở mới xác minh', len(learned))

    def attend(level, text, hint):
        note.attention.append({'level': level, 'text': text, 'hint': hint})

    if files:
        attend('action', f'{len(files)} file chờ import vào Nexora Admin: ' + ', '.join(files),
               'Chạy lệnh check, rồi Imported Deals → Import Batches → Upload file.')
    if problem and not agent.vendors:
        attend('action', problem, 'Kiểm tra kết nối và cấu hình AI trước khi thử lại.')
    elif not agent.vendors:
        attend('action', 'Chưa chọn tài khoản OAuth cho agent nên chưa tìm Grand Opening.',
               'Kết nối Codex, Claude, agy, DeepSeek hoặc Gemini API trong Bot Hub, rồi chọn model.')
    elif problem:
        attend('action', 'Agent không chạy được: ' + problem, 'Đăng nhập lại vendor rồi chạy lại.')
    for key, item in report['sources'].items():
        if item['status'] != 'ok':
            attend('warning', f"Nguồn {key} dừng giữa chừng: {item['status']}",
                   'Lượt sau tự thử lại. Lặp lại nhiều ngày thì cần kiểm tra bộ đọc nguồn.')
    names = report['gaps']['industry_unmapped']
    if names:
        attend('warning', 'Chưa có ngành cho: ' + ', '.join(names[:10]),
               'Thêm một dòng vào rules/industry.md.')
    note.sections += [
        {'title': 'Theo nguồn', 'columns': ['Nguồn', 'Đạt', 'Đã xét', 'Trang đọc', 'Tình trạng'],
         'rows': [[key, str(item['accepted']), str(item['candidates']), str(item['pages']),
                   item['status']] for key, item in report['sources'].items()]},
        {'title': 'Lý do loại', 'columns': ['Lý do', 'Số offer'],
         'rows': [[key, str(value)] for key, value in sorted(
             report['rejected_reasons'].items(), key=lambda pair: -pair[1])]},
        {'title': 'File xuất', 'columns': ['File', 'Byte', 'SHA-256'],
         'rows': [[name, str(item['bytes']), item['sha256'][:16]]
                  for name, item in report['files'].items()]}]
