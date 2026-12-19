#!/usr/bin/env python3
# Last updated: 2026-12-01 UTC · Claude (Opus 5.5) · clearer done-label when everything was already on GitHub · ONE publisher for the knowledge-graph environment: reads Release Center/kg-queue.txt and publishes each listed change to the right GitHub branch (dev = staging, main only for the backup job and only when Lior says y, lightrag-sandbox = the KG services). Replaces data/tmp-push/push-*.command.
"""Publish everything waiting in the knowledge-graph queue. Started by Release Center/push-kg.command.

Never commits the folder wholesale (it is far behind origin/dev): only the files and patches named in the queue,
each in a temporary worktree based on GitHub's branch, with tests, the privacy check and Lior's OK before pushing.

Queue lines (Release Center/kg-queue.txt):   kind | path | base | note
  patch    a .patch file in the repo root (git format-patch)       -> dev (staging rebuilds)
  dev      a file to copy to dev; base = its blob on origin/dev     -> dev (staging rebuilds)
  backup   a nightly-backup file (no base needed)                   -> dev, and main if Lior answers y; [skip render]
  sandbox  a KG service file; base = its blob on origin/lightrag-sandbox, or "new"
                                                                    -> lightrag-sandbox (LightRAG, intake, GROBID restart)
"base" is the version on GitHub the edit started from. If GitHub now holds something else, someone else changed
the file: that line is NOT published (nothing is overwritten) and stays in the queue.
Published lines move to the "done" section at the bottom of the queue.
"""
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
QUEUE = HERE / 'kg-queue.txt'
HEALTH = os.environ.get('KG_LIGHTRAG_HEALTH_URL', 'https://meatcode-lightrag.onrender.com/health')
KINDS = ('patch', 'dev', 'backup', 'sandbox')
DONE_MARK = '# ---- done (moved here by push-kg.command) ----'
TRAILER = ('\n\nPublished with Release Center/push-kg.command\n'
           'Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>\n'
           'Claude-Session: https://claude.ai/code/session_016zLrAioD466oRJrYG368aU')
BLOB = re.compile(r'^[0-9a-f]{40}$')


class Stop(Exception):
    pass


def run(cmd, cwd=None, check=True, env=None):
    p = subprocess.run(cmd, cwd=str(cwd or ROOT), capture_output=True, text=True, env=env)
    if check and p.returncode != 0:
        raise Stop('%s failed: %s' % (' '.join(cmd[:3]), (p.stderr or p.stdout).strip()[-400:]))
    return p


def git(*args, cwd=None, check=True):
    return run(['git'] + list(args), cwd=cwd, check=check)


def ask(question):
    try:
        return input(question).strip().lower() in ('y', 'yes')
    except EOFError:
        return False


# ── the queue ──────────────────────────────────────────────────────────────────────────────────────────────────────
def parse_queue(text):
    """-> (items, problems). Items keep their line number so the queue can be rewritten afterwards."""
    items, problems = [], []
    for n, raw in enumerate(text.splitlines()):
        line = raw.strip()
        if not line or line.startswith('#'):             # comments, and every line in the done section
            continue
        parts = [p.strip() for p in line.split('|')] + ['', '', '']
        kind, path, base, note = parts[0].lower(), parts[1], parts[2], parts[3]
        if kind not in KINDS:
            problems.append('line %d: unknown kind "%s"' % (n + 1, parts[0])); continue
        if not path or not (ROOT / path).is_file():
            problems.append('line %d: file not found: %s' % (n + 1, path)); continue
        if kind in ('dev', 'sandbox') and not (BLOB.match(base) or base == 'new'):
            problems.append('line %d: %s needs a base (40-character blob or "new")' % (n + 1, path)); continue
        items.append(dict(line=n, raw=raw, kind=kind, path=path, base=base, note=note))
    return items, problems


def rewrite_queue(text, outcomes):
    """Move lines that reached GitHub (or were already there) to the done section, with the date and result."""
    if not outcomes:
        return text
    lines = text.splitlines()
    today = datetime.date.today().isoformat()
    keep, fresh, done = [], [], []
    in_done = False
    for n, raw in enumerate(lines):
        if raw.strip() == DONE_MARK:
            in_done = True
            continue
        if n in outcomes:
            fresh.append('# %s %s: %s' % (today, outcomes[n], raw.strip()))
        elif in_done and raw.strip().startswith('#'):
            done.append(raw)
        elif raw.strip() or not in_done:                 # a waiting line, even one appended below the done section
            keep.append(raw)
    done = fresh + done                                  # newest run first, in queue order
    while keep and not keep[-1].strip():
        keep.pop()
    return '\n'.join(keep + ['', DONE_MARK] + done) + '\n'


