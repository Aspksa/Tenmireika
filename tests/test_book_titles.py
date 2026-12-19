"""Automatic book titles are local, optional and novel-specific."""
from unittest import TestCase
from unittest.mock import patch

from tests import test_books


class BookTitles(TestCase):
    setUp=test_books.BookWorkshop.setUp
    start=test_books.BookWorkshop.start
    stop=test_books.BookWorkshop.stop
    request=test_books.BookWorkshop.request

    @patch('server.completion')
    def test_preview_uses_motifs_and_never_opens_a_book(self, model):
        notes='Королева-мать владеет магией огня. Дочь наследует корону.'
        preview=self.request('titlePreview',premise=notes)
        self.assertEqual(preview['title'],'Пламя двух корон')
        self.assertEqual(self.request('list')['books'],[])
        result=self.request('create',premise=notes)
        self.assertEqual(result['book']['title'],preview['title'])
        self.assertEqual(result['book']['premise'],notes)
        self.assertEqual(result['canon'],{})
        self.assertFalse(result['parts'])
        self.request('trash',id=result['book']['id'],book_version=result['book']['version'])
        self.assertEqual(self.request('list')['books'],[])
        self.assertEqual(self.request('titlePreview',premise=notes)['title'],'Наследница огня')
        model.assert_not_called()

    @patch('server.completion')
    def test_manual_title_and_other_motifs(self, model):
        created=self.request('create',title='Вечер без короны')
        self.assertEqual(created['book']['title'],'Вечер без короны')
        self.assertEqual(created['book']['premise'],'')
        self.assertEqual(self.request('titlePreview',premise='На орбите нашли след тайного заговора.')['title'],
                         'Тайна пустой орбиты')
        self.assertEqual(self.request('titlePreview',premise='Герой долго сидел и ждал.')['title'],'Новая история')
        self.request('create',status=400)
        self.request('titlePreview',premise='  ',status=400)
        self.request('titlePreview',premise='X'*4001,status=400)
        model.assert_not_called()
