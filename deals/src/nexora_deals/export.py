"""Write and re-read the import artifacts: canonical JSON, CSV projection, evidence."""
import csv
import hashlib
import json
from pathlib import Path

COLUMNS = ('deal_id,profile_id,business_name,business_street,business_city,business_state,'
           'business_zip,business_directory_only,business_country,business_opening_date,title,'
           'description,availability,discount_type,discount_value,discount_label,code,image_key,'
           'industry,starts_at,ends_at,source_url,source_name,external_id,fetched_at').split(',')


def _safe(text):
    """Stop spreadsheets from running a cell as a formula."""
    return "'" + text if text[:1] in ('=', '+', '-', '@', '\t', '\r') else text


def flatten(row):
    flat = {}
    for column in COLUMNS:
        if column == 'profile_id':
            value = ''
        elif column.startswith('business_'):
            value = row['business'].get(column.removeprefix('business_'), '')
            value = 'true' if value is True else value
        else:
            value = row[column]
        flat[column] = _safe(value) if isinstance(value, str) else str(value)
    return flat


def free_stem(folder, group, day):
    """First unused name, so an earlier batch is never overwritten."""
    stem, run = f'Nexora_{group}_{day}', 1
    while list(Path(folder).glob(f'{stem}.*')):
        run += 1
        stem = f'Nexora_{group}_{day}_run{run}'
    return stem


def reserve_stem(folder, group, day):
    """Claim a free name by creating its report file, so two runs cannot share one."""
    while True:
        stem = free_stem(folder, group, day)
        try:
            (Path(folder) / f'{stem}.report.json').open('x').close()
            return stem
        except FileExistsError:
            continue


def write_json(path, data):
    temporary = path.with_name(path.name + '.part')
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', 'utf-8', newline='\n')
    temporary.replace(path)


def write_batch(folder, stem, rows):
    if not rows:
        raise ValueError('refusing to write an empty batch')
    path = Path(folder) / f'{stem}.json'
    with path.with_suffix('.csv').open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, COLUMNS)
        writer.writeheader()
        writer.writerows(flatten(row) for row in rows)
    write_json(path, rows)
    problems = compare(path)
    if problems:
        raise RuntimeError('; '.join(problems))
    return path


def compare(path):
    """Re-open both saved files and confirm that they hold the same records."""
    rows = json.loads(Path(path).read_text('utf-8'))
    table = Path(path).with_suffix('.csv')
    if not table.exists():
        return ['matching CSV is missing']
    with table.open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.DictReader(stream)
        lines = list(reader)
    if reader.fieldnames != COLUMNS:
        return ['CSV columns differ from the 25 required']
    if lines != [flatten(row) for row in rows]:
        return ['CSV and JSON hold different records']
    return []


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()
