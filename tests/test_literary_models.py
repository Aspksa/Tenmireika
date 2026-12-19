"""Model confirmation, current catalogue price checks and per-scene routing."""
import json
from unittest import TestCase
from unittest.mock import patch

import literary_models
from tests import test_books


FREE='GigaChat/GigaChat-4-708B-A41'
DEEP='deepseek-ai/DeepSeek-V4.1-Flash-1214'
QWEN='qwen/qwen3.7-flash'
RATES={FREE:('0','0'),DEEP:('24.4122','122'),QWEN:('5.34','23.14')}


class Catalogue(TestCase):
    def test_parser_binds_prices_to_exact_model_card(self):
        def card(ident,input_price,output_price):
            return ('<div data-test-id="foundation-model"><div><span>Входные токены, 1 млн</span>'
                    '<span>'+input_price+'</span><span>Генерируемые токены, 1 млн</span>'
                    '<span>'+output_price+'</span><a href="https://console.cloud.ru/spa/ml-foundation-models/'
                    'models?model-id='+ident+'">В Консоль</a></div></div>')
        page=card(FREE,'Бесплатно','Бесплатно')+card(DEEP,'24.4122<!-- --> ₽','122 ₽')+card(QWEN,'5,34 ₽','23.14 ₽')
        self.assertEqual(literary_models.parse_catalog(page),RATES)
        conflicting=page+card(FREE,'10 ₽','20 ₽')
        self.assertNotIn(FREE,literary_models.parse_catalog(conflicting))
        self.assertEqual(literary_models.parse_catalog('<div>Бесплатно</div>'),{})


class LiteraryProfiles(TestCase):
    setUp=test_books.BookWorkshop.setUp
    start=test_books.BookWorkshop.start
    stop=test_books.BookWorkshop.stop
    request=test_books.BookWorkshop.request

    @patch('literary_models.rates',return_value=RATES)
    @patch('server.completion')
    def test_three_routes_are_bound_to_own_confirmation(self, model, rates):
        book=self.request('create',title='Две короны')['book']['id']
        model.return_value=json.dumps({'text':'Дочь подняла взгляд.'})
        revision=None
        last=None
        for profile,ident,paid in [('free',FREE,False),('deepseek',DEEP,True),('qwen',QWEN,True)]:
            bundle=dict(id=book,revision=revision,prompt='Дочь спорит с матерью.',literaryProfile=profile)
            preview=self.request('scenePreview',**bundle)
            self.assertEqual(preview['model']['id'],ident)
            self.assertEqual(preview['model']['paid'],paid)
            before=model.call_count
            if paid:
                self.request('generate',**bundle,cloud=True,token=preview['token'],status=400)
                self.assertEqual(model.call_count,before)
            if last:
                self.request('generate',**bundle,cloud=True,confirmPaid=True,token=last,status=409)
                self.assertEqual(model.call_count,before)
            self.request('generate',**bundle,confirmPaid=True,token=preview['token'],status=400)
            self.assertEqual(model.call_count,before)
            actual=self.request('generate',**bundle,cloud=True,confirmPaid=paid,token=preview['token'])
            self.assertEqual(model.call_count,before+1)
            self.assertEqual(model.call_args.args[1],ident)
            self.assertEqual(model.call_args.args[2][-1]['content'],preview['body'])
            self.assertEqual(actual['draft']['literary_model']['id'],ident)
            self.assertFalse(actual['canon'])
            revision=actual['draft']['revision']
            last=preview['token']
        self.assertEqual(model.call_count,3)
        seen=self.request('bookGrowth',id=book)['models']
        self.assertEqual({row['model_id']:row['generations'] for row in seen},{FREE:1,DEEP:1,QWEN:1})

    @patch('literary_models.rates',return_value=RATES)
    @patch('server.completion')
    def test_unknown_free_price_or_changed_tariff_never_triggers_fallback(self, model, rates):
        book=self.request('create',title='Закат')['book']['id']
        free=dict(id=book,prompt='Дочь входит.',literaryProfile='free')
        preview=self.request('scenePreview',**free)
        rates.return_value={**RATES,FREE:('0','15')}
        new=self.request('scenePreview',**free)
        self.assertFalse(new['model']['allowed'])
        self.assertIsNone(new['token'])
        self.request('generate',**free,cloud=True,token=preview['token'],confirmPaid=True,status=409)
        paid={**free,'literaryProfile':'deepseek'}
        first=self.request('scenePreview',**paid)
        rates.return_value={**RATES,DEEP:('24.4122','130')}
        self.request('generate',**paid,cloud=True,token=first['token'],confirmPaid=True,status=409)
        rates.return_value={}
        self.assertIsNone(self.request('scenePreview',**free)['token'])
        self.request('scenePreview',**{**free,'literaryProfile':'arbitrary'},status=400)
        model.assert_not_called()
        self.assertIsNone(self.request('get',id=book)['draft'])
