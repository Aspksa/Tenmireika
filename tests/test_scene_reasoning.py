import unittest

import scene_reasoning as logic


class SceneReasoningTests(unittest.TestCase):
    def test_instruction_records_several_exact_clauses_and_protects_ending(self):
        prompt = 'Начни с дождя, от лица Антона и не раскрывай тайну портала; не меняй финал.'
        plan = logic.analyze(prompt, 'Начало.\n\nТочка невозврата.')
        self.assertEqual('instruction', plan['mode'])
        self.assertEqual({'open_turn','viewpoint','withhold','ending'}, {r['kind'] for r in plan['requirements']})
        self.assertTrue(all(r['evidence'] in prompt for r in plan['requirements']))
        self.assertEqual('supported', logic.review(plan,'Новое начало.\n\nТочка невозврата.')[0]['status'])
        self.assertEqual('attention', logic.review(plan,'Точка невозврата.\n\nЭпилог.')[0]['status'])
        self.assertEqual('uncertain', logic.review(logic.analyze('Сохрани финал.', ''), 'Текст.')[0]['status'])

    def test_counterfactual_is_not_an_order(self):
        for prompt in ('А если Антон изменит финал?', 'Что если Мирай его узнает?', 'Если бы Мирай всё узнала?'):
            with self.subTest(prompt=prompt):
                plan = logic.analyze(prompt,'Старый финал.')
                self.assertEqual('proposal',plan['mode'])
                self.assertEqual([],logic.review(plan,'Новый финал.'))

    def test_only_typed_physical_changes_checked_and_transition_evidence_required(self):
        plan = logic.analyze('Продолжай.', '')
        canon = {'Владелец · ключ': {'value':'Антон'}, 'Цвет · платье': {'value':'красное'}}
        facts = {'Владелец · ключ': 'Мирай', 'Цвет · платье':'белое'}
        for text in ('Антон передал ключ Мирай.', 'Антон передал ключ Мирай.\n\nОни ушли.'):
            with self.subTest(text=text):
                self.assertEqual('supported', logic.review(plan,text,facts=facts,canon=canon)[0]['status'])
        for text in ('Ключ теперь у Мирай.', 'Антон не передал ключ Мирай.', '— Антон передал ключ Мирай.', 'Если бы Антон передал ключ Мирай.'):
            with self.subTest(text=text):
                findings = logic.review(plan,text,facts=facts,canon=canon)
                self.assertEqual(['uncertain'], [row['status'] for row in findings])
                self.assertNotIn('quote', findings[0])

    def test_checks_literal_opening_and_withheld_statement_but_not_pov(self):
        plan = logic.analyze('Начни с «Шёл дождь.», от лица Антона и не раскрывай, что Мирай королева.', '')
        result = logic.review(plan, 'Шёл дождь. Мирай королева.')
        self.assertEqual({'supported', 'attention', 'uncertain'}, {r['status'] for r in result})
        self.assertEqual({'Шёл дождь.', 'Мирай королева.'}, {r['quote'] for r in result if 'quote' in r})
        result = logic.review(plan, 'На дворе дождь. — Мирай королева?')
        self.assertEqual({'uncertain'}, {r['status'] for r in result})

    def test_only_exact_knowledge_contradiction_flagged(self):
        for cue,text in [('Антон не знает тайну портала.', 'Антон знает тайну портала.'),
                         ('Антон знает тайну портала.', 'Антон не знает тайну портала.')]:
            plan = logic.analyze(cue,'')
            self.assertEqual(['attention'], [r['status'] for r in logic.review(plan,text)])
            for variant in ('Если '+text[0].lower()+text[1:], '— '+text, text.replace('Антон','Мирай')):
                self.assertEqual(['uncertain'], [r['status'] for r in logic.review(plan,variant)])

    def test_observations_use_only_accepted_sources_and_cues(self):
        flags = {'Видел · Антон · портал':'Вспышка', 'Слышал · Мирай · зов':'Слово', 'Знает · Антон · портал':'Факт'}
        canon = {key:dict(value=value,part_id=1) for key,value in flags.items()}
        canon['Догадывается · Антон · портал'] = dict(value='Будущий спойлер',part_id=2)
        current = dict(canon=canon,parts=[dict(id=1,chapter=3,changes=flags)])
        seen = logic.observations(current, 'Антон и портал')
        self.assertEqual([dict(kind='seen',owner='Антон',topic='портал',value='Вспышка',
                               partId=1,chapter=3,key='Видел · Антон · портал')],seen)
        self.assertEqual([],logic.observations(current,'кузня'))
        plan = logic.analyze('Продолжай.', '')
        self.assertEqual([],logic.review(plan,'Антон видел портал.',observations=seen))
        self.assertEqual(['uncertain'], [r['status'] for r in logic.review(plan,
            'Антон знал, что портал опасен.',observations=seen)])


if __name__ == '__main__':
    unittest.main()
