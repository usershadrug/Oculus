"""Regression cases for the empty-answer/long-thinking bug. No external API."""
import io
import json
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from model_response import final_text, openai_answer, EmptyModelResponse
from qwen_vl import QwenVL, ModelUnavailable


def completion(content=None,reason='stop',**extra):
    return {'choices':[{'message':dict(content=content,**extra),'finish_reason':reason}]}

class ResponseTests(unittest.TestCase):
    def test_plain_answer(self):
        self.assertEqual(openai_answer(completion(' Решение ')),'Решение')

    def test_empty_whitespace_and_missing_choices_are_errors(self):
        for data in [completion(''),completion('  '),completion(None),{}, {'choices':[]}]:
            with self.subTest(data=data):
                with self.assertRaises(EmptyModelResponse):openai_answer(data)

    def test_reasoning_only_is_not_an_answer(self):
        with self.assertRaisesRegex(EmptyModelResponse,'размышления'):
            openai_answer(completion(None,'length',reasoning_content='Internal chain'))

    def test_content_blocks(self):
        content=[{'type':'reasoning','text':'hidden'},{'type':'text','text':'Шаг 1'},
                 {'type':'output_text','text':{'value':'Шаг 2'}}]
        self.assertEqual(openai_answer(completion(content)),'Шаг 1\nШаг 2')

    def test_think_tags_are_removed(self):
        self.assertEqual(final_text('<think>secret reasoning</think>Решение'),'Решение')
        for text in ['<think>only reasoning</think>','<think>unfinished reasoning']:
            with self.assertRaises(EmptyModelResponse):final_text(text)

    def test_xml_tags_in_code_are_not_removed(self):
        text='```python\nprint("<think>example</think>")\n```'
        self.assertEqual(final_text(text),text)

    def test_local_inference_never_bypasses_busy_model(self):
        with patch.object(QwenVL,'_transformers_installed',return_value=True):
            client=QwenVL(local_model='/cached',offline=True,autodetect=False)
        client.local_timeout=1
        client._lock.acquire()
        try:
            with patch.object(client,'_generate_local') as inference:
                with self.assertRaises(ModelUnavailable):client.generate('q',priority=True)
                inference.assert_not_called()
        finally:client._lock.release()

    def test_fenced_one_line_and_multiline_code_are_preserved(self):
        for text in ['```{"result":1}```','```python\nprint(1)\n```']:
            self.assertEqual(openai_answer(completion(text)),text)

    def test_length_partial_answer_is_marked(self):
        self.assertIn('обрезан',openai_answer(completion('Частичный ответ','length')))

    def test_refusals_and_provider_error_are_not_echoed(self):
        for data in [completion('',refusal='SECRET'),{'error':{'code':429,'message':'SECRET prompt and key'}}]:
            with self.assertRaises(EmptyModelResponse) as error:openai_answer(data)
            self.assertNotIn('SECRET',str(error.exception))

    def test_generate_never_returns_blank_even_for_mock_backend(self):
        client=QwenVL(url='https://example.invalid/v1',autodetect=False)
        with patch.object(client,'_generate_http',return_value=' '):
            with self.assertRaises(ModelUnavailable):client.generate('q')
        self.assertFalse(client._lock.locked())

    def test_busy_tracks_priority_request_even_without_main_lock(self):
        client=QwenVL(url='https://example.invalid/v1',autodetect=False)
        def backend(*args):
            self.assertTrue(client.busy)
            self.assertEqual(client._active_requests,1)
            return 'OK'
        with patch.object(client,'_generate_http',side_effect=backend):
            self.assertEqual(client.generate('q',priority=True),'OK')
        self.assertFalse(client.busy)

    def test_http_content_blocks_and_empty_response(self):
        client=QwenVL(url='https://example.invalid/v1',autodetect=False)
        def response(data):
            return io.BytesIO(json.dumps(data).encode())
        with patch('urllib.request.urlopen',return_value=response(completion([{'type':'text','text':'OK'}]))):
            self.assertEqual(client.generate('q'),'OK')
        with patch('urllib.request.urlopen',return_value=io.BytesIO(b'')):
            with self.assertRaisesRegex(ModelUnavailable,'пустое тело'):client.generate('q')

    def test_openrouter_does_not_silently_use_fallback_models(self):
        client=QwenVL(url='https://openrouter.ai/api/v1',model='openrouter/free',autodetect=False)
        seen=[]
        def api(request):
            seen.append(json.loads(request.data)); return completion('OK')
        with patch.object(client,'_json_request',side_effect=api):client.generate('q')
        self.assertEqual(seen[0]['model'],'openrouter/free')
        self.assertNotIn('models',seen[0])
        self.assertEqual(seen[0]['reasoning']['effort'],'none')

    def test_overall_deadline_with_slow_chunks(self):
        client=QwenVL(url='https://example.invalid/v1',autodetect=False)
        class SlowResponse(io.BytesIO):
            def read1(self,size=-1):
                time.sleep(.025); return b' '
        client._request_state.deadline=time.monotonic()+.06
        with patch('urllib.request.urlopen',return_value=SlowResponse()):
            before=time.monotonic()
            with self.assertRaises(ModelUnavailable):client._json_request(object())
            self.assertLess(time.monotonic()-before,.3)

    def test_cancelled_request_is_not_sent(self):
        client=QwenVL(url='https://example.invalid/v1',autodetect=False)
        cancel=threading.Event(); cancel.set()
        with patch('urllib.request.urlopen') as network:
            with self.assertRaisesRegex(ModelUnavailable,'отменён'):client.generate('q',cancel=cancel)
            network.assert_not_called()

    def test_explicit_cloud_question_does_not_wait_for_background_lock(self):
        client=QwenVL(url='https://example.invalid/v1',autodetect=False)
        client._lock.acquire()
        try:
            with patch.object(client,'_generate_http',return_value='OK'):
                before=time.monotonic()
                self.assertEqual(client.generate('q',priority=True),'OK')
                self.assertEqual(client._active_requests,0)
                self.assertLess(time.monotonic()-before,.4)
                self.assertTrue(client._lock.locked())  # did not release someone else's lock
        finally:client._lock.release()

if __name__=='__main__':unittest.main(verbosity=2)
