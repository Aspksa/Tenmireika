import sqlite3
import unittest

import book_recall_feedback as feedback
from books import slot
from novel_long_memory import collect


class CausalRecallTest(unittest.TestCase):
    def test_explicit_causality_exact_and_as_of(self):
        def part(i, changes):
            return dict(id=i, chapter=i, title=str(i), changes=changes, text='')
        a = part(1, {'Причина · Ледоход · Мост рухнул': 'да',
                     'Причина · Снег · Крыша обвалилась': 'нет',
                     'Последствие · Мост · Торговцы ушли': 'да'})
        b = part(2, {'Причина · Мост рухнул · Торговцы ушли': 'да',
                     'Причина · Мост рухнул ночью · Пришла стража': 'да'})
        c = part(3, {'Причина · Торговцы ушли · Ледоход': 'да'})
        state = dict(parts=[a, b], canon={}, draft={'facts': c['changes']})
        row, = collect(state, 'ледоход', slot)['causalChains']
        self.assertEqual([x['partId'] for x in row['steps']], [1, 2])
        self.assertEqual(row['steps'][-1]['effect'], 'Торговцы ушли')
        self.assertEqual(collect(state, 'снег', slot)['causalChains'], [])
        self.assertEqual(collect(dict(state, parts=[a, b, c]), 'ледоход', slot)['causalChains'], [])
        negate = part(4, {'Причина · Мост рухнул · Торговцы ушли': 'нет'})
        row, = collect(dict(state, parts=[a, b, negate]), 'ледоход', slot)['causalChains']
        self.assertEqual(len(row['steps']), 1)

    def test_feedback_is_scoped_reversible_and_needs_two_marks(self):
        with sqlite3.connect(':memory:') as db:
            feedback.initialize(db)
            a = 'мост купцы телега'
            b = 'мост купцы телега рынок'
            feedback.mark(db, 'one', a, 'Тэнри', 5, 1, True)
            feedback.mark(db, 'one', a.upper(), 'Тэнри', 5, 1, True)
            self.assertEqual(feedback.hints(db, 'one', a, 'Тэнри', 5),
                             dict(marked=[1], demoted=[]))
            feedback.mark(db, 'one', b, 'Тэнри', 5, 1, True)
            self.assertEqual(feedback.hints(db, 'one', b, 'Тэнри', 5),
                             dict(marked=[1], demoted=[1]))
            for scope in [('two', 'Тэнри', 5), ('one', 'Мирай', 5), ('one', 'Тэнри', 6)]:
                book, pov, anchor = scope
                self.assertEqual(feedback.hints(db, book, a, pov, anchor),
                                 dict(marked=[], demoted=[]))
            self.assertEqual(feedback.hints(db, 'one', 'мост телега', 'Тэнри', 5),
                             dict(marked=[], demoted=[]))
            feedback.mark(db, 'one', b, 'Тэнри', 5, 1, False)
            self.assertEqual(feedback.hints(db, 'one', b, 'Тэнри', 5),
                             dict(marked=[], demoted=[]))


if __name__ == '__main__':
    unittest.main()
