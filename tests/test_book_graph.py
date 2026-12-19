import copy
import sqlite3
import unittest

import book_graph
import books


def part(ident, changes, aftermath=''):
    return dict(id=ident, chapter=ident, title=f'Часть {ident}', text='Текст части.',
                changes=changes, aftermath=aftermath)


class GraphTests(unittest.TestCase):
    def setUp(self):
        self.unknown = 'Не знает · Антон · Личность королевы'
        self.known = 'Знает · Антон · Личность королевы'
        self.kinship = 'Родство · Королева-мать · Тэнри'
        self.emotion = 'Боится · Тэнри · Королева-мать'
        self.one = part(10, {self.unknown:'Пока не догадался.', self.kinship:'мать'})
        self.two = part(20, {self.known:'Она открылась ему.', self.emotion:'да'},
                        'Тэнри не может вернуться незамеченной.')
        self.state = dict(parts=[self.one, self.two],
                          canon={self.known:dict(value=self.two['changes'][self.known], part_id=20),
                                 self.kinship:dict(value='мать', part_id=10),
                                 self.emotion:dict(value='да', part_id=20)}, draft=None)

    def test_graph_types_and_provenance(self):
        result = book_graph.inspect(self.state, full=True)
        graph = {edge['kind']:edge for edge in result['edges']}
        self.assertEqual({'known', 'kinship', 'emotion', 'consequence'}, set(graph))
        self.assertEqual('fact', graph['kinship']['sourceType'])
        self.assertEqual(self.kinship + ': мать', graph['kinship']['quote'])
        self.assertEqual(10, graph['kinship']['partId'])
        self.assertEqual('Тэнри не может вернуться незамеченной.', graph['consequence']['quote'])
        self.assertEqual('aftermath', graph['consequence']['sourceType'])
        self.assertEqual({edge['from'] for edge in result['edges']} | {edge['to'] for edge in result['edges']},
                         {node['id'] for node in result['nodes']})
        timeline = {row['key']: row for row in result['history']}
        self.assertTrue(timeline[self.known]['current'])
        self.assertFalse(timeline[self.unknown]['current'])
        self.assertEqual(10, timeline[self.unknown]['partId'])

    def test_draft_edges_are_only_hypotheses(self):
        self.state['draft'] = dict(chapter=20, facts={'Любит · Тэнри · Антон':'да'},
                                   prompt='Королева мать 25 хвостов. Даже дочка её боится, нынешняя королева.')
        before = copy.deepcopy(self.state)
        result = book_graph.inspect(self.state)
        self.assertEqual({'kinship','emotion'}, {item['kind'] for item in result['hypotheses']})
        self.assertEqual(3, len(result['hypotheses']))
        self.assertTrue(all(not item['confirmed'] and item['partId'] is None for item in result['hypotheses']))
        self.assertFalse(any(edge['label']=='любит' for edge in result['edges']))
        self.assertEqual(before, self.state)

    def test_draft_fear_with_another_object_does_not_imply_mother(self):
        self.state['draft'] = dict(prompt='Королева-мать. Её дочь боится собак.')
        graph = book_graph.inspect(self.state)
        self.assertEqual(['kinship'], [row['kind'] for row in graph['hypotheses']])

    def test_scene_filtered_and_full_bounded(self):
        self.assertNotIn('kinship', {row['kind'] for row in book_graph.inspect(self.state)['edges']})
        self.assertIn('kinship', {row['kind'] for row in book_graph.inspect(self.state, 'Тэнри')['edges']})
        many = [part(i, {f'Персонаж · Новый {i}':'описание'}, f'Следствие {i}') for i in range(1,151)]
        result = book_graph.inspect(dict(parts=many,canon={}), full=True)
        self.assertEqual(60, len(result['edges']))
        self.assertEqual(100, len(result['history']))
        self.assertTrue(result['truncated'])

    def test_accepted_sqlite_state_scoped_to_book(self):
        with sqlite3.connect(':memory:') as db:
            books.initialize(db)
            db.execute("INSERT INTO novels(id,title,premise) VALUES ('a','A',''),('b','B','')")
            db.execute("INSERT INTO novel_parts(novel,chapter,title,text,changes) "
                       "VALUES ('a',1,'A','Текст','{}'),('b',1,'B','Другой роман','{}')")
            ident = db.execute("SELECT id FROM novel_parts WHERE novel='b'").fetchone()[0]
            db.execute("INSERT INTO novel_scene_style(part_id,tone,pov,aftermath) VALUES (?,'','','Тайна Б')",
                       (ident,))
            self.assertEqual([], book_graph.inspect(books.state(db,'a'), full=True)['edges'])
            self.assertEqual('Тайна Б', book_graph.inspect(books.state(db,'b'), full=True)['edges'][0]['quote'])
