"""A conflict must cite the latest actual accepted part, never model output."""

from copy import deepcopy
import sqlite3
import unittest

from book_trace_evidence import canon_conflicts
import books


class TraceEvidenceTests(unittest.TestCase):
    def test_exact_value_and_normalized_slot(self):
        canon = {'Кольцо · Алёна': {'value': 'В сундуке.', 'part_id': 3}}
        facts = {'кольцо · Алена': 'На руке.', 'Новый факт': 'Новый'}
        state = deepcopy((canon, facts))
        self.assertEqual(canon_conflicts(canon, facts, books.slot), [{
            'key': 'кольцо · Алена', 'kind': 'value',
            'before': {'key': 'Кольцо · Алёна', 'value': 'В сундуке.', 'partId': 3},
            'after': {'key': 'кольцо · Алена', 'value': 'На руке.'},
        }])
        self.assertEqual((canon, facts), state)

    def test_knowledge_flip_even_if_value_matches_and_latest_wins(self):
        known = 'Знает · Антон · Личность королевы'
        unknown = 'Не знает · Антон · Личность королевы'
        canon = {known: {'value': 'У трона.', 'part_id': 9},
                 unknown: {'value': 'Слышал слух.', 'part_id': 2}}
        rows = canon_conflicts(canon, {unknown: 'У трона.'}, books.slot)
        self.assertEqual(rows, [{
            'key': unknown, 'kind': 'knowledge',
            'before': {'key': known, 'value': 'У трона.', 'partId': 9},
            'after': {'key': unknown, 'value': 'У трона.'},
        }])
        self.assertEqual(canon_conflicts(canon, {known: 'У трона.'}, books.slot), [])
        self.assertEqual(len(books.conflicts(canon, {unknown: 'У трона.'})), len(rows))

    def test_confirmed_sqlite_state_is_book_scoped(self):
        with sqlite3.connect(':memory:') as db:
            books.initialize(db)
            db.execute("INSERT INTO novels(id,title,premise) VALUES ('a','A',''),('b','B','')")
            label = 'Кольцо'
            for novel, value in (('a', 'Дома.'), ('b', 'У трона.')):
                part = db.execute(
                    "INSERT INTO novel_parts(novel,chapter,title,text,changes) VALUES (?,1,'','Текст','{}')",
                    (novel,)).lastrowid
                db.execute("INSERT INTO novel_canon VALUES (?,?,?,?,?)",
                           (novel, books.slot(label), label, value, part))
            state = books.state(db, 'a')
            row, = canon_conflicts(state['canon'], {label: 'У трона.'}, books.slot)
            self.assertEqual(row['before']['value'], 'Дома.')
            self.assertEqual(row['before']['partId'], state['parts'][0]['id'])
            self.assertEqual(canon_conflicts(books.state(db,'b')['canon'], {label: 'У трона.'}, books.slot), [])
