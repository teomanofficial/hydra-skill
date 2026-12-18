#!/usr/bin/env python3
"""Hydra: the local store behind the Hydra skill.

Cut one head of the Hydra and two grow. Here every outcome of an idea grows two:
a good one and a bad one. A run saves that tree, what really happened is recorded
against it later, and what the tree missed becomes a note the next run reads.

Everything lives in one SQLite file on this machine (~/.hydra/hydra.db, or
$HYDRA_HOME/hydra.db). Nothing is sent anywhere. Standard library only.

    hydra.py context <domain> "<the idea>" [project]   notes to read before opening the tree
    hydra.py save [file]                               save a run (JSON on stdin or in a file)
    hydra.py outcome <run_id> [file]                   record what really happened
    hydra.py note [id] [file]                          add a note, or change note <id>
    hydra.py notes [active|candidate|retired|all] ["words"]
    hydra.py run <id>                                  one run as JSON, with node ids and outcomes
    hydra.py tree <id>                                 the same run as a readable tree
    hydra.py runs [open|resolved|all] ["words"]        list runs, newest first
    hydra.py metrics                                   how many real negatives the trees had foreseen

Exit 0: done, the answer is JSON on stdout (text for `tree`).
Exit 1: refused; {"error": ..., "problems": [...]} says why. Nothing was saved.
Exit 2: the store itself failed (the file cannot be opened or written). Look with
        `runs` before sending anything again.
"""
import json
import os
import re
import select
import sqlite3
import sys
import traceback
from datetime import date, datetime, timezone

LEVELS = ('quick', 'standard', 'deep')
DECISIONS = ('go', 'change', 'stop', 'undecided')
POLARITIES = ('positive', 'negative')
PROBABILITIES = ('low', 'medium', 'high', 'unknown')
ACTION_KINDS = ('prevent', 'reduce', 'detect', 'recover', 'accept')
OUTCOME_KINDS = ('happened', 'did_not_happen', 'miss', 'result')
OUTCOME_SOURCES = ('user', 'measured', 'agent')
COUNTED_SOURCES = ('user', 'measured')  # an agent's own opinion is never evidence
NOTE_STATUSES = ('candidate', 'active', 'retired')
NOTE_SOURCES = ('user', 'agent')
ACTORS = ('user', 'agent')
INT64_MAX = 9223372036854775807

LIMITS = {
    'max_depth': 10,
    'max_nodes': 120,                       # hard stop for one run
    'node_budget': {'quick': 15, 'standard': 30, 'deep': 60},  # what the skill aims for; reported, not enforced
    'serious_score': 7,                     # a negative this bad needs an action and a signal
    'critical_score': 9,                    # this bad, or irreversible: acted on whatever the probability
    'context_notes': 8,
    'context_candidates': 3,
    'promote_at_evidence_runs': 2,          # candidate -> active
    'dead_weight_checked': 10,              # agent note read this often and never matched: retired
    'false_alarm_retire': 3,                # agent note with this many false-alarm runs, and more than its hits: retired
}

SCHEMA_VERSION = 1  # kept in the file as PRAGMA user_version; raise it with every change of SCHEMA

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  idea TEXT NOT NULL,
  domain TEXT NOT NULL DEFAULT 'general',
  project TEXT,
  level TEXT NOT NULL DEFAULT 'standard',
  agent TEXT,
  subject_ref TEXT,
  alternatives TEXT NOT NULL DEFAULT '[]',
  decision TEXT NOT NULL DEFAULT 'undecided',
  summary TEXT,
  final_text TEXT,
  rounds INTEGER NOT NULL DEFAULT 1,
  status TEXT NOT NULL DEFAULT 'open',
  resolved_at TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS notes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  domain TEXT NOT NULL DEFAULT 'general',
  project TEXT,
  title TEXT NOT NULL,
  body TEXT NOT NULL,
  applies_when TEXT,
  status TEXT NOT NULL DEFAULT 'candidate',
  source TEXT NOT NULL,
  evidence_run_ids TEXT NOT NULL DEFAULT '[]',
  helpful_count INTEGER NOT NULL DEFAULT 0,
  harmful_count INTEGER NOT NULL DEFAULT 0,
  shown_count INTEGER NOT NULL DEFAULT 0,
  checked_count INTEGER NOT NULL DEFAULT 0,
  review_at TEXT,
  retired_at TEXT,
  retired_reason TEXT,
  created_from_run_id INTEGER REFERENCES runs(id) ON DELETE SET NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS nodes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
  parent_id INTEGER REFERENCES nodes(id) ON DELETE CASCADE,
  part TEXT NOT NULL,
  round INTEGER NOT NULL DEFAULT 1,
  depth INTEGER NOT NULL,
  polarity TEXT NOT NULL,
  text TEXT NOT NULL,
  score INTEGER NOT NULL,
  probability TEXT NOT NULL DEFAULT 'unknown',
  irreversible INTEGER NOT NULL DEFAULT 0,
  action_kind TEXT,
  action TEXT,
  signal TEXT,
  note_id INTEGER REFERENCES notes(id) ON DELETE SET NULL,
  outcome TEXT NOT NULL DEFAULT 'unknown',
  position INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_nodes_run ON nodes(run_id, position);
CREATE TABLE IF NOT EXISTS outcomes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
  node_id INTEGER REFERENCES nodes(id) ON DELETE CASCADE,
  kind TEXT NOT NULL,
  mitigated INTEGER,
  text TEXT NOT NULL,
  severity INTEGER,
  source TEXT NOT NULL,
  note_id INTEGER REFERENCES notes(id) ON DELETE SET NULL,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_outcomes_run ON outcomes(run_id);
CREATE TABLE IF NOT EXISTS note_exposures (
  run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
  note_id INTEGER NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
  as_candidate INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (run_id, note_id)
);
CREATE TABLE IF NOT EXISTS note_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  note_id INTEGER NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
  op TEXT NOT NULL,
  actor TEXT NOT NULL,
  run_id INTEGER,
  detail TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL
);
"""


class Refused(Exception):
    """The request breaks a rule. Nothing is saved."""

    def __init__(self, message, problems=None):
        super().__init__(message)
        self.problems = problems


# ---- small helpers ---------------------------------------------------------------

def now():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def s(v):
    return '' if v is None else str(v).strip()


def has(v):
    return v is not None and v != ''


def opt_text(v, limit, field):
    text = s(v)
    if not text:
        return None
    if len(text) > limit:
        raise Refused('%s is too long (%d characters at most)' % (field, limit))
    return text


def one_of(v, allowed, fallback, field):
    text = s(v).lower()
    if not text:
        if fallback is None:
            raise Refused('%s is required: %s' % (field, ', '.join(allowed)))
        return fallback
    if text not in allowed:
        raise Refused('%s must be one of: %s' % (field, ', '.join(allowed)))
    return text


def as_int(v):
    """A whole number sent as 7, 7.0 or "7". None for anything else: true is not a number."""
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, float) and v.is_integer():
        return int(v)
    if isinstance(v, str) and re.fullmatch(r'-?\d+', v.strip()):
        return int(v.strip())
    return None


def int_in(v, low, high, fallback, field):
    if not has(v):
        return fallback
    n = as_int(v)
    if n is None or n < low or n > high:
        raise Refused('%s must be a whole number from %d to %d' % (field, low, high))
    return n


def bool_or_none(v, field):
    """True, False, or None when it was not sent. Anything else is refused, never guessed."""
    if v is None:
        return None
    if not isinstance(v, bool):
        raise Refused('%s must be true or false' % field)
    return v


def id_of(v, field):
    n = as_int(v)
    if n is None or n <= 0 or n > INT64_MAX:
        raise Refused('%s must be a positive whole number' % field)
    return n


def id_list(v, field):
    if not has(v):
        return []
    if not isinstance(v, list):
        raise Refused('%s must be a list of ids' % field)
    out = []
    for x in v:
        n = id_of(x, field)
        if n not in out:
            out.append(n)
    return out


def norm_domain(v):
    text = s(v).lower() or 'general'
    if not re.fullmatch(r'[a-z0-9][a-z0-9_.-]{0,59}', text):
        raise Refused('domain must be a short lower-case tag like "general", "code" or "email.cold"')
    return text


def date_or_none(v, field):
    text = s(v)
    if not text:
        return None
    try:
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', text):
            raise ValueError
        date.fromisoformat(text)
    except ValueError:
        raise Refused('%s must be a real date like 2027-01-31' % field)
    return text


_FOLD = str.maketrans({'\u0130': 'i', 'I': 'i', '\u0131': 'i'})  # Turkish dotted and dotless i


def fold(text):
    """Lower-case for matching, in any language: casefold, with the Turkish i's as one letter."""
    return s(text).translate(_FOLD).casefold()


