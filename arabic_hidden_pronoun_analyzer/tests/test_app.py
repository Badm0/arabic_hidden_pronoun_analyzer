import io
import json
import unittest
import zipfile
from unittest.mock import patch

import app
from model_service import ModelOutputError, ModelService, SYSTEM_PROMPT, USER_PROMPT, adapt_rows, parse_output

TEXT = "كتب الطلاب الدرس ثم خرجوا مسرعين"
VERBS = [
    {"الفعل": "كتب", "الإعراب": "فعل ماض مبني على الفتح", "الفاعل": "الطلاب", "نوع_الفاعل": "اسم ظاهر"},
    {"الفعل": "خرجوا", "الإعراب": "فعل ماض مبني على الضم", "الفاعل": "واو الجماعة", "نوع_الفاعل": "ضمير متصل"},
]


class OutputTests(unittest.TestCase):
    def test_embedded_json_and_escaped_braces(self):
        payload = json.dumps({"الأفعال": VERBS}, ensure_ascii=False)
        self.assertEqual(parse_output('نص {غير صالح} ' + payload + ' نهاية'), VERBS)

    def test_invalid_output(self):
        for value in ('not json', '{"الأفعال": [1]}', '{"الأفعال": [{"الفعل":"كتب"}]}'):
            with self.subTest(value=value), self.assertRaises(ModelOutputError):
                parse_output(value)

    def test_alignment_and_repeat(self):
        rows = adapt_rows(TEXT, VERBS)
        self.assertEqual(len(rows), 6)
        self.assertEqual(rows[0]['subject_status'], 'ظاهر')
        self.assertEqual(rows[0]['explicit_subject'], 'الطلاب')
        self.assertEqual(rows[4]['subject_status'], 'متصل')
        repeated = adapt_rows('كتب، وكتب', [VERBS[0], VERBS[0]])
        self.assertEqual([r['subject_status'] for r in repeated], ['ظاهر', 'ظاهر'])

    def test_unmatched_remains_visible(self):
        rows = adapt_rows('الطلاب', VERBS)
        self.assertEqual(len(rows), 3)
        self.assertFalse(rows[1]['matched'])
        self.assertEqual(rows[1]['word'], 'كتب')

    def test_passive_and_copular(self):
        rows = adapt_rows('كُتِبَ الدرسُ، وكان الجو جميلاً', [
            {"الفعل": "كتب", "الإعراب": "فعل ماض مبني للمجهول", "الفاعل": "الدرس", "نوع_الفاعل": "نائب فاعل"},
            {"الفعل": "كان", "الإعراب": "فعل ماض ناسخ", "الفاعل": "الجو", "نوع_الفاعل": "اسم فعل ناسخ"},
        ])
        self.assertEqual(rows[0]['subject_status'], 'نائب فاعل')
        self.assertEqual(rows[2]['subject_status'], 'اسم فعل ناسخ')

    def test_hidden_subject_preserved(self):
        row = adapt_rows('يكتب', [{"الفعل": "يكتب", "الإعراب": "فعل مضارع", "الفاعل": "ضمير مستتر تقديره هو", "نوع_الفاعل": "ضمير مستتر"}])[0]
        self.assertEqual(row['subject_text'], 'ضمير مستتر تقديره هو')


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.client = app.app.test_client()

    def test_index_and_assets(self):
        self.assertEqual(self.client.get('/').status_code, 200)
        response = self.client.get('/static/chat.js')
        self.assertEqual(response.status_code, 200)
        response.close()

    def test_api_mocked_model(self):
        with patch.object(app.analyzer, 'model', object()), patch.object(app.analyzer, 'analyze', return_value=adapt_rows(TEXT, VERBS)):
            result = self.client.post('/api/analyze', json={'text': TEXT})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json[0]['explicit_subject'], 'الطلاب')
        self.assertEqual(result.json[4]['attached_subject'], 'واو الجماعة')
        self.assertEqual(len(result.json), len(TEXT.split()))

    def test_both_sentences_full_api_with_fake_generation(self):
        import contextlib
        import sys
        import types
        class Tensor:
            shape = (1, 3)
            def to(self, device): return self
        class Tokenizer:
            pad_token_id = 0
            def __init__(self): self.messages = None; self.output = ''
            def apply_chat_template(self, messages, **kwargs):
                self.messages = messages
                return {'input_ids': Tensor()}
            def decode(self, tokens, **kwargs): return self.output
        class Model:
            device = 'cpu'
            def generate(self, **kwargs): return [[1, 2, 3, 4]]
        fake_torch = types.SimpleNamespace(inference_mode=contextlib.nullcontext)
        service = ModelService()
        service.model, service.tokenizer = Model(), Tokenizer()
        cases = [
            (TEXT, VERBS, [(0, 'ظاهر'), (4, 'متصل')]),
            ('كُتِبَ الدرسُ، وقيل إن الامتحان سهل.', [
                {'الفعل': 'كُتِبَ', 'الإعراب': 'فعل ماض مبني للمجهول', 'الفاعل': 'الدرس', 'نوع_الفاعل': 'نائب فاعل'},
                {'الفعل': 'قيل', 'الإعراب': 'فعل ماض مبني للمجهول', 'الفاعل': 'ضمير مستتر تقديره هو', 'نوع_الفاعل': 'ضمير مستتر'},
            ], [(0, 'نائب فاعل'), (2, 'مستتر')]),
        ]
        with patch.dict(sys.modules, {'torch': fake_torch}), patch.object(app, 'analyzer', service):
            for text, verbs, expected in cases:
                service.tokenizer.output = json.dumps({'الأفعال': verbs}, ensure_ascii=False)
                response = self.client.post('/api/analyze', json={'text': text})
                self.assertEqual(response.status_code, 200)
                for index, status in expected:
                    self.assertEqual(response.json[index]['subject_status'], status)
                self.assertEqual(service.tokenizer.messages, [
                    {'role': 'system', 'content': SYSTEM_PROMPT},
                    {'role': 'user', 'content': USER_PROMPT.format(sentence=text)},
                ])

    def test_invalid_and_unavailable(self):
        self.assertEqual(self.client.post('/api/analyze', json=[]).status_code, 400)
        self.assertEqual(self.client.post('/api/analyze', json={'text': ' '}).status_code, 400)
        self.assertEqual(self.client.post('/api/analyze', json={'text': 'x' * 20001}).status_code, 413)
        with patch.object(app.analyzer, 'model', None):
            self.assertEqual(self.client.post('/api/analyze', json={'text': TEXT}).status_code, 503)

    def test_bad_output(self):
        with patch.object(app.analyzer, 'model', object()), patch.object(app.analyzer, 'analyze', side_effect=ModelOutputError('خطأ')):
            self.assertEqual(self.client.post('/api/analyze', json={'text': TEXT}).status_code, 502)

    def test_docx(self):
        data = io.BytesIO()
        with zipfile.ZipFile(data, 'w') as z:
            z.writestr('word/document.xml', '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:p><w:r><w:t>نص عربي</w:t></w:r></w:p></w:document>')
        data.seek(0)
        result = self.client.post('/api/extract', data={'file': (data, 'test.docx')})
        self.assertEqual(result.json, {'text': 'نص عربي'})
        self.assertEqual(self.client.post('/api/extract', data={'file': (io.BytesIO(b'bad'), 'x.docx')}).status_code, 400)


if __name__ == '__main__':
    unittest.main()