# ── helpers ────────────────────────────────────────────────────────────────────────────────────────────────────────
class Worktree:
    def __init__(self, tmp, branch, label=None):
        self.branch, self.path = branch, Path(tmp) / re.sub(r'\W', '-', label or branch)

    def __enter__(self):
        git('worktree', 'add', '--quiet', '--detach', str(self.path), 'origin/' + self.branch)
        return self.path

    def __exit__(self, *exc):
        git('worktree', 'remove', '--force', str(self.path), check=False)
        git('worktree', 'prune', check=False)


def blob_of(path):
    return git('hash-object', str(path)).stdout.strip() if Path(path).is_file() else 'new'


def privacy_ok(wt):
    """The repo's own check reads what git would commit, so the change is staged against the branch first."""
    script = ROOT / 'infra' / 'lightrag-cloud' / 'check_private.sh'
    if not script.is_file():
        raise Stop('privacy check script missing: infra/lightrag-cloud/check_private.sh')
    env = dict(os.environ, CHECK_PRIVATE_ENV_ROOT=str(ROOT))
    p = run(['bash', str(script)], cwd=wt, check=False, env=env)
    print('   ' + (p.stdout or p.stderr).strip().replace('\n', '\n   '))
    return p.returncode == 0


def staged_privacy_ok(wt, branch):
    head = git('rev-parse', 'HEAD', cwd=wt).stdout.strip()
    git('reset', '--quiet', '--soft', 'origin/' + branch, cwd=wt)
    try:
        print('   files: ' + ', '.join(git('diff', '--cached', '--name-only', cwd=wt).stdout.split()))
        return privacy_ok(wt)
    finally:
        git('reset', '--quiet', '--soft', head, cwd=wt)


def run_tests(wt, branch, always=()):
    changed = git('diff', '--name-only', 'origin/' + branch, 'HEAD', '--', 'tests/test_*.py', cwd=wt).stdout.split()
    tests = list(dict.fromkeys([t for t in list(always) + changed if (Path(wt) / t).is_file()]))
    if not tests:
        print('   no tests touch this change')
        return True
    ok = True
    for t in tests:                                      # one process per file: some test files leave modules behind
        p = run([sys.executable, '-m', 'unittest', t], cwd=wt, check=False)
        last = ((p.stderr or p.stdout).strip().splitlines() or ['?'])[-1]
        print('   test %s: %s' % (t, last))
        if p.returncode != 0:
            print('   ' + '\n   '.join((p.stderr or p.stdout).strip().splitlines()[-12:]))
            ok = False
    return ok


def message(items, prefix=''):
    notes = list(dict.fromkeys(i['note'] for i in items if i['note'])) or ['Knowledge-graph update']
    title = prefix + (notes[0] if len(notes) == 1 else 'Knowledge graph: ' + '; '.join(notes))
    if len(title) > 120:
        title = title[:117] + '...'
    body = '\n'.join('- ' + n for n in notes) if len(notes) > 1 else ''
    return title + ('\n\n' + body if body else '') + TRAILER


def copy_named(items, wt):
    """Copy files whose GitHub version is still the one the edit started from. -> (copied, conflicts)."""
    copied, conflicts = [], []
    for i in items:
        theirs, mine = blob_of(Path(wt) / i['path']), blob_of(ROOT / i['path'])
        if i['base'] and theirs not in (i['base'], mine):
            conflicts.append(i); continue
        dest = Path(wt) / i['path']
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(str(ROOT / i['path']), str(dest))
        git('add', i['path'], cwd=wt)
        copied.append(i)
    return copied, conflicts


def patch_subject(path):
    text = Path(path).read_text(encoding='utf-8', errors='replace')
    m = re.search(r'^Subject: (.*(?:\n[ \t].*)*)', text, re.M)
    s = re.sub(r'\n[ \t]+', ' ', m.group(1)) if m else ''
    return re.sub(r'^\[PATCH[^\]]*\]\s*', '', s).strip()


def lightrag_busy():
    """True / False, or None when the state cannot be read."""
    p = run(['curl', '-sS', '-m', '25', HEALTH], check=False)
    try:
        return bool(json.loads(p.stdout).get('pipeline_busy'))
    except (ValueError, AttributeError):
        return None