def part_key(text):
    """Two spellings of one part name are one part: case and spacing do not split a tree."""
    return ' '.join(fold(text).split())


def words(text):
    return [w for w in re.findall(r'\w+', fold(text)) if len(w) >= 2]


def word_hits(query_words, text):
    """How many of the query words begin a word of the text."""
    have = words(text)
    return sum(1 for q in query_words if any(w.startswith(q) for w in have))


# ---- database --------------------------------------------------------------------

def home():
    return os.environ.get('HYDRA_HOME') or os.path.join(os.path.expanduser('~'), '.hydra')


class StoreError(Exception):
    """The store itself cannot be used. Nothing about the request is wrong."""


def open_db(path=None):
    if path is None:
        os.makedirs(home(), mode=0o700, exist_ok=True)  # ideas are private: the folder is the user's only
        path = os.path.join(home(), 'hydra.db')
    db = sqlite3.connect(path, timeout=30, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys = ON')
    version = db.execute('PRAGMA user_version').fetchone()[0]
    if version == 0:
        # A new file. One process creates the tables; another that starts at the
        # same moment waits here, then finds them made.
        with transaction(db):
            if db.execute('PRAGMA user_version').fetchone()[0] == 0:
                for statement in SCHEMA.split(';'):
                    if statement.strip():
                        db.execute(statement)
                db.execute('PRAGMA user_version = %d' % SCHEMA_VERSION)
    elif version > SCHEMA_VERSION:
        db.close()
        raise StoreError('%s was written by a newer hydra.py (store version %d, this one reads %d). Update the skill.'
                         % (path, version, SCHEMA_VERSION))
    return db


class transaction:
    """All or nothing. IMMEDIATE: two writers queue up instead of failing halfway."""

    def __init__(self, db):
        self.db = db

    def __enter__(self):
        self.db.execute('BEGIN IMMEDIATE')
        return self.db

    def __exit__(self, kind, value, trace):
        self.db.execute('ROLLBACK' if kind else 'COMMIT')
        return False


def rows(db, sql, params=()):
    return [dict(r) for r in db.execute(sql, params).fetchall()]


def one(db, sql, params=()):
    r = db.execute(sql, params).fetchone()
    return dict(r) if r else None


def marks(values):
    return ','.join('?' for _ in values)


def new_changes():
    return {'created_notes': [], 'promoted': [], 'demoted': [], 'retired': [], 'restored': []}


# ---- notes -----------------------------------------------------------------------

def note_out(r):
    d = dict(r)
    d['evidence_run_ids'] = json.loads(d.get('evidence_run_ids') or '[]')
    d['review_due'] = bool(d.get('review_at') and d['review_at'] <= date.today().isoformat())
    return d


def log_event(db, note_id, op, actor, run_id=None, detail=None):
    db.execute('INSERT INTO note_events (note_id, op, actor, run_id, detail, created_at) VALUES (?, ?, ?, ?, ?, ?)',
               (note_id, op, actor, run_id, json.dumps(detail or {}, ensure_ascii=False), now()))


def recompute_note(db, note_id, run_id=None, changes=None):
    """Rebuild a note from the outcome rows: its counters, and for an agent's note
    the status the system gives it.

    Counting is per RUN, not per node: a part evaluated again in round 2, or two
    nodes that cite the same note, are one event.
      hits          runs where the note was right: a negative it prompted happened,
                    or a miss was linked to it (that is what evidence_run_ids holds)
      false alarms  runs where a likely negative it prompted did not happen and no
                    action had been taken, plus the user's "misleading" marks
      checked       runs it was read in that are resolved AND carry at least one
                    counted outcome (a run closed with nothing recorded says nothing)

    Status of an agent's note, in this order:
      retired    3 false-alarm runs and more of them than hits; or read in 10
                 checked runs and matched in none of them (the run it was born in
                 does not count as a match)
      active     hits from 2 runs
      candidate  otherwise
    The status follows the numbers both ways: when the outcome that retired or
    promoted a note is corrected, the note goes back. A note retired by hand stays
    retired, and the user's own notes are moved only by the user.
    """
    note = one(db, 'SELECT id, title, status, source, created_from_run_id, retired_reason FROM notes WHERE id = ?', (note_id,))
    if not note:
        return
    counted = COUNTED_SOURCES
    cited = rows(db,
                 'SELECT o.kind, o.mitigated, o.run_id, n.probability FROM outcomes o JOIN nodes n ON n.id = o.node_id '
                 "WHERE n.note_id = ? AND n.polarity = 'negative' AND o.source IN (%s)" % marks(counted),
                 (note_id,) + counted)
    linked = rows(db, "SELECT run_id FROM outcomes WHERE note_id = ? AND kind = 'miss' AND source IN (%s)" % marks(counted),
                  (note_id,) + counted)
    shown = rows(db,
                 'SELECT r.status, EXISTS (SELECT 1 FROM outcomes o WHERE o.run_id = r.id AND o.source IN (%s)) AS has_counted '
                 'FROM note_exposures e JOIN runs r ON r.id = e.run_id WHERE e.note_id = ?' % marks(counted),
                 counted + (note_id,))
    hit_runs = {c['run_id'] for c in cited if c['kind'] == 'happened'}
    false_alarms = len({c['run_id'] for c in cited
                        if c['kind'] == 'did_not_happen' and c['mitigated'] == 0 and c['probability'] == 'high'})
    prevented = len({c['run_id'] for c in cited if c['kind'] == 'did_not_happen' and c['mitigated'] == 1})
    user_harmful = one(db, "SELECT count(*) AS n FROM note_events WHERE note_id = ? AND op = 'harmful' AND actor = 'user'", (note_id,))['n']
    evidence = sorted(hit_runs | {x['run_id'] for x in linked})
    checked = sum(1 for x in shown if x['status'] == 'resolved' and x['has_counted'])
    last_retire = one(db, "SELECT actor FROM note_events WHERE note_id = ? AND op = 'retire' ORDER BY id DESC LIMIT 1", (note_id,))
    hits = len(evidence)
    harmful = false_alarms + user_harmful
    db.execute('UPDATE notes SET helpful_count = ?, harmful_count = ?, evidence_run_ids = ?, shown_count = ?, checked_count = ? WHERE id = ?',
               (len(hit_runs), harmful, json.dumps(evidence), len(shown), checked, note_id))
    if note['source'] != 'agent':
        return

    matched_since_born = len([r for r in evidence if r != note['created_from_run_id']]) + prevented
    reason = None
    if harmful >= LIMITS['false_alarm_retire'] and harmful > hits:
        reason = 'More false alarms than hits: %d against %d.' % (harmful, hits)
    elif checked >= LIMITS['dead_weight_checked'] and matched_since_born == 0:
        reason = 'Read in %d runs with a recorded outcome and never matched one.' % checked
    earned = 'active' if hits >= LIMITS['promote_at_evidence_runs'] else 'candidate'
    brief = {'id': note_id, 'title': note['title']}

    if note['status'] == 'retired':
        if not last_retire or last_retire['actor'] != 'system':
            return  # retired by hand
        if reason:
            if reason != note['retired_reason']:
                db.execute('UPDATE notes SET retired_reason = ? WHERE id = ?', (reason, note_id))
            return
        db.execute('UPDATE notes SET status = ?, retired_at = NULL, retired_reason = NULL, updated_at = ? WHERE id = ?',
                   (earned, now(), note_id))
        log_event(db, note_id, 'restore', 'system', run_id, {'to': earned, 'why': 'what retired it no longer stands'})
        if changes is not None:
            changes['restored'].append(dict(brief, status=earned))
        return
    if reason:
        db.execute("UPDATE notes SET status = 'retired', retired_at = ?, retired_reason = ?, updated_at = ? WHERE id = ?",
                   (now(), reason, now(), note_id))
        log_event(db, note_id, 'retire', 'system', run_id, {'reason': reason})
        if changes is not None:
            changes['retired'].append(dict(brief, reason=reason))
        return
    if note['status'] != earned:
        db.execute('UPDATE notes SET status = ?, updated_at = ? WHERE id = ?', (earned, now(), note_id))
        op = 'promote' if earned == 'active' else 'demote'
        log_event(db, note_id, op, 'system', run_id, {'evidence_run_ids': evidence})
        if changes is not None:
            changes['promoted' if earned == 'active' else 'demoted'].append(dict(brief, evidence_run_ids=evidence))


def note_fields(body, partial=False):
    """Note fields from a request. In a partial update a field that is absent or
    null is left alone, except applies_when and review_at, where null or '' clears."""
    def sent(key):
        return not partial or body.get(key) is not None

    def sent_or_cleared(key):
        return not partial or key in body

    out = {}
    if sent('title'):
        title = s(body.get('title'))
        if not title:
            raise Refused('title is required')
        if len(title) > 120:
            raise Refused('title is too long (120 characters at most)')
        out['title'] = title
    if sent('body'):
        text = s(body.get('body'))
        if not text:
            raise Refused('body is required: what goes wrong, how likely, how bad, what catches it')
        if len(text) > 600:
            raise Refused('body is too long (600 characters at most)')
        out['body'] = text
    if sent_or_cleared('applies_when'):
        out['applies_when'] = opt_text(body.get('applies_when'), 300, 'applies_when')
    if sent('domain'):
        out['domain'] = norm_domain(body.get('domain'))
    if sent_or_cleared('review_at'):
        out['review_at'] = date_or_none(body.get('review_at'), 'review_at')
    if sent_or_cleared('project'):
        out['project'] = opt_text(body.get('project'), 80, 'project')
    return out


def insert_note(db, body, run_id=None, evidence=(), defaults=None):
    """A note is general unless a project is named on the note itself. It does NOT
    take the project of the run it came from: a lesson learned in one project holds
    in the next, and a project-only note is invisible to a read without that project."""
    if not isinstance(body, dict):
        raise Refused('a note must be an object: {title, body, ...}')
    merged = dict(defaults or {})
    merged.update({k: v for k, v in body.items() if v is not None})
    f = note_fields(merged)
    source = one_of(body.get('source'), NOTE_SOURCES, 'agent', 'source')
    status = 'active' if source == 'user' else 'candidate'  # the user's own note is active at once
    cur = db.execute(
        'INSERT INTO notes (domain, project, title, body, applies_when, status, source, evidence_run_ids, review_at, '
        'created_from_run_id, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
        (f['domain'], f.get('project'), f['title'], f['body'], f['applies_when'], status, source,
         json.dumps(list(evidence)), f['review_at'], run_id, now(), now()))
    log_event(db, cur.lastrowid, 'add', source, run_id, {'status': status})
    return cur.lastrowid


def note_row(db, note_id):
    r = one(db, 'SELECT * FROM notes WHERE id = ?', (note_id,))
    if not r:
        raise Refused('note not found: %s' % note_id)
    return note_out(r)


def run_exists(db, run_id):
    if not one(db, 'SELECT id FROM runs WHERE id = ?', (run_id,)):
        raise Refused('run not found: %s' % run_id)


def create_note(db, body):
    if not isinstance(body, dict):
        raise Refused('a note must be an object: {title, body, ...}')
    run_id = id_of(body['run_id'], 'run_id') if has(body.get('run_id')) else None
    with transaction(db):
        if run_id:
            run_exists(db, run_id)
        note_id = insert_note(db, body, run_id)
    return {'note': note_row(db, note_id)}


def get_note(db, note_id):
    note = note_row(db, id_of(note_id, 'id'))
    events = rows(db, 'SELECT id, op, actor, run_id, detail, created_at FROM note_events WHERE note_id = ? ORDER BY id DESC LIMIT 100', (note['id'],))
    for e in events:
        e['detail'] = json.loads(e['detail'] or '{}')
    runs = []
    if note['evidence_run_ids']:
        runs = rows(db, 'SELECT id, idea, domain, status, created_at FROM runs WHERE id IN (%s) ORDER BY id' % marks(note['evidence_run_ids']),
                    tuple(note['evidence_run_ids']))
    return {'note': note, 'events': events, 'evidence_runs': runs}


def list_notes(db, status=None, domain=None, q=None):
    st = s(status).lower() or 'active'
    if st != 'all' and st not in NOTE_STATUSES:
        raise Refused('status must be one of: %s, all' % ', '.join(NOTE_STATUSES))
    notes = [note_out(r) for r in rows(db, 'SELECT * FROM notes')]
    if st != 'all':
        notes = [n for n in notes if n['status'] == st]
    if s(domain):
        d = norm_domain(domain)
        notes = [n for n in notes if n['domain'] == d or n['domain'].startswith(d + '.')]
    qw = words(q)
    if s(q):
        notes = [n for n in notes if qw and word_hits(qw, ' '.join([n['title'], n['body'], n['applies_when'] or '']))]
    order = {'active': 0, 'candidate': 1, 'retired': 2}
    notes.sort(key=lambda n: n['updated_at'], reverse=True)
    notes.sort(key=lambda n: (order[n['status']], n['domain'], -n['helpful_count']))
    return {'notes': notes, 'count': len(notes)}


def update_note(db, note_id, patch):
    """Edit a note, change its status, or mark it harmful. Any change of the text by
    the user makes it the user's note (those are never retired automatically).
    Only the user can activate a note by hand."""
    if not isinstance(patch, dict):
        raise Refused('the change must be an object')
    note_id = id_of(note_id, 'id')
    actor = one_of(patch.get('actor'), ACTORS, 'agent', 'actor')
    changes = new_changes()
    with transaction(db):
        before = one(db, 'SELECT * FROM notes WHERE id = ?', (note_id,))
        if not before:
            raise Refused('note not found: %s' % note_id)
        f = note_fields(patch, partial=True)
        changed = {k: [before[k], v] for k, v in f.items() if before[k] != v}
        if changed:
            sets = ', '.join('%s = ?' % k for k in changed)
            text_changed = any(k in changed for k in ('title', 'body', 'applies_when'))
            extra = ", source = 'user'" if actor == 'user' and text_changed else ''
            db.execute('UPDATE notes SET %s, updated_at = ?%s WHERE id = ?' % (sets, extra),
                       tuple(v[1] for v in changed.values()) + (now(), note_id))
            log_event(db, note_id, 'edit', actor, None, {'changed': changed})

        mark = s(patch.get('mark')).lower()
        if mark:
            if mark != 'harmful':
                raise Refused('mark must be "harmful"')
            mark_run = id_of(patch['run_id'], 'run_id') if has(patch.get('run_id')) else None
            if mark_run:
                run_exists(db, mark_run)
            log_event(db, note_id, 'harmful', actor, mark_run, {'reason': opt_text(patch.get('reason'), 500, 'reason')})

        status = s(patch.get('status')).lower()
        if status and status != before['status']:
            if status == 'retired':
                reason = opt_text(patch.get('reason'), 500, 'reason') or ('Retired by the user.' if actor == 'user' else 'Retired by an agent.')
                db.execute("UPDATE notes SET status = 'retired', retired_at = ?, retired_reason = ?, updated_at = ? WHERE id = ?",
                           (now(), reason, now(), note_id))
                log_event(db, note_id, 'retire', actor, None, {'reason': reason})
            elif status == 'active':
                if actor != 'user':
                    raise Refused('only the user activates a note by hand; an agent note becomes active on evidence from two runs')
                db.execute("UPDATE notes SET status = 'active', source = 'user', retired_at = NULL, retired_reason = NULL, updated_at = ? WHERE id = ?",
                           (now(), note_id))
                log_event(db, note_id, 'restore' if before['status'] == 'retired' else 'promote', actor, None, {'from': before['status']})
            else:
                raise Refused('status must be "active" or "retired"')
        recompute_note(db, note_id, None, changes)
    out = {'note': note_row(db, note_id)}
    out.update({k: v for k, v in changes.items() if k != 'created_notes'})
    if out['note']['source'] == 'user' and out['note']['status'] == 'candidate':
        out['hint'] = ('This note is the user\'s now and still a candidate: the numbers no longer move it. '
                       'It is read in every run only after the user says so: status "active" with actor "user".')
    return out


# ---- context: what a run reads before it opens the tree --------------------------

def slim_note(n):
    return {'id': n['id'], 'title': n['title'], 'body': n['body'], 'applies_when': n['applies_when'],
            'domain': n['domain'], 'project': n['project'], 'source': n['source'],
            'hits': n['helpful_count'], 'false_alarms': n['harmful_count'], 'review_due': n['review_due']}


def tag_closeness(note_tag, run_tag):
    """How close the tag of a note is to the tag of a run: a pair to sort by, the
    larger the closer, or None when the two have nothing to do with each other.

      4  the same tag
      3  a parent of the run's tag (email for email.cold); the deeper the closer
      2  a child of it (email.cold.b2b); the shallower the closer
      1  general: it holds for everything
      0  another tag of the same family (email.newsletter)

    A tag is a free word chosen by whoever saved the run, and two sessions tag the
    same kind of work a little differently. A near tag is still read. It only
    comes later in the list.
    """
    if note_tag == run_tag:
        return (4, 0)
    if note_tag == 'general':
        return (1, 0)
    depth = note_tag.count('.')
    if run_tag.startswith(note_tag + '.'):
        return (3, depth)
    if note_tag.startswith(run_tag + '.'):
        return (2, -depth)
    if note_tag.split('.')[0] == run_tag.split('.')[0]:
        return (0, 0)
    return None


def tags_in_use(db, limit=20):
    """The tags that notes and runs already carry, most used first, so that a new
    run can take the tag its kind of work already has."""
    tags = {}
    for kind, sql in (('notes', "SELECT domain, count(*) AS n FROM notes WHERE status <> 'retired' GROUP BY domain"),
                      ('runs', 'SELECT domain, count(*) AS n FROM runs GROUP BY domain')):
        for r in rows(db, sql):
            tags.setdefault(r['domain'], {'tag': r['domain'], 'notes': 0, 'runs': 0})[kind] = r['n']
    return sorted(tags.values(), key=lambda t: (-(t['notes'] + t['runs']), t['tag']))[:limit]


def get_context(db, domain=None, q=None, project=None):
    """The notes a run reads. Closeness of the tag decides first (tag_closeness).
    Within a tier a note of the run's project comes first, then the words of the
    idea rank. Words alone never lift a general note over one written for this
    kind of work."""
    d = norm_domain(domain)
    proj = fold(project) or None
    qw = sorted(set(words(q)))

    def pick(status, limit, need_evidence):
        found = []
        for r in rows(db, 'SELECT * FROM notes WHERE status = ?', (status,)):
            n = note_out(r)
            close = tag_closeness(n['domain'], d)
            if close is None or (n['project'] and fold(n['project']) != proj) or (need_evidence and not n['evidence_run_ids']):
                continue
            n['_close'] = close
            n['_rank'] = 2 * word_hits(qw, n['title']) + word_hits(qw, ' '.join([n['body'], n['applies_when'] or ''])) if qw else 0
            found.append(n)
        found.sort(key=lambda n: n['updated_at'], reverse=True)
        found.sort(key=lambda n: (n['_close'], 1 if n['project'] else 0, n['_rank'], n['helpful_count']), reverse=True)
        return found[:limit]

    active = pick('active', LIMITS['context_notes'], False)
    # A candidate is shown only once it has counted evidence from one run, and only to be checked.
    candidates = pick('candidate', LIMITS['context_candidates'], True)
    return {
        'domain': d,
        'notes': [slim_note(n) for n in active],
        'candidates': [dict(slim_note(n), evidence_runs=len(n['evidence_run_ids'])) for n in candidates],
        'tags_in_use': tags_in_use(db),
        'limits': {'max_depth': LIMITS['max_depth'], 'node_budget': LIMITS['node_budget'],
                   'serious_score': LIMITS['serious_score'], 'critical_score': LIMITS['critical_score']},
    }


# ---- runs ------------------------------------------------------------------------

def prepare_nodes(raw):
    """Validate the node list of a run and work out depth, part and round for each
    node. Returns nodes ordered parents-first. Every problem is reported at once.
    Nothing is coerced: a value of the wrong type is a problem, not a guess."""
    if not isinstance(raw, list) or not raw:
        raise Refused('nodes is required: at least one node')
    if len(raw) > LIMITS['max_nodes']:
        raise Refused('too many nodes (%d); %d at most in one run' % (len(raw), LIMITS['max_nodes']))
    problems = []
    by_key = {}
    for i, n in enumerate(raw):
        where = 'node %d' % (i + 1)
        if not isinstance(n, dict):
            problems.append('%s: not an object' % where)
            continue
        key = s(n.get('key'))
        if not key:
            problems.append('%s: key is required' % where)
            continue
        if key in by_key:
            problems.append('%s: key "%s" is used twice' % (where, key))
            continue
        at = '%s (%s)' % (where, key)
        polarity = s(n.get('polarity')).lower()
        if polarity not in POLARITIES:
            problems.append('%s: polarity must be positive or negative' % at)
        text = s(n.get('text'))
        if not text:
            problems.append('%s: text is required' % at)
        elif len(text) > 500:
            problems.append('%s: text is longer than 500 characters' % at)

        # "-8" is how a negative is written in the tree, so the sign is accepted there and only there.
        score = as_int(n.get('score'))
        if score is not None and score < 0:
            if polarity == 'positive':
                problems.append('%s: a positive outcome cannot have a negative score (%d); if it is bad, its polarity is negative' % (at, score))
            score = -score
        if score is None or score < 1 or score > 10:
            problems.append('%s: score must be a whole number from 1 to 10' % at)
            score = 0

        probability = s(n.get('probability')).lower() or 'unknown'
        if probability not in PROBABILITIES:
            problems.append('%s: probability must be one of %s (a band, never a percentage)' % (at, ', '.join(PROBABILITIES)))

        # A wrong type here must not quietly become false and switch the action rule off.
        irreversible = False
        if n.get('irreversible') is not None:
            if not isinstance(n['irreversible'], bool):
                problems.append('%s: irreversible must be true or false' % at)
            else:
                irreversible = n['irreversible'] and polarity == 'negative'

        action_kind = s(n.get('action_kind')).lower() or None
        if action_kind and action_kind not in ACTION_KINDS:
            problems.append('%s: action_kind must be one of %s' % (at, ', '.join(ACTION_KINDS)))
        action = s(n.get('action')) or None
        signal = s(n.get('signal')) or None
        if action and len(action) > 500:
            problems.append('%s: action is longer than 500 characters' % at)
        if signal and len(signal) > 500:
            problems.append('%s: signal is longer than 500 characters' % at)
        note_id = None
        if has(n.get('note_id')):
            try:
                note_id = id_of(n['note_id'], 'note_id')
            except Refused:
                problems.append('%s: note_id must be a note id' % at)
        by_key[key] = {
            'key': key, 'index': i, 'parent_key': s(n.get('parent')) or None, 'part': s(n.get('part')),
            'raw_round': n.get('round'), 'polarity': polarity, 'text': text, 'score': score,
            'probability': probability, 'irreversible': irreversible, 'action_kind': action_kind,
            'action': action, 'signal': signal, 'note_id': note_id, 'depth': 0, 'round': 1,
        }

    def resolve(node, trail):
        if node['depth']:
            return True
        if node['key'] in trail:
            problems.append('node "%s": the parent links form a loop' % node['key'])
            return False
        trail.add(node['key'])
        if not node['parent_key']:
            if not node['part']:
                problems.append('node "%s": part is required on a node without a parent (the part of the idea it belongs to)' % node['key'])
            elif len(node['part']) > 200:
                problems.append('node "%s": part is longer than 200 characters' % node['key'])
            rnd = as_int(node['raw_round']) if has(node['raw_round']) else 1
            if rnd is None or rnd < 1 or rnd > 3:
                problems.append('node "%s": round must be 1, 2 or 3' % node['key'])
                rnd = 1
            node['round'] = rnd
            node['depth'] = 1
            return True
        parent = by_key.get(node['parent_key'])
        if not parent:
            problems.append('node "%s": parent "%s" is not in the list' % (node['key'], node['parent_key']))
            return False
        if not resolve(parent, trail):
            return False
        node['depth'] = parent['depth'] + 1
        node['part'] = parent['part']
        if has(node['raw_round']) and as_int(node['raw_round']) != parent['round']:
            problems.append('node "%s": round %s differs from its parent\'s round %s; a round is set on the first outcome of a part and the nodes under it follow'
                            % (node['key'], node['raw_round'], parent['round']))
        node['round'] = parent['round']
        if node['depth'] > LIMITS['max_depth']:
            problems.append('node "%s": level %d; the tree stops at level %d' % (node['key'], node['depth'], LIMITS['max_depth']))
        return True

    nodes = list(by_key.values())
    for n in nodes:
        resolve(n, set())

    # Binary: one positive and one negative child per node, one of each per part.
    seen = {}
    for n in nodes:
        if not n['depth'] or n['polarity'] not in POLARITIES:
            continue
        slot = ('child', n['parent_key'], n['polarity']) if n['parent_key'] else ('root', n['round'], part_key(n['part']), n['polarity'])
        if slot in seen:
            if n['parent_key']:
                problems.append('node "%s": "%s" already has a %s child ("%s"); one positive and one negative child at most'
                                % (n['key'], n['parent_key'], n['polarity'], seen[slot]))
            else:
                problems.append('node "%s": part "%s" already has a %s outcome ("%s") in round %d'
                                % (n['key'], n['part'], n['polarity'], seen[slot], n['round']))
        else:
            seen[slot] = n['key']

    # A serious negative is never just listed: it carries what we do and how we would notice.
    for n in nodes:
        if n['polarity'] != 'negative' or not (n['score'] >= LIMITS['serious_score'] or n['irreversible']):
            continue
        missing = [k for k in ('action_kind', 'action', 'signal') if not n[k]]
        if missing:
            why = 'irreversible' if n['irreversible'] else 'score %d' % n['score']
            problems.append('node "%s" (negative, %s): %s missing. Say what we do about it and the measurable sign that it happened.'
                            % (n['key'], why, ', '.join(missing)))

    if problems:
        raise Refused('the tree has %d problem(s): %s' % (len(problems), ' | '.join(problems)), problems)
    return sorted(nodes, key=lambda n: (n['depth'], n['index']))


def prepare_alternatives(v):
    if not has(v):
        return []
    if not isinstance(v, list):
        raise Refused('alternatives must be a list of { text, verdict }')
    if len(v) > 6:
        raise Refused('alternatives: 6 at most')
    out = []
    for i, a in enumerate(v):
        if isinstance(a, str):
            a = {'text': a}
        if not isinstance(a, dict):
            raise Refused('alternatives[%d] must be { text, verdict }' % i)
        text = opt_text(a.get('text'), 500, 'alternatives[%d].text' % i)
        if not text:
            raise Refused('alternatives[%d].text is required' % i)
        out.append({'text': text, 'verdict': opt_text(a.get('verdict'), 500, 'alternatives[%d].verdict' % i)})
    return out


def save_run(db, body):
    """Save one run with its whole tree in one call. Nodes cannot be edited afterwards."""
    if not isinstance(body, dict):
        raise Refused('a run must be an object: {idea, nodes, ...}')
    idea = s(body.get('idea'))
    if not idea:
        raise Refused('idea is required')
    if len(idea) > 4000:
        raise Refused('idea is too long (4000 characters at most)')
    domain = norm_domain(body.get('domain'))
    level = one_of(body.get('level'), LEVELS, 'standard', 'level')
    decision = one_of(body.get('decision'), DECISIONS, 'undecided', 'decision')
    agent = opt_text(body.get('agent'), 60, 'agent')
    project = opt_text(body.get('project'), 80, 'project')
    subject_ref = opt_text(body.get('subject_ref'), 300, 'subject_ref')
    summary = opt_text(body.get('summary'), 4000, 'summary')
    final_text = opt_text(body.get('final_text'), 20000, 'final_text')
    alternatives = prepare_alternatives(body.get('alternatives'))
    nodes = prepare_nodes(body.get('nodes'))
    # The run cannot claim fewer rounds than its nodes carry.
    rounds = max([int_in(body.get('rounds'), 1, 3, 1, 'rounds')] + [n['round'] for n in nodes])
    shown = id_list(body.get('notes_shown'), 'notes_shown')
    changes = new_changes()

    with transaction(db):
        note_ids = sorted(set(shown) | {n['note_id'] for n in nodes if n['note_id']})
        status_of = {}
        if note_ids:
            for r in rows(db, 'SELECT id, status FROM notes WHERE id IN (%s)' % marks(note_ids), tuple(note_ids)):
                status_of[r['id']] = r['status']
            missing = [i for i in note_ids if i not in status_of]
            if missing:
                raise Refused('note ids not found: %s' % ', '.join(str(i) for i in missing))
        cur = db.execute(
            'INSERT INTO runs (idea, domain, project, level, agent, subject_ref, alternatives, decision, summary, final_text, rounds, '
            'created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
            (idea, domain, project, level, agent, subject_ref, json.dumps(alternatives, ensure_ascii=False), decision, summary,
             final_text, rounds, now(), now()))
        run_id = cur.lastrowid
        id_by_key = {}
        for n in nodes:
            c = db.execute(
                'INSERT INTO nodes (run_id, parent_id, part, round, depth, polarity, text, score, probability, irreversible, '
                'action_kind, action, signal, note_id, position) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                (run_id, id_by_key.get(n['parent_key']), n['part'], n['round'], n['depth'], n['polarity'], n['text'], n['score'],
                 n['probability'], int(n['irreversible']), n['action_kind'], n['action'], n['signal'], n['note_id'], n['index']))
            id_by_key[n['key']] = c.lastrowid
        for note_id in note_ids:
            db.execute('INSERT OR IGNORE INTO note_exposures (run_id, note_id, as_candidate) VALUES (?, ?, ?)',
                       (run_id, note_id, int(status_of[note_id] == 'candidate')))
        for note_id in note_ids:
            recompute_note(db, note_id, run_id, changes)

    budget = LIMITS['node_budget'][level]
    return {
        'run_id': run_id,
        'node_ids': [{'key': n['key'], 'id': id_by_key[n['key']]} for n in nodes],
        'over_budget': 'This %s run has %d nodes; the aim is about %d.' % (level, len(nodes), budget) if len(nodes) > budget else None,
        'promoted': changes['promoted'], 'demoted': changes['demoted'], 'retired': changes['retired'], 'restored': changes['restored'],
    }


