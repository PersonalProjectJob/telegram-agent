"""Command line: crawl, daily, check (pre-upload gate), refresh, mark-imported."""
import argparse
import json
import os
import signal
import sys
import time
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

from . import crawl, daily, export, offers
from .browser import Browser
from .fetch import Client
from .research import LIMITED
from .rules import Industry, policy
from .sources import EASTERN, SOURCES


def _log(text):
    print(text, file=sys.stderr, flush=True)


@contextmanager
def _client(args, rules):
    client = Client(delay=rules['delay_seconds']) if args.no_browser else \
        Browser(delay=rules['browser_delay_seconds'])
    try:
        yield client
    finally:
        client.close(final=True)


def do_crawl(args):
    rules, industry = policy(), Industry()
    if args.target:
        rules['target_per_source'] = args.target
    if args.min_days is not None:
        rules['min_days_left'] = max(0, args.min_days)
    unknown = set(args.industry) - industry.codes
    if unknown:
        raise SystemExit(f'unknown industry code: {", ".join(sorted(unknown))}')
    with _client(args, rules) as client:
        run = crawl.Run(client, rules, industry, registry=daily.registry(args.data),
                        imported=daily.load(args.data / 'imported.json', {}),
                        only_industry=args.industry, only_state=args.state, log=_log)
        report = run.crawl(args.sources)
    report = crawl.save(args.data / 'batches', 'Deals', run.today, run.rows, run.evidence,
                        report, run.rejected)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if run.rows else 1


def _stopped(number, frame):
    raise SystemExit(128 + number)  # lets daily.run record the stop


def do_daily(args):
    signal.signal(signal.SIGTERM, _stopped)
    rules = policy()
    with _client(args, rules) as client:
        report, code = daily.run(args.data, args.activity, client, rules, Industry(), list(SOURCES), _log)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return code


def _row_problems(path, rows, min_days, imported):
    codes, today = Industry().codes, datetime.now(EASTERN).date()
    oldest = (today - timedelta(days=policy()['max_evidence_age_days'])).isoformat()
    done = crawl.imported_marks(imported)
    opening = '_GrandOpening_' in path.name
    for row in rows:
        problems = offers.validate(row, codes, today, min_days, opening)
        if not problems:
            started = row['starts_at'] < today.isoformat()
            if row['external_id'] in imported or done & crawl.marks(
                    row['external_id'], row['business']['name'], row['title'], row['code']):
                problems.append('already imported')
            if row['fetched_at'] < oldest:
                problems.append('evidence is too old; crawl again')
            if opening and started and not row['ends_at']:
                problems.append('opening has passed without an end date')
            if opening and started and LIMITED.search(row['description']):
                problems.append('limited offer has already started')
        yield problems


def _rows(path):
    try:
        rows = json.loads(path.read_text('utf-8'))
    except (OSError, ValueError) as error:
        raise SystemExit(f'{path.name}: cannot be read as JSON ({type(error).__name__})') from None
    return rows if isinstance(rows, list) else []


def _imported(args):
    if not args.data.is_dir():
        raise SystemExit(f'--data {args.data} does not exist, so the import history is unknown')
    return daily.load(args.data / 'imported.json', {})


def check(path, min_days, imported=None):
    """Every problem that must stop an upload of this exact local file."""
    rows, imported = _rows(path), imported or {}
    if not rows:
        return ['file is not a non-empty JSON array'], rows
    problems = [f'{index}: {problem}' for index, found in enumerate(
        _row_problems(path, rows, min_days, imported), 1) for problem in found]
    if any(not isinstance(row, dict) or set(row) != set(offers.KEYS) for row in rows):
        return problems, rows  # too broken to compare
    repeated = [key for key, times in Counter(row['external_id'] for row in rows).items() if times > 1]
    problems += [f'duplicate external_id {key}' for key in repeated]
    return problems + export.compare(path), rows


def _min_days(args):
    return policy()['min_days_left'] if args.min_days is None else max(0, args.min_days)


def do_check(args):
    problems, rows = check(args.file, _min_days(args), _imported(args))
    print(json.dumps({'file': args.file.name, 'rows': len(rows), 'sha256': export.sha256(args.file),
                      'status': 'REVIEW_REQUIRED' if problems else 'LOCAL_READY',
                      'problems': problems}, indent=2))
    return 1 if problems else 0


