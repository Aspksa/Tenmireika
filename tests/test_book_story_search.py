"""Offline collection of indirect plot searches and non-evidence."""
import unittest
from unittest.mock import patch

import book_rag
from tests import test_books


def part(ident, text):
    return dict(id=ident, chapter=ident, title='Сцена', text=text)


class BookStorySearch(unittest.TestCase):
    def test_book_wide_search_uses_older_parts_and_labels_indirect_evidence(self):
        older='Дочь не поклонилась матери. Шагнула к столу.'
        parts=[part(1,older)]+[part(i,'В зале догорали свечи.') for i in range(2,320)]
        outcome=book_rag.search(dict(parts=parts),'Когда дочь впервые пошла против матери?')
        self.assertEqual(outcome['references'][0]['quote'],older)
        self.assertEqual(outcome['references'][0]['partId'],1)
        self.assertEqual(outcome['references'][0]['match'],'indirect')
        self.assertTrue(outcome['uncertain'])
        self.assertTrue(outcome['bounded'])
        self.assertIn('не доказывает',outcome['message'])
        regular=book_rag.search(dict(parts=parts),'Где дочь ослушалась матери?')
        self.assertEqual(regular['references'][0]['partId'],1)

    def test_search_does_not_promote_hypothetical_or_unrelated_actions(self):
        actual='Дочь не поклонилась матери.'
        parts=[part(1,'Дочь подумала: если бы она не поклонилась матери, всё бы изменилось.'),
               part(2,'Она не поклонилась стражнику.'),
               part(3,'Дочь не осмелилась возразить матери.'),
               part(4,actual)]
        found=book_rag.search(dict(parts=parts),'Где дочь впервые пошла против матери?')
        self.assertEqual([x['quote'] for x in found['references']],[actual])
        self.assertTrue(found['uncertain'])
        no_event=book_rag.search(dict(parts=parts[:-1]),'Где дочь впервые пошла против матери?')
        self.assertTrue(no_event['uncertain'])
        self.assertNotIn('indirect',[x['match'] for x in no_event['references']])

    def test_other_indirect_events_and_missing_roles_do_not_become_certainty(self):
        for question,text in [('Где Мира призналась?', 'Мира проговорилась у окна.'),
                              ('Где Антон ушёл?', 'Антон вышел за ворота.')]:
            with self.subTest(question=question):
                outcome=book_rag.search(dict(parts=[part(1,text)]),question)
                self.assertEqual(outcome['references'][0]['quote'],text)
                self.assertEqual(outcome['references'][0]['match'],'indirect')
                self.assertTrue(outcome['uncertain'])

    def test_end_of_long_part_survives_bounded_passage_sampling(self):
        text='Дочь не поклонилась матери.'
        book=dict(parts=[part(1, ('Мокрый двор.\n\n'*2400)+text),part(2,'Солнце вышло из-за облаков.')])
        with patch.object(book_rag,'MAX_PASSAGES',24):
            found=book_rag.search(book,'Где дочь пошла против матери?')
        self.assertEqual(found['references'][0]['quote'],text)
        self.assertTrue(found['bounded'])


class BookStorySearchAPI(unittest.TestCase):
    setUp=test_books.BookWorkshop.setUp
    start=test_books.BookWorkshop.start
    stop=test_books.BookWorkshop.stop
    request=test_books.BookWorkshop.request

    @patch('server.completion')
    def test_offline_search_excludes_foreign_book_and_draft(self, model):
        first=self.request('create',title='Корона')['book']
        another=self.request('create',title='Другой роман')['book']
        for book,text in [(first,'Дочь не поклонилась матери.'),
                          (another,'Дочь ослушалась матери. ЧУЖАЯ_КНИГА')]:
            self.request('acceptEdited',id=book['id'],book_version=book['version'],text=text)
        draft=self.request('save',id=first['id'],text='Дочь пошла против матери. ЧЕРНОВИК')
        outcome=self.request('bookSearch',id=first['id'],query='Где дочь впервые пошла против матери?')
        self.assertEqual(outcome['references'][0]['quote'],'Дочь не поклонилась матери.')
        self.assertNotIn('ЧУЖАЯ_КНИГА',str(outcome))
        self.assertNotIn('ЧЕРНОВИК',str(outcome))
        self.assertEqual(self.request('get',id=first['id']),draft)
        model.assert_not_called()


class SceneRecallCoverage(unittest.TestCase):
    def test_recall_from_early_part_after_hundreds_of_newer_parts(self):
        quote='Янтарная застёжка была спрятана под ступенью.'
        parts=[part(1,quote)]+[part(i,'Поднимался ветер.') for i in range(2,340)]
        sources,limited=book_rag.recall(dict(parts=parts),'Янтарная застёжка')
        self.assertTrue(limited)
        self.assertEqual(sources[0]['quote'],quote)
        self.assertEqual(sources[0]['partId'],1)

    def test_same_quote_is_not_returned_twice_or_mistaken_for_a_new_fact(self):
        quote='Старинное зеркало стояло у стены.'
        parts=[part(1,quote),part(2,quote),part(3,'Стемнело.')]
        sources,limited=book_rag.recall(dict(parts=parts),'Старинное зеркало')
        self.assertFalse(limited)
        self.assertEqual([x['quote'] for x in sources],[quote])
        self.assertNotIn('evidence',sources[0])
