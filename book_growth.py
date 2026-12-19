"""Conservative book-local learning. Mutations never commit; the caller owns the transaction."""
from collections import Counter
import json
import re


class GrowthError(ValueError):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


# Only editorial fillers, not names, settings, plot, or author prose. Exact
# word-boundary matches (spacing tolerant) avoid interpreting paraphrases.
_PHRASES = {
    'на мгновение повисла тишина': 'Мирай разжала ладонь.',
    'время словно остановилось': 'Антон придержал незакрытую дверь.',
    'сердце пропустило удар': 'Тэнри выронила перо.',
    'воздух словно сгустился': 'Мирай перестала барабанить по столу.',
}
_PATTERNS = {
    phrase: re.compile(r'(?<!\w)' + r'\s+'.join(map(re.escape, phrase.split())) + r'(?!\w)', re.I)
    for phrase in _PHRASES
}
_WORDS = re.compile(r'\b\w+\b', re.UNICODE)


def initialize(db):
    """Call as part of schema initialization, before handling user requests."""
    for sql in (
        """CREATE TABLE IF NOT EXISTS book_growth_generations (
            novel TEXT NOT NULL, generation INTEGER NOT NULL, phrases TEXT NOT NULL,
            PRIMARY KEY(novel,generation)
        )""",
        """CREATE TABLE IF NOT EXISTS book_growth_edits (
            novel TEXT NOT NULL, phrase TEXT NOT NULL, generation INTEGER NOT NULL,
            PRIMARY KEY(novel,phrase,generation)
        )""",
        """CREATE TABLE IF NOT EXISTS book_growth_lessons (
            id INTEGER PRIMARY KEY, novel TEXT NOT NULL, phrase TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'todo', UNIQUE(novel,phrase)
        )""",
        """CREATE TABLE IF NOT EXISTS book_growth_applications (
            novel TEXT NOT NULL, lesson INTEGER NOT NULL, generation INTEGER NOT NULL,
            PRIMARY KEY(novel,lesson,generation)
        )""",
        """CREATE TABLE IF NOT EXISTS book_growth_outcome_signals (
            novel TEXT NOT NULL, phrase TEXT NOT NULL, generation INTEGER NOT NULL, rating TEXT NOT NULL,
            PRIMARY KEY(novel,phrase,generation,rating)
        )""",
        """CREATE TABLE IF NOT EXISTS book_growth_feedback (
            novel TEXT NOT NULL, generation INTEGER NOT NULL, rating TEXT NOT NULL,
            PRIMARY KEY(novel,generation)
        )""",
    ):
        db.execute(sql)


def _rule(phrase):
    return f'По возможности избегай оборота «{phrase}». Если он нужен по прямому указанию автора, оставь.'


def active_rules(db, ident):
    return [dict(id=lesson, rule=_rule(phrase)) for lesson, phrase in db.execute(
        "SELECT id,phrase FROM book_growth_lessons WHERE novel=? AND status='active' ORDER BY id", (ident,))]


def record_generated(db, ident, generation, text, applied=()):
    """Record a successfully saved generation and rules included in its prompt.

    Applications mean inclusion in the prompt, not proof the model obeyed.
    """
    if type(generation) is not int or generation <= 0:
        raise GrowthError(400, 'Неизвестная версия генерации.')
    phrases = [phrase for phrase, pattern in _PATTERNS.items() if pattern.search(text)]
    db.execute('INSERT INTO book_growth_generations VALUES (?,?,?)',
               (ident, generation, json.dumps(phrases, ensure_ascii=False)))
    for lesson in set(applied):
        # The caller captured these IDs before generation; do not record a
        # different book's lesson even if IDs are accidentally mixed.
        db.execute('''INSERT OR IGNORE INTO book_growth_applications
            SELECT novel,id,? FROM book_growth_lessons WHERE novel=? AND id=?''', (generation, ident, lesson))