def mark_live(nodes):
    """The newest round of a part is its live tree; an earlier round was replaced by it."""
    newest = {}
    for n in nodes:
        key = (n.get('run_id'), part_key(n['part']))
        newest[key] = max(newest.get(key, 0), n['round'])
    for n in nodes:
        n['live'] = n['round'] == newest[(n.get('run_id'), part_key(n['part']))]
    return nodes


def get_run(db, run_id):
    run_id = id_of(run_id, 'id')
    run = one(db, 'SELECT * FROM runs WHERE id = ?', (run_id,))
    if not run:
        raise Refused('run not found: %s' % run_id)
    run['alternatives'] = json.loads(run['alternatives'] or '[]')
    nodes = mark_live(rows(db, 'SELECT * FROM nodes WHERE run_id = ? ORDER BY position, id', (run_id,)))
    for n in nodes:
        n['irreversible'] = bool(n['irreversible'])
        del n['run_id']
    outcomes = rows(db, 'SELECT id, node_id, kind, mitigated, text, severity, source, note_id, created_at FROM outcomes WHERE run_id = ? ORDER BY id', (run_id,))
    for o in outcomes:
        o['mitigated'] = None if o['mitigated'] is None else bool(o['mitigated'])
    shown = rows(db, 'SELECT n.id, n.title, n.status, n.domain, e.as_candidate FROM note_exposures e JOIN notes n ON n.id = e.note_id WHERE e.run_id = ? ORDER BY n.id', (run_id,))
    return {'run': run, 'nodes': nodes, 'outcomes': outcomes, 'notes_shown': shown}


