"""Reversible local feedback about recalled source parts; never cloud payload."""

import json
from hashlib import sha256

from scene_memory import norm, words


_LIMIT_PER_BOOK = 512
_LIMIT_TOTAL = 4096


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS novel_recall_feedback (
        id INTEGER PRIMARY KEY,
        novel TEXT NOT NULL, scope TEXT NOT NULL, exact TEXT NOT NULL,
        terms TEXT NOT NULL, part_id INTEGER NOT NULL,
        UNIQUE (novel, scope, exact, part_id)
    )""")


def cues(prompt, pov, anchor):
    # Hashes solely distinguish normalized local fields; they are not access controls.
    scope = json.dumps([norm(pov or ''), anchor], ensure_ascii=False)
    prompt = norm(prompt)
    exact = sha256(prompt.encode()).hexdigest()
    terms = frozenset(sorted(words(prompt))[:64])
    return scope, exact, terms


def mark(db, novel, prompt, pov, anchor, part_id, unwanted):
    if type(unwanted) is not bool or type(part_id) is not int or part_id <= 0:
        raise ValueError('Укажите источник и отметку.')
    scope, exact, terms = cues(prompt, pov, anchor)
    if not unwanted:
        db.execute("""DELETE FROM novel_recall_feedback
                      WHERE novel=? AND scope=? AND exact=? AND part_id=?""",
                   (novel, scope, exact, part_id))
        return
    db.execute("""INSERT OR IGNORE INTO novel_recall_feedback
                  (novel, scope, exact, terms, part_id) VALUES (?,?,?,?,?)""",
               (novel, scope, exact, json.dumps(sorted(terms), ensure_ascii=False), part_id))
    db.execute("""DELETE FROM novel_recall_feedback WHERE id IN (
                    SELECT id FROM novel_recall_feedback WHERE novel=? ORDER BY id DESC LIMIT -1 OFFSET ?
                  )""", (novel, _LIMIT_PER_BOOK))
    db.execute("""DELETE FROM novel_recall_feedback WHERE id IN (
                    SELECT id FROM novel_recall_feedback ORDER BY id DESC LIMIT -1 OFFSET ?
                  )""", (_LIMIT_TOTAL,))


def _similar(left, right):
    shared = len(left & right)
    return shared >= 3 and 4 * shared >= 3 * len(left | right)


def hints(db, novel, prompt, pov, anchor):
    scope, exact, terms = cues(prompt, pov, anchor)
    marked, demoted, matches = set(), set(), {}
    for previous, encoded, part in db.execute(
        'SELECT exact, terms, part_id FROM novel_recall_feedback WHERE novel=? AND scope=?',
        (novel, scope),
    ):
        if previous == exact:
            marked.add(part)
        other = frozenset(json.loads(encoded))
        if part in demoted or not _similar(terms, other):
            continue
        evidence = matches.setdefault(part, [])
        # A rephrasing of the same words does not establish a second independent signal.
        if any(other != candidate and _similar(other, candidate) for candidate in evidence):
            demoted.add(part)
        elif other not in evidence:
            evidence.append(other)
    return dict(marked=sorted(marked), demoted=sorted(demoted))
