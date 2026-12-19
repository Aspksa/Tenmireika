"""Model-specific growth evidence is descriptive, not a quality measure."""
import sqlite3
import unittest

import book_growth as growth


PHRASE = "На мгновение повисла тишина."


class ModelEvidence(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.execute('CREATE TABLE book_growth_generations(novel TEXT NOT NULL, generation INTEGER NOT NULL, '
                        'phrases TEXT NOT NULL, PRIMARY KEY(novel,generation))')
        self.db.execute("INSERT INTO book_growth_generations VALUES ('a',1,'[]')")
        growth.initialize(self.db)
        growth.initialize(self.db)

    def put(self, gen, model, text, rating, applied=()):
        growth.record_generated(self.db, 'a', gen, text, applied, model_id=model)
        growth.feedback(self.db, 'a', gen, rating)

    def test_legacy_and_cross_model_ratings_do_not_propose_lesson(self):
        self.put(2, 'A', PHRASE, 'did_not_fit')
        self.put(3, 'A', PHRASE, 'did_not_fit')
        self.put(4, 'B', 'Ответила.', 'better')
        self.put(5, 'B', 'Ответила.', 'better')
        for gen in (1, 6, 7, 8):
            if gen != 1:
                self.put(gen, '', PHRASE if gen in (6, 7) else 'Ответила.',
                         'did_not_fit' if gen in (6, 7) else 'better')
            else:
                growth.feedback(self.db, 'a', gen, 'better')
        state = growth.state(self.db, 'a')
        self.assertEqual(state['lessons'], [])
        self.assertEqual(state['models'], [
            {'model_id':None,'generations':4,'rated':4},
            {'model_id':'A','generations':2,'rated':2},
            {'model_id':'B','generations':2,'rated':2},
        ])

    def test_rating_baseline_and_outcomes_remain_model_local_after_undo(self):
        self.put(2, 'A', PHRASE, 'did_not_fit')
        self.put(3, 'A', PHRASE, 'did_not_fit')
        self.put(4, 'A', 'Ответила.', 'better')
        self.put(5, 'A', 'Ответила.', 'better')
        self.put(6, 'B', PHRASE, 'better')
        state = growth.state(self.db, 'a')
        lesson = state['lessons'][0]['id']
        self.assertEqual({row['model_id'] for row in state['lessons'][0]['outcome_sources']}, {'A'})
        growth.set_status(self.db, 'a', lesson, 'activate')
        self.put(7, 'A', 'Ответила.', 'better', [lesson])
        self.put(8, 'A', 'Ответила.', 'better', [lesson])
        self.put(9, 'B', 'Ответила.', 'better', [lesson])
        self.put(10, '', 'Ответила.', 'better', [lesson])
        growth.set_status(self.db, 'a', lesson, 'undo')
        self.put(11, 'A', 'Ответила.', 'did_not_fit')
        current = growth.state(self.db, 'a')['lessons'][0]
        self.assertEqual(current['status'], 'undone')
        self.assertEqual(growth.active_rules(self.db, 'a'), [])
        self.assertEqual(current['model_outcomes'], [
            {'model_id':'A','baseline':{'better':2,'did_not_fit':2,'total':4},
             'with_lesson':{'better':2,'did_not_fit':0,'total':2},'comparable':True},
            {'model_id':'B','baseline':{'better':1,'did_not_fit':0,'total':1},
             'with_lesson':{'better':1,'did_not_fit':0,'total':1},'comparable':False},
        ])
