#!/usr/bin/env python3
# Last updated: 2026-12-12 UTC · Claude (Fable 5.2) · NEW: saves the files people uploaded in the Oracle to a folder, exactly as they were uploaded.
"""Download uploaded Oracle files from the database to this Mac, byte for byte.

python3 pipeline/download_uploaded_files.py                       # staging files -> data/uploaded_files/dev/
python3 pipeline/download_uploaded_files.py --list                # only show what is stored
python3 pipeline/download_uploaded_files.py --id <file_id>        # one file
python3 pipeline/download_uploaded_files.py --env-file .env --environment prod --out ~/Downloads/uploads

Read-only on the database. Every file is checked against the size and sha256 recorded when it was uploaded; a file
that does not match is not written. Names: <date>_<first 8 of the id>_<original name>, so nothing is overwritten.
The folder data/ is not committed. These are people's own files: keep them private.
"""
import argparse
import hashlib
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'server'))
import oracle_uploads  # noqa: E402


def dotenv(path):
    out = {}
    for line in Path(path).read_text(encoding='utf-8', errors='replace').splitlines():
        if '=' in line and not line.lstrip().startswith('#'):
            k, v = line.split('=', 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def target_name(row):
    day = str(row.get('created_at') or '')[:10] or 'undated'
    return '%s_%s_%s' % (day, str(row['file_id'])[:8], oracle_uploads.attachment_name(row['file_name'], row['file_format']))


def save(store, row, environment, folder):
    """Write one file; returns (path, 'saved' | 'already there' | reason it was not written)."""
    full = store.fetch(str(row['file_id']), environment)
    if not full:
        return None, 'not found'
    data = full['content']
    if len(data) != full['size_bytes'] or hashlib.sha256(data).hexdigest() != full['sha256']:
        return None, 'stored bytes do not match the recorded size or sha256'
    path = Path(folder) / re.sub(r'[\\/:]+', '_', target_name(row))
    if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == full['sha256']:
        return path, 'already there'
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.part')
    tmp.write_bytes(data)
    os.replace(tmp, path)
    return path, 'saved'


def main(argv=None, store=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--env-file', default=str(ROOT / '.env.dev'))
    parser.add_argument('--environment', choices=('dev', 'prod'), default='dev')
    parser.add_argument('--out', default=None, help='folder to save into (default data/uploaded_files/<environment>)')
    parser.add_argument('--id', action='append', default=[], help='only this file id (repeatable)')
    parser.add_argument('--list', action='store_true', help='show what is stored and write nothing')
    args = parser.parse_args(argv)
    if store is None:
        if not Path(args.env_file).is_file():
            print('Settings file not found: %s (use --env-file)' % args.env_file, file=sys.stderr)
            return 1
        env = dotenv(args.env_file)
        url = oracle_uploads.database_url({**env, 'APP_ENV': args.environment})
        if not url:
            print('No database address in ' + args.env_file, file=sys.stderr)
            return 1
        store = oracle_uploads.PgStore(url)
    try:
        rows = store.listing(args.environment, 100000)
    except Exception as error:                       # connection errors can carry credentials: name the kind only
        print('The database could not be read: ' + type(error).__name__, file=sys.stderr)
        return 1
    if args.id:
        wanted = {i.lower() for i in args.id}
        rows = [r for r in rows if str(r['file_id']).lower() in wanted]
        missing = wanted - {str(r['file_id']).lower() for r in rows}
        if missing:
            print('No stored file has this id: ' + ', '.join(sorted(missing)), file=sys.stderr)
            return 1
    if args.list:
        for r in rows:
            print('%s  %-5s %9d bytes  %s  %s' % (str(r.get('created_at'))[:16], r['file_format'], r['size_bytes'], r['file_id'], r['file_name']))
        print('%d file(s) stored for %s' % (len(rows), args.environment))
        return 0
    folder = Path(args.out).expanduser() if args.out else ROOT / 'data' / 'uploaded_files' / args.environment
    counts = {}
    for r in rows:
        try:
            path, result = save(store, r, args.environment, folder)
        except Exception as error:
            path, result = None, 'failed: ' + type(error).__name__
        counts[result] = counts.get(result, 0) + 1
        print('%-14s %s' % (result, path or r['file_name']))
    print('%d file(s): %s  ->  %s' % (len(rows), ', '.join('%d %s' % (n, k) for k, n in sorted(counts.items())) or 'nothing to do', folder))
    return 0 if all(k in ('saved', 'already there') for k in counts) else 1


if __name__ == '__main__':
    sys.exit(main())