def list_runs(db, status=None, domain=None, q=None, limit=None, offset=None):
    st = s(status).lower()
    if st and st != 'all' and st not in ('open', 'resolved'):
        raise Refused('status must be open, resolved or all')
    lim = int_in(limit, 1, 200, 50, 'limit')
    off = int_in(offset, 0, 1000000, 0, 'offset')
    # The list leaves out summary, final_text and alternatives: a list shows none of them.
    runs = rows(db, 'SELECT id, idea, domain, project, level, agent, subject_ref, decision, rounds, status, resolved_at, created_at, updated_at '
                    'FROM runs ORDER BY id DESC')
    if st and st != 'all':
        runs = [r for r in runs if r['status'] == st]
    if s(domain):
        d = norm_domain(domain)
        runs = [r for r in runs if r['domain'] == d or r['domain'].startswith(d + '.')]
    if s(q):
        # The exact text anywhere in the idea, or every word of it in any order:
        # an agent looks a run up by the few words it remembers.
        needle, qw = fold(q), words(q)
        runs = [r for r in runs if needle in fold(r['idea']) or (qw and word_hits(qw, r['idea']) == len(qw))]
    total = len(runs)
    page = runs[off:off + lim]
    for r in page:
        nodes = mark_live(rows(db, 'SELECT run_id, part, round, polarity, score, irreversible FROM nodes WHERE run_id = ?', (r['id'],)))
        bad = [n for n in nodes if n['live'] and n['polarity'] == 'negative']
        r['node_count'] = len(nodes)
        r['serious_count'] = len([n for n in bad if n['score'] >= LIMITS['serious_score'] or n['irreversible']])
        r['worst_score'] = max([n['score'] for n in bad]) if bad else None
        counts = one(db, "SELECT count(*) AS n, coalesce(sum(kind = 'miss'), 0) AS misses FROM outcomes WHERE run_id = ?", (r['id'],))
        r['outcome_count'] = counts['n']
        r['miss_count'] = counts['misses']
    return {'runs': page, 'total': total, 'limit': lim, 'offset': off}