# ── the three destinations ─────────────────────────────────────────────────────────────────────────────────────────
def publish_dev(items, tmp, outcomes, summary):
    with Worktree(tmp, 'dev') as wt:
        on_dev = set(git('log', 'origin/dev', '-400', '--format=%s').stdout.splitlines())
        applied = []
        for i in [i for i in items if i['kind'] == 'patch']:
            subj = patch_subject(ROOT / i['path'])
            if (subj and subj in on_dev) or git('apply', '--reverse', '--check', str(ROOT / i['path']), cwd=wt, check=False).returncode == 0:
                outcomes[i['line']] = 'already on dev'; print('   already on dev: ' + i['path']); continue
            if git('am', '--quiet', '--3way', str(ROOT / i['path']), cwd=wt, check=False).returncode != 0:
                git('am', '--abort', cwd=wt, check=False)
                summary.append('dev: %s NOT published, it no longer fits today\'s dev (someone edited the same lines)' % i['path'])
                continue
            applied.append(i); print('   applied ' + i['path'])
        files = [i for i in items if i['kind'] == 'dev']
        copied, conflicts = copy_named(files, wt)
        for i in conflicts:
            summary.append('dev: %s NOT published, it changed on GitHub since the edit was prepared' % i['path'])
        if copied:
            if git('diff', '--cached', '--quiet', cwd=wt, check=False).returncode == 0:
                for i in copied:
                    outcomes[i['line']] = 'already on dev'
                copied = []
            else:
                git('commit', '--quiet', '-m', message(copied), cwd=wt)
        if not applied and not copied:
            return
        if not run_tests(wt, 'dev'):
            summary.append('dev: NOT published, tests failed'); return
        if not staged_privacy_ok(wt, 'dev'):
            summary.append('dev: NOT published, the privacy check refused'); return
        git('push', '--quiet', 'origin', 'HEAD:dev', cwd=wt)
        sha = git('rev-parse', '--short', 'HEAD', cwd=wt).stdout.strip()
        for i in applied + copied:
            outcomes[i['line']] = 'published to dev %s' % sha
        summary.append('dev: pushed %s (%d change%s) -> staging rebuilds in 1-2 min'
                       % (sha, len(applied + copied), '' if len(applied + copied) == 1 else 's'))


def publish_backup(items, tmp, to_main, outcomes, summary):
    results = {}
    for branch in ['dev'] + (['main'] if to_main else []):
        git('fetch', '--quiet', 'origin', branch)
        with Worktree(tmp, branch, 'backup-' + branch) as wt:
            copied, _ = copy_named([dict(i, base='') for i in items], wt)
            if git('diff', '--cached', '--quiet', cwd=wt, check=False).returncode == 0:
                results[branch] = 'already on ' + branch; summary.append('backup job on %s: already up to date' % branch); continue
            git('commit', '--quiet', '-m', message(items, '[skip render] '), cwd=wt)
            backup_tests = [i['path'] for i in items if re.match(r'tests/test_.*\.py$', i['path'])]
            if not run_tests(wt, branch, backup_tests):
                summary.append('backup job on %s: NOT published, tests failed' % branch); continue
            if not staged_privacy_ok(wt, branch):
                summary.append('backup job on %s: NOT published, the privacy check refused' % branch); continue
            p = git('push', '--quiet', 'origin', 'HEAD:' + branch, cwd=wt, check=False)
            if p.returncode != 0:
                hint = ' (your GitHub sign-in on this Mac may lack the "workflow" scope)' if 'workflow' in p.stderr else ''
                summary.append('backup job on %s: push failed%s' % (branch, hint)); continue
            sha = git('rev-parse', '--short', 'HEAD', cwd=wt).stdout.strip()
            results[branch] = '%s %s' % (branch, sha)
            summary.append('backup job on %s: pushed %s (no site rebuild)' % (branch, sha))
    if 'dev' in results and (not to_main or 'main' in results):
        vals = list(results.values())
        label = ('already on GitHub (%s)' % ', '.join(v.replace('already on ', '') for v in vals)
                 if all(v.startswith('already') for v in vals) else 'published: ' + ', '.join(vals))
        label += '' if to_main else ' (main not chosen)'
        for i in items:
            outcomes[i['line']] = label


