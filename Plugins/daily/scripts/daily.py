"""Local journal and Checkpoint operations. Design: ../IMPLEMENTATION.md."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import date, datetime
import difflib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
import uuid
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

try:
    import plugin_base
    from plugin_base import BaseError, JsonStore, Workspace, result_json
except ImportError:
    # Bootstrap must be useful even before the shared dependency is installed.
    print(json.dumps({"api_version": 1, "ok": False, "data": None,
                      "error": {"code": "missing_base", "message": "Install plugin-base>=1.0,<2 into the selected Python 3.11 environment"}}))
    raise SystemExit(1)


STATES = {"active", "paused", "blocked", "completed", "cancelled", "abandoned"}
TASK_FIELDS = ("goal", "done", "pending", "blockers", "decisions", "evidence", "next_step")
TITLES = ("任务目标", "已完成", "待完成", "阻塞问题", "关键决策", "验证证据", "下一步")
ASSETS = Path(__file__).resolve().parent.parent / "assets"


def fail(code, message):
    raise BaseError(code, message)


def read_json_file(path):
    path = Path(path)
    if not path.is_absolute():
        fail("invalid_path", "Provide an absolute JSON file path")
    return Workspace(path.parent).read_json(path.name)


def text(value, *, empty=False):
    if not isinstance(value, str) or (not empty and not value.strip()):
        fail("invalid_input", "Expected nonempty text")
    if "\x00" in value or "<!-- daily:" in value or "<!-- /daily:" in value or "<!-- task-data:" in value:
        fail("invalid_input", "Text contains reserved document markers")
    return value


def identifier(value, task=False):
    pattern = r"task-\d{8}-[a-z0-9]+(?:-[a-z0-9]+)*" if task else r"[a-z0-9]+(?:-[a-z0-9]+)*"
    if not isinstance(value, str) or len(value) > 100 or not re.fullmatch(pattern, value):
        fail("invalid_input", "Expected a stable lowercase ASCII ID")
    if task:
        day = value[5:13]
        exact_date(f"{day[:4]}-{day[4:6]}-{day[6:]}")
    return value


def exact_date(value):
    try:
        if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            raise ValueError
        return date.fromisoformat(value).isoformat()
    except ValueError:
        fail("invalid_date", "Expected an actual date in YYYY-MM-DD form")


def day_for(value, zone, now=None):
    # Local calendar dates, including tomorrow, must never be derived in UTC.
    return exact_date(value) if value is not None else (now or datetime.now(zone)).astimezone(zone).date().isoformat()


def digest(raw):
    return hashlib.sha256(raw).hexdigest() if raw is not None else None


class Daily:
    def __init__(self, config):
        if sys.version_info[:2] != (3, 11) or plugin_base.API_VERSION != 1 or plugin_base.__version__.split('.')[0] != '1':
            fail("incompatible_runtime", "Requires Python 3.11 and plugin-base 1.x / API 1")
        cfg = read_json_file(config)
        required = {"workspace", "python", "journal_dir", "checkpoint_dir", "state_dir"}
        if not isinstance(cfg, dict) or not required <= cfg.keys() or cfg.keys() - required - {"timezone"}:
            fail("invalid_config", "Expected workspace, python, journal_dir, checkpoint_dir, state_dir and optional timezone only")
        if not all(isinstance(v, str) and v for v in cfg.values()):
            fail("invalid_config", "Configuration values must be nonempty strings")
        root = Path(cfg['workspace'])
        interpreter = Path(cfg['python'])
        if not root.is_absolute() or not root.is_dir() or not interpreter.is_absolute() or not interpreter.is_file():
            fail("invalid_config", "Workspace and Python must be explicit existing absolute paths")
        if (interpreter.resolve() != Path(sys.executable).resolve()
                or interpreter.parent.resolve() != Path(sys.executable).parent.resolve()):
            fail("invalid_config", "Run with the configured Python interpreter")
        self.root = root.resolve()
        self.workspace = Workspace(self.root)
        try:
            self.zone = ZoneInfo(cfg.get('timezone', 'Asia/Shanghai'))
        except (ZoneInfoNotFoundError, ValueError):
            fail("invalid_config", "Timezone must be an available IANA timezone")
        self.dirs = {}
        for key in ('journal_dir', 'checkpoint_dir', 'state_dir'):
            value = cfg[key]
            parts = value.split('/')
            if any(p in ('', '.', '..') or p.startswith('.daily-') or p.startswith('.plugin-base-') for p in parts) or Path(value).is_absolute() or '\x00' in value:
                fail("invalid_config", "Artifact directories must be explicit safe relative paths")
            self.dirs[key] = Path(value)
            self.path(Path(value), directory=True)
        paths = list(self.dirs.values())
        if any(a == b or a in b.parents or b in a.parents for i, a in enumerate(paths) for b in paths[i+1:]):
            fail("invalid_config", "Journal, Checkpoint and state directories must not overlap")

    def path(self, relative, directory=False):
        # These checks apply to Markdown too; Base's JSON scope is not a text API.
        relative = Path(relative)
        if relative.is_absolute() or not relative.parts or '..' in relative.parts:
            fail("invalid_path", "Artifact path leaves the configured workspace")
        current = self.root
        for index, part in enumerate(relative.parts):
            current = current / part
            try:
                info = current.lstat()
            except FileNotFoundError:
                continue
            if stat.S_ISLNK(info.st_mode):
                fail("invalid_path", "Artifact paths may not contain symbolic links")
            is_dir = directory or index < len(relative.parts)-1
            if is_dir and not stat.S_ISDIR(info.st_mode):
                fail("invalid_path", "Expected an artifact directory")
            if not is_dir and (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1):
                fail("invalid_path", "Expected a regular file without hard links")
        return current

    def read(self, relative):
        path = self.path(relative)
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except FileNotFoundError:
            return None
        with os.fdopen(fd, 'rb') as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_nlink > 1:
                fail("invalid_path", "Expected a regular Markdown file")
            raw = stream.read()
        try:
            raw.decode('utf-8')
        except UnicodeError:
            fail("invalid_document", "Markdown must be UTF-8")
        return raw

    def decode(self, raw):
        return raw.decode('utf-8') if raw is not None else ''

    def block(self, markdown, kind, key):
        markers = list(re.finditer(r'<!-- (/?daily):(journal|task):([a-z0-9-]+) -->', markdown))
        if len(markers) != markdown.count('<!-- daily:') + markdown.count('<!-- /daily:'):
            fail("invalid_document", "Unknown or incomplete managed marker")
        opened, seen = None, set()
        for marker in markers:
            identity = (marker[2], marker[3])
            if marker[1] == 'daily':
                if opened is not None or identity in seen:
                    fail("invalid_document", "Nested or duplicate managed block")
                opened = identity
                seen.add(identity)
            elif opened != identity:
                fail("invalid_document", "Unmatched managed block")
            else:
                opened = None
        if opened is not None:
            fail("invalid_document", "Unclosed managed block")
        start, end = f'<!-- daily:{kind}:{key} -->', f'<!-- /daily:{kind}:{key} -->'
        # Reject ambiguous or truncated ownership boundaries instead of guessing.
        if markdown.count(start) != markdown.count(end) or markdown.count(start) > 1:
            fail("invalid_document", "Duplicate or incomplete managed block")
        if start not in markdown:
            return None
        a, b = markdown.index(start), markdown.index(end) + len(end)
        if b <= a or '<!-- daily:' in markdown[a+len(start):b-len(end)]:
            fail("invalid_document", "Invalid managed block boundaries")
        return a, b

    def replace_block(self, markdown, kind, key, body):
        found = self.block(markdown, kind, key)
        block = f'<!-- daily:{kind}:{key} -->\n{body.rstrip()}\n<!-- /daily:{kind}:{key} -->'
        if found:
            return markdown[:found[0]] + block + markdown[found[1]:]
        return markdown + ('' if not markdown or markdown.endswith('\n\n') else '\n\n') + block + '\n'

    def preview(self, relative, before, after):
        self.path(self.dirs['state_dir'], directory=True).mkdir(parents=True, exist_ok=True)
        preview_id = uuid.uuid4().hex
        record = {"version": 1, "target": str(relative), "before": digest(before), "after": after}
        JsonStore(self.workspace).save(self.dirs['state_dir'] / (preview_id + '.json'), record, expected_revision=None)
        return {"preview_id": preview_id, "target": str(relative), "changed": before != after.encode('utf-8'),
                "diff": ''.join(difflib.unified_diff(self.decode(before).splitlines(True), after.splitlines(True), fromfile='before', tofile='after'))}

    def journal(self, request):
        if not isinstance(request, dict) or set(request) - {'date', 'entry_id', 'text'} or not {'entry_id', 'text'} <= request.keys():
            fail("invalid_input", "Journal requires entry_id, text and optional date")
        day = day_for(request.get('date'), self.zone)
        key, body = identifier(request['entry_id']), text(request['text'])
        relative = self.dirs['journal_dir'] / (day + '.md')
        before = self.read(relative)
        markdown = self.decode(before) if before is not None else (ASSETS / 'journal.md').read_text().replace('{date}', day)
        return self.preview(relative, before, self.replace_block(markdown, 'journal', key, body))

    def task_path(self, task_id):
        return self.dirs['checkpoint_dir'] / (identifier(task_id, task=True) + '.md')

    def parse_task(self, markdown, task_id):
        found = self.block(markdown, 'task', task_id)
        if not found:
            fail("invalid_document", "Existing Checkpoint is not a daily task document")
        body = markdown[found[0]:found[1]]
        match = re.search(r'^<!-- task-data: (.+) -->$', body, re.M)
        try:
            if not match or body.count('<!-- task-data:') != 1:
                raise ValueError
            meta = json.loads(match[1])
            expected = {'task_id', 'title', 'status', 'started_at', 'updated_at', 'workspace'}
            if not isinstance(meta, dict) or set(meta) != expected or meta['task_id'] != task_id or meta['status'] not in STATES or not all(isinstance(v, str) for v in meta.values()):
                raise ValueError
            # Section boundaries are part of the managed format, not arbitrary headings.
            sections = re.split(r'^## (' + '|'.join(TITLES) + r')\n', body, flags=re.M)
            if sections[1::2] != list(TITLES):
                raise ValueError
            for key, value in zip(TASK_FIELDS, sections[2::2]):
                meta[key] = value.split('<!-- /daily:')[0].strip()
            return meta
        except (ValueError, TypeError, KeyError):
            fail("invalid_document", "Invalid Checkpoint schema; preserve the file for manual repair")

    def task(self, request):
        allowed = {'task_id', 'title', 'status', 'workspace', *TASK_FIELDS}
        if not isinstance(request, dict) or 'task_id' not in request or set(request) - allowed:
            fail("invalid_input", "Task requires task_id and supported task fields")
        task_id = identifier(request['task_id'], task=True)
        relative = self.task_path(task_id)
        before = self.read(relative)
        markdown = self.decode(before)
        now = datetime.now(self.zone).isoformat(timespec='seconds')
        current = self.parse_task(markdown, task_id) if before is not None else None
        task = dict(current) if current else {'task_id': task_id, 'status': 'active', 'started_at': now, 'updated_at': now, 'workspace': '', **dict.fromkeys(TASK_FIELDS, '未记录')}
        for key, value in request.items():
            task[key] = text(value, empty=key == 'workspace').strip()
        if not current and ('title' not in request or 'goal' not in request):
            fail("invalid_input", "New task requires an explicit title and goal")
        if task['status'] not in STATES:
            fail("invalid_input", "Unknown task status")
        if task['status'] == 'completed' and task['evidence'] == '未记录':
            fail("invalid_input", "Completion requires explicit verification evidence")
        if task['status'] == 'blocked' and task['blockers'] == '未记录':
            fail("invalid_input", "Blocked status requires an explicit blocker")
        if task['workspace'] and (not Path(task['workspace']).is_absolute() or not Path(task['workspace']).is_dir()):
            fail("invalid_input", "Task workspace must be empty or an existing absolute directory")
        if any(re.search(r'^## (' + '|'.join(TITLES) + r')\s*$', task[k], re.M) for k in TASK_FIELDS):
            fail("invalid_input", "Task text may not impersonate managed section headings")
        if current and task == current:
            return self.preview(relative, before, markdown)
        task['updated_at'] = now
        meta = {key: value for key, value in task.items() if key not in TASK_FIELDS}
        # Structured identity lives in the same Markdown file as its readable state.
        body = '<!-- task-data: ' + json.dumps(meta, ensure_ascii=False) + ' -->\n'
        body += '# ' + task['title'].replace('\n', ' ') + '\n\n'
        body += f"状态：{task['status']}\n\n"
        body += '\n\n'.join('## ' + title + '\n\n' + task[key] for key, title in zip(TASK_FIELDS, TITLES))
        if before is None:
            markdown = (ASSETS / 'checkpoint.md').read_text()
        return self.preview(relative, before, self.replace_block(markdown, 'task', task_id, body))

    def resume(self, task_id):
        relative = self.task_path(task_id)
        raw = self.read(relative)
        if raw is None:
            fail("not_found", "Task not found; no replacement task was created")
        markdown = self.decode(raw)
        return {'target': str(relative), 'task': self.parse_task(markdown, task_id), 'markdown': markdown}

    @contextmanager
    def write_lock(self):
        # One business write at a time; Base's private JSON lock is not reusable.
        path = self.path(self.dirs['state_dir'] / '.daily-write.lock')
        fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, 'r+b') as lock:
            if os.fstat(lock.fileno()).st_nlink != 1:
                fail("invalid_path", "Invalid daily lock")
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                fail("locked", "Another daily writer is active; retry after reloading")
            try:
                yield
            finally:
                fcntl.flock(lock, fcntl.LOCK_UN)

    def apply(self, preview_id):
        if not re.fullmatch('[0-9a-f]{32}', preview_id):
            fail("invalid_input", "Invalid preview ID")
        record = JsonStore(self.workspace).load(self.dirs['state_dir'] / (preview_id + '.json')).data
        if not isinstance(record, dict) or set(record) != {'version', 'target', 'before', 'after'} or record['version'] != 1 or not isinstance(record['after'], str) or not isinstance(record['target'], str):
            fail("invalid_document", "Unknown operation preview format")
        relative = Path(record['target'])
        # Even a hand-edited preview cannot target config, PLAN, or another domain.
        if relative.parent not in (self.dirs['journal_dir'], self.dirs['checkpoint_dir']) or relative.suffix != '.md':
            fail("invalid_path", "Preview target is outside daily business directories")
        after = record['after'].encode('utf-8')
        with self.write_lock():
            before = self.read(relative)
            if before == after:
                return {'target': str(relative), 'changed': False}
            if digest(before) != record['before']:
                fail("conflict", "Document changed since preview; reload and obtain a new preview")
            path = self.path(relative)
            path.parent.mkdir(parents=True, exist_ok=True)
            self.path(relative)
            fd, name = tempfile.mkstemp(prefix='.daily-', suffix='.tmp', dir=path.parent)
            try:
                with os.fdopen(fd, 'wb') as stream:
                    stream.write(after)
                    stream.flush()
                    os.fsync(stream.fileno())
                # Catch ordinary edits made while preparing the new file.
                if digest(self.read(relative)) != record['before']:
                    fail("conflict", "Document changed during apply; preserve the current file")
                os.replace(name, path)
                directory_fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    try:
                        os.fsync(directory_fd)
                    except OSError:
                        fail("durability_error", "Document replaced but directory sync failed; read it before retrying")
                finally:
                    os.close(directory_fd)
            finally:
                if os.path.exists(name):
                    os.unlink(name)
        return {'target': str(relative), 'changed': True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('check')
    for name in ('journal', 'task'):
        commands.add_parser(name).add_argument('--request', required=True)
    commands.add_parser('apply').add_argument('--preview', required=True)
    commands.add_parser('resume').add_argument('--task-id', required=True)
    commands.add_parser('show').add_argument('--date')
    args = parser.parse_args()
    try:
        daily = Daily(args.config)
        if args.command == 'check':
            result = {'python': sys.version.split()[0], 'base_version': plugin_base.__version__, 'base_api': plugin_base.API_VERSION, 'timezone': daily.zone.key, 'external_services': 'disabled'}
        elif args.command in ('journal', 'task'):
            result = getattr(daily, args.command)(read_json_file(args.request))
        elif args.command == 'apply':
            result = daily.apply(args.preview)
        elif args.command == 'resume':
            result = daily.resume(args.task_id)
        else:
            day = day_for(args.date, daily.zone)
            raw = daily.read(daily.dirs['journal_dir'] / (day + '.md'))
            if raw is None:
                fail('not_found', 'Journal not found; no facts were inferred')
            result = {'date': day, 'markdown': daily.decode(raw)}
        print(result_json(result), end='')
        return 0
    except BaseError as error:
        print(result_json(error=error), end='')
    except (OSError, UnicodeError, ValueError):
        print(result_json(error=BaseError('io_error', 'Local operation failed; inspect configuration and file access without logging private content')), end='')
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