def _similar(before, after):
    """Reject blank, short, or wholesale replacements before looking at phrases."""
    before_words = Counter(_WORDS.findall(before.casefold()))
    after_words = Counter(_WORDS.findall(after.casefold()))
    before_size, after_size = sum(before_words.values()), sum(after_words.values())
    if min(before_size, after_size) < 12:
        return False
    overlap = sum((before_words & after_words).values())
    return overlap * 5 >= max(before_size, after_size) * 4


def record_edit(db, ident, generation, before, after):
    """Consider an actual author edit only; repeat means distinct generations."""
    if type(generation) is not int or before == after or not before or not after:
        return
    row = db.execute('SELECT phrases FROM book_growth_generations WHERE novel=? AND generation=?',
                     (ident, generation)).fetchone()
    if not row:
        return
    # Compare on the real incremental draft diff, not on all earlier scenes.
    removed = [phrase for phrase in json.loads(row[0])
               if _PATTERNS[phrase].search(before) and not _PATTERNS[phrase].search(after)]
    if not removed or not _similar(before, after):
        return
    for phrase in removed:
        db.execute('INSERT OR IGNORE INTO book_growth_edits VALUES (?,?,?)', (ident, phrase, generation))
        count = db.execute('SELECT COUNT(*) FROM book_growth_edits WHERE novel=? AND phrase=?',
                           (ident, phrase)).fetchone()[0]
        if count >= 2:
            db.execute("INSERT OR IGNORE INTO book_growth_lessons(novel,phrase) VALUES (?,?)", (ident, phrase))


def feedback(db, ident, generation, rating):
    """Store explicit feedback; caller must also verify current exact draft/revision."""
    if type(generation) is not int or rating not in ('did_not_fit', 'better'):
        raise GrowthError(400, 'Выберите «Не подошло» или «Лучше».')
    if not db.execute('SELECT 1 FROM book_growth_generations WHERE novel=? AND generation=?',
                      (ident, generation)).fetchone():
        raise GrowthError(409, 'Эта версия генерации недоступна.')
    db.execute('''INSERT INTO book_growth_feedback VALUES (?,?,?)
                  ON CONFLICT(novel,generation) DO UPDATE SET rating=excluded.rating''',
               (ident, generation, rating))
    readings = [(gen,kind,set(json.loads(tags))) for gen,kind,tags in db.execute(
        'SELECT f.generation,f.rating,g.phrases FROM book_growth_feedback AS f '
        'JOIN book_growth_generations AS g ON g.novel=f.novel AND g.generation=f.generation '
        'WHERE f.novel=? ORDER BY f.generation DESC LIMIT 80',(ident,))]
    for phrase in _PHRASES:
        bad=[gen for gen,kind,tags in readings if kind=='did_not_fit' and phrase in tags]
        good=[gen for gen,kind,tags in readings if kind=='better' and phrase not in tags]
        contrary=any(kind=='better' and phrase in tags for _,kind,tags in readings)
        if contrary or len(bad)<2 or len(good)<2:
            continue
        db.execute("INSERT OR IGNORE INTO book_growth_lessons(novel,phrase) VALUES (?,?)",(ident,phrase))
        db.executemany('INSERT OR IGNORE INTO book_growth_outcome_signals VALUES (?,?,?,?)',
                       [(ident,phrase,x,'did_not_fit') for x in bad[:8]]+[(ident,phrase,x,'better') for x in good[:8]])


def set_status(db, ident, lesson_id, status):
    if type(lesson_id) is not int or lesson_id <= 0 or status not in ('activate', 'dismiss', 'undo'):
        raise GrowthError(400, 'Неизвестное действие с уроком.')
    row = db.execute('SELECT status FROM book_growth_lessons WHERE novel=? AND id=?', (ident, lesson_id)).fetchone()
    if not row:
        raise GrowthError(404, 'Урок не найден в этом романе.')
    old, new = {
        'activate': (('todo', 'undone'), 'active'),
        'dismiss': (('todo', 'undone'), 'dismissed'),
        'undo': (('active', 'dismissed'), 'undone'),
    }[status]
    if row[0] == new:
        return
    if row[0] not in old:
        raise GrowthError(409, 'Состояние уже изменилось. Откройте свежий журнал.')
    db.execute('UPDATE book_growth_lessons SET status=? WHERE novel=? AND id=?', (new, ident, lesson_id))