# ---- outcomes: what really happened ----------------------------------------------

def add_outcomes(db, run_id, body):
    """Record what happened for a run.

      outcomes: [{ kind, node_id?, text, severity?, mitigated?, source, note_id?, note? }]
        happened / did_not_happen need node_id and replace an earlier outcome of that
        node. did_not_happen on a negative: mitigated says whether the action was
        taken; it is required when the node has an action and is false when it has none.
        miss = a negative that happened and was not in the tree; `note` creates a
        note from it, `note_id` says it is the same pattern as an existing note.
        result = the overall result in words.
      remove: [outcome ids] of this run to delete.  clear_nodes: [node ids] whose
        outcome goes back to unknown.  Both run before `outcomes`.
      resolved: true marks the run resolved, false reopens it.
      actor: user | agent (default). An outcome the user said or that was measured is
        evidence: only actor user removes or clears one, and an outcome with source
        agent never replaces one.
    """
    if not isinstance(body, dict):
        raise Refused('the request must be an object: {outcomes: [...], resolved: true}')
    run_id = id_of(run_id, 'id')
    if body.get('outcomes') is not None and not isinstance(body['outcomes'], list):
        raise Refused('outcomes must be a list: [{ kind, text, source, ... }]. Nothing was recorded.')
    items = body.get('outcomes') or []
    clear_nodes = id_list(body.get('clear_nodes'), 'clear_nodes')
    remove = id_list(body.get('remove'), 'remove')
    resolved = bool_or_none(body.get('resolved'), 'resolved')
    actor = one_of(body.get('actor'), ACTORS, 'agent', 'actor')
    if not items and not clear_nodes and not remove and resolved is None:
        raise Refused('nothing to record: pass outcomes, clear_nodes, remove or resolved')
    changes = new_changes()

    with transaction(db):
        run = one(db, 'SELECT id, domain, status FROM runs WHERE id = ?', (run_id,))
        if not run:
            raise Refused('run not found: %s' % run_id)
        nodes = {n['id']: n for n in rows(db, 'SELECT id, polarity, note_id, action FROM nodes WHERE run_id = ?', (run_id,))}
        existing = rows(db, 'SELECT id, node_id, source, note_id FROM outcomes WHERE run_id = ?', (run_id,))
        row_by_id = {r['id']: r for r in existing}
        row_by_node = {r['node_id']: r for r in existing if r['node_id']}
        touched = set()

        def touch_node(node_id):
            n = nodes.get(node_id)
            if n and n['note_id']:
                touched.add(n['note_id'])

        def users_only(row, what):
            if actor != 'user' and row['source'] in COUNTED_SOURCES:
                raise Refused('%s: outcome %d was recorded as "%s" and is evidence. Only the user removes it: pass actor "user" when they asked for it.'
                              % (what, row['id'], row['source']))

        def drop(row):
            db.execute('DELETE FROM outcomes WHERE id = ?', (row['id'],))
            row_by_id.pop(row['id'], None)
            if row['note_id']:
                touched.add(row['note_id'])
            if row['node_id']:
                row_by_node.pop(row['node_id'], None)
                db.execute("UPDATE nodes SET outcome = 'unknown' WHERE id = ?", (row['node_id'],))
                touch_node(row['node_id'])

        # remove first, then clear: naming a node and its outcome id together must not fail.
        missing = [x for x in remove if x not in row_by_id]
        if missing:
            raise Refused('outcome ids not in run %d: %s' % (run_id, ', '.join(str(x) for x in missing)))
        for outcome_id in remove:
            users_only(row_by_id[outcome_id], 'remove')
            drop(row_by_id[outcome_id])
        for node_id in clear_nodes:
            if node_id not in nodes:
                raise Refused('node %d is not in run %d' % (node_id, run_id))
            row = row_by_node.get(node_id)
            if row:
                users_only(row, 'clear_nodes')
                drop(row)

        for i, o in enumerate(items):
            at = 'outcomes[%d]' % i
            if not isinstance(o, dict):
                raise Refused('%s must be an object' % at)
            kind = one_of(o.get('kind'), OUTCOME_KINDS, None, at + '.kind')
            source = one_of(o.get('source'), OUTCOME_SOURCES, None, at + '.source')
            text = s(o.get('text'))
            if not text:
                raise Refused('%s.text is required: what happened, in words' % at)
            if len(text) > 1000:
                raise Refused('%s.text is too long (1000 characters at most)' % at)
            severity = int_in(o.get('severity'), 1, 10, None, at + '.severity')
            on_node = kind in ('happened', 'did_not_happen')
            node_id = None
            if on_node:
                if not has(o.get('node_id')):
                    raise Refused('%s: %s needs node_id (the node it is about)' % (at, kind))
                node_id = id_of(o['node_id'], at + '.node_id')
                if node_id not in nodes:
                    raise Refused('%s: node %d is not in run %d' % (at, node_id, run_id))
            elif has(o.get('node_id')):
                raise Refused('%s: %s has no node; use happened or did_not_happen for something that is in the tree' % (at, kind))
            counted = source in COUNTED_SOURCES

            # "It did not happen" only teaches something once we know whether the action
            # was taken: taken means the risk was prevented, not taken means a false alarm.
            mitigated = None
            if kind == 'did_not_happen' and nodes[node_id]['polarity'] == 'negative':
                mitigated = bool_or_none(o.get('mitigated'), at + '.mitigated')
                if mitigated is None:
                    if nodes[node_id]['action']:
                        raise Refused('%s: node %d has an action. Say whether it was taken: mitigated true (taken) or false (not taken).' % (at, node_id))
                    mitigated = False  # no action was planned, so none was taken

            note_id = None
            if kind == 'miss':
                if isinstance(o.get('note'), dict):
                    note_id = insert_note(db, o['note'], run_id, [run_id] if counted else [], {'domain': run['domain']})
                    changes['created_notes'].append(note_id)
                elif has(o.get('note_id')):
                    note_id = id_of(o['note_id'], at + '.note_id')
                    if not one(db, 'SELECT id FROM notes WHERE id = ?', (note_id,)):
                        raise Refused('%s: note %d not found' % (at, note_id))
                if note_id:
                    touched.add(note_id)

            if on_node:
                # The newest statement about a node replaces the earlier one, but an agent's
                # own judgement never replaces what the user said or what was measured.
                earlier = row_by_node.get(node_id)
                if earlier:
                    if not counted and earlier['source'] in COUNTED_SOURCES:
                        raise Refused('%s: node %d already has an outcome recorded as "%s". An outcome with source "agent" cannot replace it.'
                                      % (at, node_id, earlier['source']))
                    drop(earlier)
                db.execute('UPDATE nodes SET outcome = ? WHERE id = ?', (kind, node_id))
                touch_node(node_id)
            cur = db.execute(
                'INSERT INTO outcomes (run_id, node_id, kind, mitigated, text, severity, source, note_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
                (run_id, node_id, kind, None if mitigated is None else int(mitigated), text, severity, source, note_id, now()))
            row = {'id': cur.lastrowid, 'node_id': node_id, 'source': source, 'note_id': note_id}
            row_by_id[row['id']] = row
            if node_id:
                row_by_node[node_id] = row

        if resolved is not None:
            status = 'resolved' if resolved else 'open'
            if status != run['status']:
                db.execute('UPDATE runs SET status = ?, resolved_at = ? WHERE id = ?', (status, now() if resolved else None, run_id))
        db.execute('UPDATE runs SET updated_at = ? WHERE id = ?', (now(), run_id))
        # Whether a run counts as "checked" depends on its status and on its counted
        # outcomes, and both may just have changed: every note it showed is rebuilt.
        for r in rows(db, 'SELECT note_id FROM note_exposures WHERE run_id = ?', (run_id,)):
            touched.add(r['note_id'])
        for note_id in sorted(touched):
            recompute_note(db, note_id, run_id, changes)

    after = get_run(db, run_id)
    created = [note_row(db, i) for i in changes['created_notes']]
    return {
        'run_id': run_id,
        'status': after['run']['status'],
        'outcomes': [{'id': o['id'], 'kind': o['kind'], 'node_id': o['node_id'], 'source': o['source'],
                      'mitigated': o['mitigated'], 'note_id': o['note_id']} for o in after['outcomes']],
        'created_notes': [{'id': n['id'], 'title': n['title'], 'status': n['status']} for n in created],
        'promoted': changes['promoted'], 'demoted': changes['demoted'], 'retired': changes['retired'], 'restored': changes['restored'],
    }


