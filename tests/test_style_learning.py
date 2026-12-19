import sqlite3
import unittest
from unittest.mock import patch

import book_growth as growth
import literary_style_lessons as style


CONTEXT = 'Антон не подошёл к окну. Никто в комнате не смел смотреть на королеву. Мирай сжала холодные пальцы.'
EXAMPLES = {
    style.NARRATION: [('Мирай закрыла дверь. Мирай закрыла дверь. Антон испугался.',
                       'Мирай закрыла дверь. Антон испугался.'),
                      ('Антон отложил письмо. Антон отложил письмо. В коридоре ждали.',
                       'Антон отложил письмо. В коридоре ждали.')],
    style.VOCATIVE: [('— Ваше Величество, Ваше Величество, дверь закрыта.',
                      '— Ваше Величество, дверь закрыта.'),
                     ('— Моя госпожа, Моя госпожа, нам пора.',
                      '— Моя госпожа, нам пора.')],
}


class StyleLearning(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        growth.initialize(self.db)

    def test_control_learning_on_distinct_drafts_and_undo(self):
        for kind, examples in EXAMPLES.items():
            novel = kind
            for generation, (before,after) in enumerate(examples, 1):
                before,after = CONTEXT+'\n'+before, CONTEXT+'\n'+after
                growth.record_generated(self.db, novel, generation, before, model_id='model-a')
                for _ in range(2):
                    growth.record_edit(self.db, novel, generation, before, after, revision=generation+10)
                if generation == 1:
                    self.assertFalse(growth.state(self.db, novel)['lessons'])
            lesson, = growth.state(self.db, novel)['lessons']
            self.assertEqual(lesson['phrase'], kind)
            self.assertEqual(lesson['sources'], [{'generation':2,'revision':12},{'generation':1,'revision':11}])
            self.assertTrue(lesson['comparison']['passed'])
            self.assertFalse(growth.active_rules(self.db, novel))
            with patch.object(style, 'control', return_value={'passed': False}), self.assertRaises(growth.GrowthError):
                growth.set_status(self.db, novel, lesson['id'], 'activate')
            growth.set_status(self.db, novel, lesson['id'], 'activate')
            self.assertEqual(growth.active_rules(self.db, novel)[0]['id'], lesson['id'])
            growth.set_status(self.db, novel, lesson['id'], 'undo')
            self.assertFalse(growth.active_rules(self.db, novel))
        self.assertFalse(growth.state(self.db, 'another')['lessons'])

    def test_uncertain_edit_narration_dialogue_and_non_generated_not_learned(self):
        before, after = EXAMPLES[style.NARRATION][0]
        for gen in (1, 2):
            growth.record_generated(self.db, 'a', gen, CONTEXT+'\n'+before)
            growth.record_edit(self.db, 'a', gen, CONTEXT+'\n'+before, CONTEXT+'\nМирай покинула замок.')
            other, corrected = EXAMPLES[style.NARRATION][1]
            growth.record_edit(self.db, 'a', gen, CONTEXT+'\n'+other, CONTEXT+'\n'+corrected)
            growth.record_edit(self.db, 'a', gen, CONTEXT+'\n'+before, CONTEXT.replace('Антон','Павел')+'\n'+after)
        self.assertFalse(growth.state(self.db, 'a')['lessons'])
        self.assertIsNone(style.correction('— Не уходи! Не уходи!', style.NARRATION))
        self.assertIsNone(style.correction('— Мирай, Мирай, не уходи!', style.VOCATIVE))
