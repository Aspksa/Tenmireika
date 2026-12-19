from copy import deepcopy
from unittest import TestCase

import book_continuity
import books


def _part(ident, **changes):
    return {'id': ident, 'chapter': 1, 'title': f'Сцена {ident}', 'changes': changes}


class BookContinuityTests(TestCase):
    def setUp(self):
        self.unknown = 'Не знает · Антон · Личность королевы'
        self.known = 'Знает · Антон · Личность королевы'
        self.fear = 'Боится · Тэнри · Королева-мать'
        self.trust = 'Доверяет · Тэнри · Королева-мать'
        self.location = 'Место · Антон'
        self.object = 'Предмет · Ключ Антона'
        self.current = {
            'parts': [
                _part(1, **{self.unknown:'Тайна', self.location:'Лианор', self.object:'В кармане',
                            self.fear:'да', 'Начало линии · Незнакомка':'Ушла за Антоном',
                            'Конец линии · Неизвестная':'Нет открытия'}),
                _part(3, **{self.fear:'сильнее', 'Начало линии · Незнакомка':'Снова подглядывает',
                            'Линия открыта · Ключ':'Возник второй ключ'}),
                _part(5, **{self.known:'Она открылась', self.trust:'да',
                            'Конец линии · Незнакомка':'Она назвала себя'}),
            ],
            'canon': {self.known: {'value': 'Некорректный поздний снимок', 'part_id': 99}},
            'draft': {'facts':{}, 'prompt':''},
        }

    def view(self, **args):
        return book_continuity.inspect(self.current, books.slot, **args)

    def test_as_of_scene_in_same_chapter_and_isolation(self):
        self.assertEqual(self.view(before=1)['knowledge'], [])
        before = self.view(before=5)
        self.assertEqual(before['target']['partId'], 5)
        self.assertEqual(before['scope'], 'before')
        self.assertEqual(before['knowledge'][0]['state'], 'unknown')
        self.assertEqual(before['knowledge'][0]['source']['partId'], 1)
        after = self.view(before=5, after=True)
        self.assertEqual(after['scope'], 'after')
        self.assertEqual(after['knowledge'][0]['state'], 'known')
        self.assertEqual(after['knowledge'][0]['source']['partId'], 5)
        self.assertEqual(after['knowledge'], self.view()['knowledge'])
        for bad in (True, '5', 99):
            with self.assertRaises(ValueError):
                self.view(before=bad)
        with self.assertRaises(ValueError):
            self.view(after=True)

    def test_pair_history_does_not_infer_fear_ended(self):
        result = self.view()
        self.assertEqual([5, 3, 1], [row['source']['partId'] for row in result['relations']])
        fear_rows = [row for row in result['relations'] if row['key'] == self.fear]
        self.assertTrue(fear_rows[0]['current'])
        self.assertFalse(fear_rows[1]['current'])
        self.assertEqual(fear_rows[0]['source']['sourceType'], 'accepted_fact')
        self.assertEqual(fear_rows[0]['from'], 'Тэнри')
        self.assertEqual(fear_rows[0]['to'], 'Королева-мать')

    def test_closed_thread_preserves_first_open_and_reopening(self):
        before = self.view(before=5)
        self.assertEqual({'Незнакомка', 'Ключ'}, {row['label'] for row in before['threads']['open']})
        self.assertFalse(before['threads']['closed'])
        after = self.view()
        closed, = after['threads']['closed']
        self.assertEqual(closed['opened']['partId'], 1)
        self.assertEqual(closed['closed']['partId'], 5)
        self.assertEqual(closed['closed']['value'], 'Она назвала себя')
        self.assertEqual([x['label'] for x in after['threads']['open']], ['Ключ'])
        self.current['parts'].append(_part(6, **{'Начало линии · Незнакомка':'Вернулась'}))
        reopened = self.view()['threads']
        self.assertEqual(reopened['open'][0]['opened']['partId'], 6)
        self.assertEqual(reopened['closed'][0]['opened']['partId'], 1)

    def test_narrow_checks_and_no_mutation(self):
        state = deepcopy(self.current)
        checks = self.view(before=5, facts={self.known:'Уже знает', self.location:'Столица',
                                          self.object:'На столе', 'Хвосты · Тэнри':'20'})['checks']
        self.assertEqual({row['kind'] for row in checks}, {'knowledge', 'location', 'object'})
        self.assertTrue(all(row['before']['source']['partId'] == 1 for row in checks))
        self.assertTrue(all(row['sourceType'] == 'draft_fact' for row in checks))
        self.assertEqual(self.current, state)
        prompt = 'Антон знает личность королевы.'
        result, = self.view(before=5, prompt=prompt)['checks']
        self.assertEqual(result['sourceType'], 'draft_prompt')
        self.assertEqual(result['after']['key'], self.known)
        self.assertFalse(self.view(prompt=prompt)['checks'])
        for ambiguous in ('Антон не знает личность королевы.',
                          'Антон знает личность королевы?',
                          'Если бы Антон знал личность королевы.',
                          'В прошлом. Антон знает личность королевы.',
                          'Он знает личность королевы.',
                          'Антон сказал: «Антон знает личность королевы».'):
            self.assertFalse(self.view(before=5, prompt=ambiguous)['checks'])
        self.assertFalse(self.view(before=5, prompt='Флэшбэк.', facts={self.location:'Столица'})['checks'])