def do_refresh(args):
    """Write a new batch holding only the rows of an older one that may still be uploaded."""
    imported, rows = _imported(args), _rows(args.file)
    good, evidence, dropped = [], {}, []
    old = daily.load(args.file.with_suffix('.evidence.json'), {}).get('accepted', {})
    for row, problems in zip(rows, _row_problems(args.file, rows, _min_days(args), imported)):
        number = str(row.get('external_id')) if isinstance(row, dict) else ''
        if not problems and number in evidence:
            problems = ['duplicate external_id']
        if problems:
            dropped.append({'external_id': number, 'reason': '; '.join(problems)})
        else:
            good.append(row)
            evidence[row['external_id']] = old.get(row['external_id'])
    group = 'GrandOpening' if '_GrandOpening_' in args.file.name else 'Deals'
    report = {'refreshed_from': args.file.name, 'accepted': len(good), 'rejected': len(dropped),
              'validation': 'DATA_VALIDATED' if good else 'REVIEW_REQUIRED', 'import': 'IMPORT_SKIPPED'}
    if good:
        report = crawl.save(args.file.parent, group, datetime.now(EASTERN).date(), good, evidence,
                            report, dropped)
    print(json.dumps({**report, 'dropped': dropped}, ensure_ascii=False, indent=2))
    return 0 if good else 1


@contextmanager
def _locked(path, tries=50):
    lock = path.with_name(path.name + '.lock')
    for attempt in range(tries):
        try:
            os.close(os.open(lock, os.O_CREAT | os.O_EXCL))
            break
        except FileExistsError:
            time.sleep(0.2)
    else:
        raise SystemExit(f'{lock} exists: another mark-imported is running, or one was interrupted')
    try:
        yield
    finally:
        lock.unlink()


def do_mark(args):
    """Record rows that Nexora Admin confirmed, so later crawls do not repeat them."""
    store = args.data / 'imported.json'
    _imported(args)
    rows, failed = {row['external_id']: row for row in _rows(args.file)}, set(args.failed)
    unknown = failed - set(rows)
    if unknown:
        raise SystemExit(f'not in this file: {", ".join(sorted(unknown))}')
    with _locked(store):
        done = daily.load(store, {})
        for number in rows.keys() - failed:
            row = rows[number]
            done[number] = {'batch': args.batch_id, 'merchant': row['business']['name'],
                            'title': row['title'], 'code': row['code']}
        export.write_json(store, done)
    print(f'{len(rows) - len(failed)} recorded, {len(done)} imported in total')
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog='nexora_deals', description=__doc__)
    parser.add_argument('--data', type=Path, default=Path('nexora-deals-data'))
    parser.add_argument('--no-browser', action='store_true',
                        help='read pages over plain HTTP instead of in Firefox')
    commands = parser.add_subparsers(required=True)
    one = commands.add_parser('crawl', help='crawl Tier 2 sources and write JSON + CSV')
    one.add_argument('--sources', nargs='+', choices=SOURCES, default=list(SOURCES))
    one.add_argument('--target', type=int, help='accepted offers per source')
    one.add_argument('--min-days', type=int, help='minimum days before expiry')
    one.add_argument('--industry', nargs='*', default=[])
    one.add_argument('--state', nargs='*', default=[], help='two-letter HQ states')
    one.set_defaults(run=do_crawl)
    all_ = commands.add_parser('daily', help='unattended run: deals, openings, activity report')
    all_.add_argument('--activity', type=Path, help='Bot Hub activity directory')
    all_.set_defaults(run=do_daily)
    two = commands.add_parser('check', help='validate a local file right before upload')
    two.add_argument('file', type=Path)
    again = commands.add_parser('refresh', help='new batch without expired or imported rows')
    again.add_argument('file', type=Path)
    for command, action in ((two, do_check), (again, do_refresh)):
        command.add_argument('--min-days', type=int, help='minimum days before expiry')
        command.set_defaults(run=action)
    three = commands.add_parser('mark-imported', help='record a batch Admin confirmed')
    three.add_argument('file', type=Path)
    three.add_argument('--batch-id', required=True)
    three.add_argument('--except', dest='failed', nargs='+', action='extend', default=[], metavar='ID',
                       help='external_id of rows that Admin rejected')
    three.set_defaults(run=do_mark)
    args = parser.parse_args(argv)
    return args.run(args)


if __name__ == '__main__':
    sys.exit(main())