# ---- metrics and the readable tree -----------------------------------------------

def get_metrics(db):
    """How well the trees did against what really happened. Counted outcomes on live nodes only."""
    nodes = {n['id']: n for n in mark_live(rows(db, 'SELECT id, run_id, part, round, polarity, probability FROM nodes'))}
    counted = rows(db, 'SELECT kind, node_id, mitigated FROM outcomes WHERE source IN (%s)' % marks(COUNTED_SOURCES), COUNTED_SOURCES)

    def live_negative(o):
        n = nodes.get(o['node_id'])
        return bool(n and n['live'] and n['polarity'] == 'negative')

    foreseen = len([o for o in counted if o['kind'] == 'happened' and live_negative(o)])
    missed = len([o for o in counted if o['kind'] == 'miss'])
    prevented = len([o for o in counted if o['kind'] == 'did_not_happen' and live_negative(o) and o['mitigated'] == 1])
    false_alarms = len([o for o in counted if o['kind'] == 'did_not_happen' and live_negative(o) and o['mitigated'] == 0
                        and nodes[o['node_id']]['probability'] == 'high'])
    real = foreseen + missed
    return {
        'outcomes': {'foreseen': foreseen, 'missed': missed, 'prevented': prevented, 'false_alarms': false_alarms,
                     'real_negatives': real, 'foreseen_share': round(foreseen / real, 2) if real else None},
        'runs': one(db, "SELECT count(*) AS total, coalesce(sum(status = 'open'), 0) AS open, coalesce(sum(status = 'resolved'), 0) AS resolved, "
                        "coalesce(sum(decision = 'change'), 0) AS changed, coalesce(sum(decision = 'stop'), 0) AS stopped FROM runs"),
        'notes': one(db, "SELECT coalesce(sum(status = 'active'), 0) AS active, coalesce(sum(status = 'candidate'), 0) AS candidate, "
                         "coalesce(sum(status = 'retired'), 0) AS retired FROM notes"),
    }


