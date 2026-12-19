import copy
import unittest

from books import slot
from novel_long_memory import collect


def make_part(ident, title, changes=None, aftermath='', text=''):
    return dict(id=ident, chapter=ident + 10, title=title, changes=changes or {},
                aftermath=aftermath, text=text)


def current(*parts):
    canon_by_slot = {}
    for part in parts:
        for key, value in part['changes'].items():
            canon_by_slot[slot(key)] = key, dict(value=value, part_id=part['id'])
    return dict(parts=list(parts), canon=dict(canon_by_slot.values()))


class LongMemoryTest(unittest.TestCase):
    def test_only_older_relevant_consequences_deduplicated(self):
        state = current(
            make_part(1, 'Ночь', {'Последствие · Мост': 'Мост обрушился.'}),
            make_part(2, 'Патруль', aftermath='Мост обрушился'),
            make_part(3, 'Зал', aftermath='Цветы завяли',
                      text='Мост остался цел.'),
            make_part(4, 'Последняя часть', aftermath='Мост восстановили'),
        )
        self.assertEqual(collect(state, 'Герои ищут мост', slot)['olderConsequences'],
                         [dict(text='Мост обрушился', partId=2, chapter=12, title='Патруль')])
        self.assertEqual(collect(state, 'Дальше', slot)['olderConsequences'], [])

    def test_alias_witness_only_with_supported_current_fact(self):
        first = make_part(1, 'Маска', {'Псевдоним · Тэнри': 'Лиса',
                                     'Знает · Мирай · Личность Лисы': 'Тэнри',
                                     'Знает · Ева · Личность Лисы': 'догадалась',
                                     'Знает · Павел · Личность Лисы': 'Тэнри'})
        second = make_part(2, 'Следствие',
                           {'Не знает · Павел · Личность Лисы': 'да',
                            'Знает · Антон · Личность Лиса': 'да'})
        state = current(first, second)
        state['draft'] = {'facts': {'Знает · Иван · Личность Лисы': 'Тэнри'}}
        row, = collect(state, 'Найти Лису', slot)['identities']
        self.assertEqual(row['owner'], 'Тэнри')
        self.assertEqual(set(row['witnesses']), {'Антон', 'Мирай'})
        self.assertEqual({x['partId'] for x in row['witnessSources']}, {1, 2})
        self.assertEqual(collect(current(), 'Найти Лису', slot)['identities'], [])

    def test_fact_revisions_and_threads_are_as_of_accepted_parts(self):
        earlier = make_part(1, 'Ночь', {'Одежда Тэнри': 'Белая',
                                       'Начало линии · Мост': 'Кто разрушил мост?',
                                       'Начало линии · Рынок': 'Где товар?'})
        now = make_part(2, 'Утро', {'Одежда Тэнри': 'Чёрная',
                                    'Конец линии · Рынок': 'Найден товар'},
                        text='Все знают, кто разрушил мост.')
        future = make_part(3, 'День', {'Одежда Тэнри': 'Золотая',
                                      'Конец линии · Мост': 'Назван виновник'})
        state = current(earlier, now)
        state['draft'] = {'facts': {'Одежда Тэнри': 'Зелёная'}}
        baseline = copy.deepcopy(state)
        result = collect(state, 'Тэнри осматривает мост', slot)
        change, = result['factHistory']
        self.assertEqual(change['current']['value'], 'Чёрная')
        self.assertEqual([x['value'] for x in change['previous']], ['Белая'])
        thread, = result['storyThreads']
        self.assertEqual(thread['title'], 'Мост')
        self.assertEqual(thread['reason'], 'cue_match')
        self.assertEqual(thread['partId'], 1)
        self.assertEqual(state, baseline)
        self.assertEqual(collect(current(earlier, now, future), 'мост', slot)['storyThreads'], [])


if __name__ == '__main__':
    unittest.main()
