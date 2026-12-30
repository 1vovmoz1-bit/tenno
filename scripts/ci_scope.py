"""Recognize documentation-only PR merge diffs. Uncertainty always means full."""
import os
import re
import subprocess
from pathlib import Path

SHA = re.compile(r'[0-9a-f]{40}')
# An allowlist, not "ignore *.md": e.g. changes to workflow/fixture metadata run everything.
DOC_PATH = re.compile(r'README\.md|docs/(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-]+\.md')


def docs_diff(raw):
    """Parse NUL-delimited raw diff, including both sides of renames as delete/add."""
    fields = raw.split(b'\0')
    if fields.pop() != b'' or not fields or len(fields) % 2:
        return False
    for header, path in zip(fields[::2], fields[1::2]):
        # A regular 0644 text path only, not a symlink, executable or submodule.
        if not re.fullmatch(rb':(?:000000|100644) (?:000000|100644) [0-9a-f]+ [0-9a-f]+ [AMD]', header):
            return False
        if not DOC_PATH.fullmatch(os.fsdecode(path)):
            return False
    return True


def choose(event, base, head, cwd=None):
    if event != 'pull_request' or not SHA.fullmatch(base) or not SHA.fullmatch(head):
        return 'full'
    def git(*args):
        return subprocess.check_output(['git', *args], cwd=cwd, stderr=subprocess.PIPE)
    try:
        # Never mistake a shallow checkout, a branch tip or an old merge for this exact PR.
        parents = git('show', '-s', '--format=%P', 'HEAD').decode('ascii').strip().split()
        if parents != [base, head]:
            return 'full'
        raw = git('diff', '--raw', '--no-renames', '--no-ext-diff', '-z', base, 'HEAD', '--')
        return 'docs' if docs_diff(raw) else 'full'
    except (OSError, UnicodeError, subprocess.CalledProcessError):
        return 'full'


if __name__ == '__main__':
    tier = choose(os.environ.get('GITHUB_EVENT_NAME', ''), os.environ.get('TENNO_PR_BASE', ''),
                  os.environ.get('TENNO_PR_HEAD', ''))
    summary = ('Only plain allowlisted Markdown changed; no runtime checks required.'
               if tier == 'docs' else 'Full Windows regression selected.')
    print(summary)
    for var, record in [('GITHUB_OUTPUT', 'tier=' + tier), ('GITHUB_STEP_SUMMARY', summary)]:
        if var in os.environ:
            with Path(os.environ[var]).open('a', encoding='utf-8') as output:
                print(record, file=output)