def tree_text(db, run_id):
    """The run as a tree a person can read in a terminal."""
    data = get_run(db, run_id)
    run, nodes = data['run'], data['nodes']
    kids = {}
    for n in nodes:
        kids.setdefault(n['parent_id'], []).append(n)
    order = {'positive': 0, 'negative': 1}
    for group in kids.values():
        group.sort(key=lambda n: order[n['polarity']])
    by_node = {o['node_id']: o for o in data['outcomes'] if o['node_id']}
    lines = ['Run %d   %s   %s   %s' % (run['id'], run['level'], run['domain'], run['status']),
             'Idea: %s' % run['idea'], 'Decision: %s' % run['decision']]
    if run['summary']:
        lines.append('What changed: %s' % run['summary'])

    def label(n):
        mark = '%s%d %s' % ('-' if n['polarity'] == 'negative' else '+', n['score'], n['probability'])
        tail = ''
        if n['irreversible']:
            tail += '  (cannot be undone)'
        o = by_node.get(n['id'])
        if n['outcome'] == 'happened':
            tail += '  => happened'
        elif n['outcome'] == 'did_not_happen':
            tail += '  => did not happen' + (', action taken' if o and o['mitigated'] is True else ', no action' if o and o['mitigated'] is False else '')
        return '[%s] %s%s   #%d' % (mark, n['text'], tail, n['id'])

    def walk(n, prefix, last):
        lines.append('%s%s %s' % (prefix, '\u2514\u2500' if last else '\u251c\u2500', label(n)))
        deeper = prefix + ('   ' if last else '\u2502  ')
        children = kids.get(n['id'], [])
        under = deeper + ('\u2502  ' if children else '   ')
        if n['action']:
            lines.append('%s%s: %s' % (under, n['action_kind'] or 'do', n['action']))
        if n['signal']:
            lines.append('%ssignal: %s' % (under, n['signal']))
        for i, c in enumerate(children):
            walk(c, deeper, i == len(children) - 1)

    trees = {}   # part -> round -> its first outcomes
    for n in sorted(kids.get(None, []), key=lambda n: n['position']):
        trees.setdefault(part_key(n['part']), {}).setdefault(n['round'], []).append(n)
    for rounds in trees.values():
        for rnd in sorted(rounds):
            roots = sorted(rounds[rnd], key=lambda n: order[n['polarity']])
            if roots[0]['live']:
                note = '' if rnd == 1 else '   (round %d)' % rnd
            else:
                note = '   (round %d, replaced by a later round)' % rnd
            lines.append('')
            lines.append('%s%s' % (roots[0]['part'], note))
            for i, n in enumerate(roots):
                walk(n, '', i == len(roots) - 1)
    extras = [o for o in data['outcomes'] if not o['node_id']]
    if extras:
        lines.append('')
        lines.append('Outside the tree')
        for o in extras:
            lines.append('  %s: %s%s   (%s)' % ('MISSED' if o['kind'] == 'miss' else 'result', o['text'],
                                               ', %d of 10' % o['severity'] if o['severity'] else '', o['source']))
    return '\n'.join(lines)