def publish_sandbox(items, tmp, outcomes, summary):
    with Worktree(tmp, 'lightrag-sandbox') as wt:
        copied, conflicts = copy_named(items, wt)
        for i in conflicts:
            summary.append('lightrag-sandbox: %s NOT published, it changed on GitHub since the edit was prepared' % i['path'])
        if not copied:
            return
        if git('diff', '--cached', '--quiet', cwd=wt, check=False).returncode == 0:
            for i in copied:
                outcomes[i['line']] = 'already on lightrag-sandbox'
            summary.append('lightrag-sandbox: already up to date'); return
        print('   files: ' + ', '.join(git('diff', '--cached', '--name-only', cwd=wt).stdout.split()))
        if not privacy_ok(wt):
            summary.append('lightrag-sandbox: NOT published, the privacy check refused'); return
        busy = lightrag_busy()
        if busy:
            summary.append('lightrag-sandbox: NOT published, LightRAG is reading a paper right now (a restart would '
                           'strand it). Run this again when the intake queue is empty.'); return
        if busy is None and not ask('   Could not read whether LightRAG is busy. Restart it anyway? [y/N] '):
            summary.append('lightrag-sandbox: NOT published (you chose to wait)'); return
        git('commit', '--quiet', '-m', message(copied), cwd=wt)
        git('push', '--quiet', 'origin', 'HEAD:lightrag-sandbox', cwd=wt)
        sha = git('rev-parse', '--short', 'HEAD', cwd=wt).stdout.strip()
        for i in copied:
            outcomes[i['line']] = 'published to lightrag-sandbox %s' % sha
        summary.append('lightrag-sandbox: pushed %s -> LightRAG, intake and GROBID restart (1-3 min)' % sha)


# ── main ───────────────────────────────────────────────────────────────────────────────────────────────────────────
def main():
    os.chdir(str(ROOT))
    if (ROOT / '.git' / 'index.lock').exists():
        raise Stop('another Git operation is running (.git/index.lock exists)')
    if not QUEUE.is_file():
        raise Stop('queue file missing: Release Center/kg-queue.txt')
    text = QUEUE.read_text(encoding='utf-8')
    items, problems = parse_queue(text)
    for p in problems:
        print('SKIPPED ' + p)
    if not items:
        print('\nNothing is waiting in the knowledge-graph queue.'); return
    git('worktree', 'prune', check=False)
    git('fetch', '--quiet', 'origin')
    groups = [('dev (staging)', [i for i in items if i['kind'] in ('patch', 'dev')]),
              ('backup job (dev, main if you say so; no site rebuild)', [i for i in items if i['kind'] == 'backup']),
              ('lightrag-sandbox (KG services restart)', [i for i in items if i['kind'] == 'sandbox'])]
    print('\nWaiting to publish:')
    for name, group in groups:
        if group:
            print('  %s' % name)
            for i in group:
                print('    - %s%s' % (i['path'], '  (%s)' % i['note'] if i['note'] else ''))
    if not ask('\nPublish these? Nothing else in the folder is touched. [y/N] '):
        print('Nothing was published.'); return
    to_main = False
    if groups[1][1]:
        to_main = ask('The nightly backup runs from branch main only. Also publish the backup files to main?\n'
                      '(marked [skip render]: the public site is NOT rebuilt) [y/N] ')
    outcomes, summary = {}, []
    tmp = tempfile.mkdtemp(prefix='kg-publish-')
    try:
        for (name, group), step in zip(groups, (publish_dev, publish_backup, publish_sandbox)):
            if not group:
                continue
            print('\n== %s ==' % name)
            try:
                if step is publish_backup:
                    step(group, tmp, to_main, outcomes, summary)
                else:
                    step(group, tmp, outcomes, summary)
            except Stop as e:
                summary.append('%s: STOPPED, %s' % (name.split(' (')[0], e))
    finally:
        git('worktree', 'prune', check=False)
        shutil.rmtree(tmp, ignore_errors=True)
    QUEUE.write_text(rewrite_queue(text, outcomes), encoding='utf-8')
    print('\nDONE.')
    for s in summary or ['nothing needed publishing']:
        print('  - ' + s)
    left = len(items) - len(outcomes)
    print('\n%d line(s) moved to the done section of the queue; %d still waiting.' % (len(outcomes), left))
    print("Tell Claude: 'pushed kg'.")


if __name__ == '__main__':
    try:
        main()
    except Stop as e:
        print('\nSTOPPED: %s\nNothing further was pushed. Tell Claude what this window shows.' % e)
        sys.exit(1)