def _comparison(phrase):
    # Same fictional scene, fixed counterexample and edited alternative, no
    # cloud call, no automatic rewriting, no claim of literary superiority.
    prefix = 'Дверь погасила шум коридора. '
    suffix = ' За дверью ждали ответа.'
    baseline = prefix + phrase.capitalize() + '.' + suffix
    with_lesson = prefix + _PHRASES[phrase] + suffix
    pattern = _PATTERNS[phrase]
    baseline_hits = len(pattern.findall(baseline))
    lesson_hits = len(pattern.findall(with_lesson))
    return dict(baseline=baseline, with_lesson=with_lesson,
                baseline_hits=baseline_hits, with_lesson_hits=lesson_hits,
                check=f'Контрольный пример: оборот встречается {baseline_hits} → {lesson_hits} раз. '
                      'Это проверка оборота, а не оценка качества прозы.')



# Descriptive comparison of generated outputs only, not a causal A/B test.
_OBSERVED_WINDOW = 12
_OBSERVED_MIN = 2


def _observed_comparison(db, ident, lesson, phrase, applications):
    applied = applications[:_OBSERVED_WINDOW]
    if len(applied) < _OBSERVED_MIN:
        return None
    # Anchor before the first actual inclusion, even if an author later
    # disables/re-enables the lesson or the application list is truncated.
    before = db.execute(
        'SELECT g.phrases FROM book_growth_generations AS g WHERE g.novel=? AND g.generation < ('
        'SELECT min(a.generation) FROM book_growth_applications AS a '
        'JOIN book_growth_generations AS used ON used.novel=a.novel AND used.generation=a.generation '
        'WHERE a.novel=? AND a.lesson=?) ORDER BY g.generation DESC LIMIT ?',
        (ident, ident, lesson, _OBSERVED_WINDOW),
    ).fetchall()
    if len(before) < _OBSERVED_MIN:
        return None
    return dict(
        before=dict(present=sum(phrase in json.loads(tags) for (tags,) in before), total=len(before)),
        with_lesson=dict(present=sum(row['phrase_found'] for row in applied), total=len(applied)),
    )


def state(db, ident):
    lessons = []
    for lesson, phrase, status in db.execute(
            'SELECT id,phrase,status FROM book_growth_lessons WHERE novel=? ORDER BY id DESC', (ident,)):
        sources = [dict(generation=row[0]) for row in db.execute(
            'SELECT generation FROM book_growth_edits WHERE novel=? AND phrase=? ORDER BY generation DESC LIMIT 20',
            (ident, phrase))]
        applications = [dict(generation=gen,phrase_found=phrase in json.loads(tags)) for gen,tags in db.execute(
            'SELECT a.generation,g.phrases FROM book_growth_applications AS a '
            'JOIN book_growth_generations AS g ON a.novel=g.novel AND a.generation=g.generation '
            'WHERE a.novel=? AND a.lesson=? ORDER BY a.generation DESC LIMIT 20',(ident,lesson))]
        outcome_sources=[dict(generation=gen,rating=rating) for gen,rating in db.execute(
            'SELECT generation,rating FROM book_growth_outcome_signals WHERE novel=? AND phrase=? '
            'ORDER BY generation DESC LIMIT 16',(ident,phrase))]
        comparison = _comparison(phrase)
        comparison['observed'] = _observed_comparison(db, ident, lesson, phrase, applications)
        lessons.append(dict(id=lesson, status=status, rule=_rule(phrase), phrase=phrase, sources=sources,
                            applications=applications, outcome_sources=outcome_sources, comparison=comparison))
    ratings = [dict(generation=generation, rating=rating) for generation, rating in db.execute(
        'SELECT generation,rating FROM book_growth_feedback WHERE novel=? ORDER BY generation DESC LIMIT 30', (ident,))]
    return dict(lessons=lessons, feedback=ratings)