# ---- command line ----------------------------------------------------------------

def read_body(path):
    if path and path != '-':
        try:
            with open(path, encoding='utf-8') as f:
                text = f.read()
        except OSError as e:
            raise Refused('cannot read %s: %s' % (path, e.strerror))
    else:
        if sys.stdin is None or sys.stdin.isatty():
            raise Refused('no JSON given: pass a file, or pipe the JSON in')
        # A forgotten body must not hang the caller: an agent's shell can leave stdin open
        # with nothing on it. Ten seconds for the first byte, then give up.
        # (HYDRA_STDIN_WAIT changes the wait; the tests use it.)
        try:
            wait = float(os.environ.get('HYDRA_STDIN_WAIT') or 10)
        except ValueError:
            wait = 10.0
        try:
            ready = select.select([sys.stdin], [], [], wait)[0]
        except (OSError, ValueError):
            ready = True  # select does not take stdin on Windows
        if not ready:
            raise Refused('no JSON on stdin: pass a file, or pipe the JSON in')
        text = sys.stdin.read()
    if not text.strip():
        raise Refused('no JSON on stdin: pass a file, or pipe the JSON in')
    try:
        return json.loads(text)
    except ValueError as e:
        raise Refused('the JSON does not parse: %s' % e)


def is_id(v):
    return bool(v) and re.fullmatch(r'\d+', v) is not None


COMMANDS = 'context, save, outcome, note, notes, run, tree, runs, metrics'


def run_command(db, argv):
    cmd = argv[0] if argv else ''
    arg = lambda i: argv[i] if len(argv) > i else None  # noqa: E731
    if cmd == 'context':
        if not arg(1):
            raise Refused('usage: hydra.py context <domain> "<the idea>" [project]')
        return get_context(db, arg(1), arg(2), arg(3))
    if cmd == 'save':
        return save_run(db, read_body(arg(1)))
    if cmd == 'outcome':
        if not is_id(arg(1)):
            raise Refused('usage: hydra.py outcome <run_id> [file]')
        return add_outcomes(db, arg(1), read_body(arg(2)))
    if cmd == 'note':
        if is_id(arg(1)):
            return update_note(db, arg(1), read_body(arg(2)))
        return create_note(db, read_body(arg(1)))
    if cmd == 'notes':
        return list_notes(db, arg(1), None, arg(2))
    if cmd == 'run':
        if not is_id(arg(1)):
            raise Refused('usage: hydra.py run <id>')
        return get_run(db, arg(1))
    if cmd == 'tree':
        if not is_id(arg(1)):
            raise Refused('usage: hydra.py tree <id>')
        return tree_text(db, arg(1))
    if cmd == 'runs':
        return list_runs(db, arg(1), None, arg(2))
    if cmd == 'metrics':
        return get_metrics(db)
    raise Refused('unknown command "%s". Commands: %s. Run hydra.py --help for what each one takes.' % (cmd, COMMANDS))


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8')
        except (AttributeError, ValueError):
            pass
    if not argv or argv[0] in ('-h', '--help', 'help'):
        print(__doc__.strip())
        return 0 if argv else 1
    where = os.path.join(home(), 'hydra.db')
    try:
        db = open_db()
    except (OSError, sqlite3.Error, StoreError) as e:
        print(json.dumps({'error': 'the Hydra store could not be opened (%s): %s' % (where, e)}, ensure_ascii=False))
        return 2
    try:
        out = run_command(db, argv)
    except Refused as e:
        err = {'error': str(e)}
        if e.problems:
            err['problems'] = e.problems
        print(json.dumps(err, ensure_ascii=False))
        return 1
    except sqlite3.Error as e:
        print(json.dumps({'error': 'the Hydra store could not be used (%s): %s. Look with `runs` before sending anything again.'
                                   % (where, e)}, ensure_ascii=False))
        return 2
    except Exception as e:  # a bug here must not look like a refusal
        traceback.print_exc()
        print(json.dumps({'error': 'hydra.py failed (%s: %s). Look with `runs` before sending anything again.'
                                   % (type(e).__name__, e)}, ensure_ascii=False))
        return 2
    finally:
        db.close()
    print(out if isinstance(out, str) else json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
