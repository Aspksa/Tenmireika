import sqlite3
import unittest

import book_growth as growth


PHRASE = 'на мгновение повисла тишина'
PREFIX = 'Мирай закрыла дверь и прислушалась. За нею шаги прошли и вдруг стихли. '
SUFFIX = ' Кто-то вернулся к лестнице, и Тэнри придвинула лампу ближе к краю стола.'
GENERATED = PREFIX + PHRASE.capitalize() + '.' + SUFFIX
EDITED = PREFIX + 'Рыжая поправила фитиль.' + SUFFIX


class BookGrowthTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        growth.initialize(self.db)
        self.addCleanup(self.db.close)

    def generated(self, ident, generation, text=GENERATED, applied=()):
        growth.record_generated(self.db, ident, generation, text, applied)

    def remove_phrase(self, ident, generation):
        self.generated(ident, generation)
        growth.record_edit(self.db, ident, generation, GENERATED, EDITED)

    def there_is_one_pending_lesson(self):
        self.remove_phrase('a', 1)
        self.remove_phrase('a', 3)
        return growth.state(self.db, 'a')['lessons'][0]

    def test_clear_outcome_pattern_proposes_but_does_not_activate(self):
        for generation,text,rating in [(1,GENERATED,'did_not_fit'),(2,GENERATED,'did_not_fit'),
                                       (3,EDITED,'better'),(4,EDITED,'better')]:
            growth.record_generated(self.db, 'a', generation, text, model_id='model-a')
            growth.feedback(self.db,'a',generation,rating)
        lesson,=growth.state(self.db,'a')['lessons']
        self.assertEqual(lesson['status'],'todo')
        self.assertEqual(len(lesson['outcome_sources']),4)
        self.assertEqual(growth.active_rules(self.db,'a'),[])
        self.assertFalse(growth.state(self.db,'b')['lessons'])

    def test_requires_two_separate_generations_and_explicit_activation(self):
        self.remove_phrase('a', 1)
        growth.record_edit(self.db, 'a', 1, GENERATED, EDITED)
        self.assertEqual(growth.state(self.db, 'a')['lessons'], [])
        self.remove_phrase('b', 1)
        self.assertEqual(growth.state(self.db, 'b')['lessons'], [])
        self.remove_phrase('a', 3)
        lesson, = growth.state(self.db, 'a')['lessons']
        self.assertEqual(lesson['status'], 'todo')
        self.assertEqual(lesson['sources'], [{'generation': 3}, {'generation': 1}])
        self.assertIn(PHRASE, lesson['rule'])
        self.assertEqual(growth.active_rules(self.db, 'a'), [])
        growth.set_status(self.db, 'a', lesson['id'], 'activate')
        self.assertEqual(growth.active_rules(self.db, 'a'), [{'id': lesson['id'], 'rule': lesson['rule']}])
        self.assertEqual(growth.active_rules(self.db, 'b'), [])

    def test_only_suitable_actual_edits_not_generation_or_feedback(self):
        self.generated('a', 1)
        self.generated('a', 2)
        growth.feedback(self.db, 'a', 1, 'did_not_fit')
        growth.feedback(self.db, 'a', 2, 'better')
        for generation in (1, 2):
            growth.record_edit(self.db, 'a', generation, GENERATED, 'Стереть весь текст.')
            growth.record_edit(self.db, 'a', generation, GENERATED, GENERATED)
            growth.record_edit(self.db, 'a', generation, GENERATED, GENERATED.upper())
            growth.record_edit(self.db, 'a', None, GENERATED, EDITED)
        self.assertEqual(growth.state(self.db, 'a')['lessons'], [])
        self.assertEqual(growth.state(self.db, 'b'), {'lessons': [], 'feedback': []})
        self.assertEqual(growth.state(self.db, 'a')['feedback'], [
            {'generation': 2, 'rating': 'better'}, {'generation': 1, 'rating': 'did_not_fit'}])
        with self.assertRaises(growth.GrowthError):
            growth.feedback(self.db, 'b', 1, 'better')
        with self.assertRaises(growth.GrowthError):
            growth.feedback(self.db, 'a', 2, 'accepted')

    def test_grows_with_application_but_undo_and_dismiss_prevent_future_use(self):
        lesson = self.there_is_one_pending_lesson()
        ident = lesson['id']
        with self.assertRaises(growth.GrowthError):
            growth.set_status(self.db, 'b', ident, 'activate')
        growth.set_status(self.db, 'a', ident, 'dismiss')
        self.assertEqual(growth.active_rules(self.db, 'a'), [])
        growth.set_status(self.db, 'a', ident, 'undo')
        growth.set_status(self.db, 'a', ident, 'activate')
        applied = [entry['id'] for entry in growth.active_rules(self.db, 'a')]
        self.generated('a', 4, EDITED, applied)
        self.generated('b', 4, EDITED, applied)
        growth.set_status(self.db, 'a', ident, 'undo')
        self.generated('a', 5, GENERATED, [entry['id'] for entry in growth.active_rules(self.db, 'a')])
        updated, = growth.state(self.db, 'a')['lessons']
        self.assertEqual(updated['status'], 'undone')
        self.assertEqual(updated['applications'], [{'generation': 4, 'phrase_found': False}])
        self.assertEqual(growth.active_rules(self.db, 'a'), [])
        self.assertEqual(growth.state(self.db, 'b')['lessons'], [])

    def test_observed_requires_enough_actual_inclusions_and_excludes_other_versions(self):
        lesson = self.there_is_one_pending_lesson()
        ident = lesson['id']
        read = lambda: growth.state(self.db, 'a')['lessons'][0]['comparison']['observed']
        self.assertIsNone(read())
        self.generated('a', 2, EDITED)  # real pre-application absence
        self.generated('b', 2, GENERATED, [ident])  # wrong book
        growth.set_status(self.db, 'a', ident, 'activate')
        self.generated('a', 4, EDITED, [ident])
        self.assertIsNone(read())
        self.generated('a', 5, GENERATED)  # no inclusion, even though activated
        self.assertIsNone(read())
        self.generated('a', 6, GENERATED, [ident])
        growth.set_status(self.db, 'a', ident, 'undo')
        self.generated('a', 7, GENERATED)
        self.assertEqual(read(), {
            'before': {'present': 2, 'total': 3},
            'with_lesson': {'present': 1, 'total': 2},
        })

    def test_observed_windows_are_limited_and_use_first_application_cutoff(self):
        lesson = self.there_is_one_pending_lesson()
        ident = lesson['id']
        for generation in range(4, 17):
            self.generated('a', generation, EDITED)
        growth.set_status(self.db, 'a', ident, 'activate')
        for generation in range(17, 44, 2):
            self.generated('a', generation, EDITED if generation < 21 else GENERATED, [ident])
            self.generated('a', generation+1, EDITED)  # not counted in either period
        comparison = growth.state(self.db, 'a')['lessons'][0]['comparison']['observed']
        self.assertEqual(comparison, {
            'before': {'present': 0, 'total': 12},
            'with_lesson': {'present': 12, 'total': 12},
        })

    def test_fixture_reports_phrase_count_not_quality_and_rolls_back(self):
        lesson = self.there_is_one_pending_lesson()
        comparison = lesson['comparison']
        self.assertEqual((comparison['baseline_hits'], comparison['with_lesson_hits']), (1, 0))
        self.assertIn('не оценка качества', comparison['check'])
        self.db.rollback()
        self.assertEqual(growth.state(self.db, 'a'), {'lessons': [], 'feedback': []})


if __name__ == '__main__':
    unittest.main()
