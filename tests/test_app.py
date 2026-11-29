"""Regression tests. Run on a disposable X server; never on your working desktop.
QT_QPA_PLATFORM=offscreen python tests/test_app.py (mock capture)
AGENT_TEST_X11=1 DISPLAY=:99 python tests/test_app.py (real mss capture + input)
"""
import sys
import os
import json
import tempfile
import time
import threading
import unittest
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PyQt6.QtWidgets import QApplication, QMessageBox, QPushButton
from PyQt6.QtGui import QImage, QColor
from db_manager import DBManager
from qwen_vl import QwenVL
from ui_main import MainWindow, apply_theme
from live_assistant import validate_plan, CommandRunner, LiveAssistant
from settings import save_settings, load_settings, SettingsDialog
from providers import profiles_from_settings
from recorder import CaptureBackend

app = QApplication.instance() or QApplication([])
apply_theme(app)
requests_seen = []
request_headers = []

class MockAPI(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass
    def do_GET(self):
        payload=json.dumps({'models':[{'name':'models/gemini-2.5-flash-lite','supportedGenerationMethods':['generateContent']},
                                     {'name':'models/gemini-tts','supportedGenerationMethods':['generateContent']}]}).encode()
        self.send_response(200)
        self.send_header('Content-Length',str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        requests_seen.append(body)
        request_headers.append(dict(self.headers))
        anthropic = self.path.endswith('/messages')
        gemini = 'contents' in body
        if gemini:
            prompt = body['contents'][0]['parts'][0]['text']
        elif anthropic:
            prompt = next(part['text'] for part in body['messages'][0]['content'] if part['type'] == 'text')
        else:
            prompt = body['messages'][0]['content'][0]['text']
        if 'error_signature' in prompt and 'action_signature' in prompt:
            reply = json.dumps({'description':'Пользователь работает в редакторе.', 'category':'focus',
                'confidence':.9, 'task_link':'Связано с тестовой целью', 'progress':'Тестовое изменение',
                'inefficient_action':'Выбор команды меню', 'shortcut':'Ctrl+S — сохранить в тестовом редакторе'})
        elif 'Предложи ОДНО' in prompt:
            reply = json.dumps({'reason':'Тест: вывести приветствие', 'steps':[{'action':'command','command':("Write-Output 'hello-agent'" if os.name == 'nt' else "printf 'hello-agent'")}]})
        elif '240 символов' in prompt:
            reply = 'Проверьте путь к проекту перед запуском.'
        elif 'одним предложением' in prompt:
            reply = 'Пользователь работает в редакторе.'
        else:
            reply = 'Подключение работает. На изображении синий квадрат.'
        if gemini:
            response = {'candidates':[{'content':{'parts':[{'text':reply}]}, 'finishReason':'STOP'}]}
        elif anthropic:
            response = {'content':[{'type':'text','text':reply}], 'stop_reason':'end_turn'}
        else:
            response = {'choices':[{'message':{'content':reply}}]}
        payload = json.dumps(response).encode()
        self.send_response(200)
        self.send_header('Content-Type','application/json')
        self.send_header('Content-Length', str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

class FakeCapture(CaptureBackend):
    name = 'test-screen'
    def grab(self):
        self.geometry=(0,0,1280,720)
        image = QImage(1280,720,QImage.Format.Format_RGB888)
        image.fill(QColor('#234263'))
        return image


def spin(seconds=.2):
    deadline=time.monotonic()+seconds
    while time.monotonic()<deadline:
        app.processEvents()
        time.sleep(.01)


def until(predicate, timeout=8):
    deadline=time.monotonic()+timeout
    while not predicate() and time.monotonic()<deadline:
        spin(.03)
    if not predicate():
        raise AssertionError('Timed out waiting for condition')


class AppTests(unittest.TestCase):
    def setUp(self):
        if not os.environ.get('AGENT_TEST_X11'):
            meta=patch('recorder.foreground',return_value=dict(title='Synthetic editor',process='Code.exe',window_id=1,verified=True))
            meta.start()
            self.addCleanup(meta.stop)

    @classmethod
    def setUpClass(cls):
        cls.server=ThreadingHTTPServer(('127.0.0.1',0),MockAPI)
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True)
        cls.thread.start()
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def make_qwen(self):
        return QwenVL(url=f'http://127.0.0.1:{self.server.server_port}/v1',model='mock-qwen-vl',api_key='test-only',autodetect=False)

    def test_plan_validation(self):
        with self.assertRaises(ValueError):
            validate_plan('{"reason":"x","steps":[{"action":"command","command":"ls"}]}',(0,0,100,100))
        with self.assertRaises(ValueError):
            validate_plan('{"reason":"x","steps":[{"action":"click","x":100,"y":0}]}',(0,0,100,100))
        with self.assertRaises(ValueError):
            validate_plan('{"reason":"x","steps":[{"action":"hotkey","keys":["not-a-key"]}]}',(0,0,100,100))
        result=validate_plan('{"reason":"x","steps":[{"action":"click","x":10,"y":20}]}',(-100,50,100,100))
        self.assertEqual(result['steps'][0]['x'],-90)
        self.assertEqual(result['steps'][0]['y'],70)

    def test_slow_capture_stop_keeps_worker_alive(self):
        class SlowCapture(FakeCapture):
            def grab(self):
                time.sleep(.8)
                return super().grab()
        with tempfile.TemporaryDirectory() as folder:
            db=DBManager(folder)
            w=MainWindow(db,QwenVL(autodetect=False))
            w.set_session_goal("Тест записи")
            w.show()
            with patch('recorder.backend_candidates',return_value=[SlowCapture()]):
                w.start_recording()
                spin(.1)
                before=time.monotonic()
                w.btn_stop.click()
                self.assertLess(time.monotonic()-before,.2)
                self.assertTrue(w._retiring)
                self.assertFalse(w.btn_start.isEnabled())
                until(lambda:not w._retiring)
                self.assertTrue(w.btn_start.isEnabled())
                self.assertIsNone(w.video._image)
            w.close()
            until(lambda:not w.isVisible())
            db.close_thread_connection()

    def test_settings_permissions(self):
        with tempfile.TemporaryDirectory() as folder:
            save_settings(folder, {'url':'http://localhost/v1','api_key':'test-only'})
            if os.name != 'nt':
                self.assertEqual((Path(folder)/'settings.json').stat().st_mode & 0o777,0o600)
            save_settings(folder, {'url':'http://localhost/v1'})
            self.assertNotIn('api_key',load_settings(folder))

    def test_command_and_abort(self):
        with tempfile.TemporaryDirectory() as folder:
            output=[]
            worker=CommandRunner(("Write-Output 'hello-agent'" if os.name == 'nt' else "printf 'hello-agent'"),folder)
            worker.completed.connect(output.append)
            worker.start()
            until(lambda:not worker.isRunning())
            spin()
            self.assertIn('hello-agent',output[0])
            worker2=CommandRunner('Start-Sleep -Seconds 60' if os.name == 'nt' else 'sleep 60',folder)
            worker2.start()
            spin(.2)
            worker2.abort()
            until(lambda:not worker2.isRunning(),3)

    @unittest.skipUnless(os.environ.get('AGENT_TEST_X11'), 'needs disposable X server')
    def test_real_x11_input(self):
        from player import TaskPlayer, _stub_mouseinfo
        _stub_mouseinfo()
        import pyautogui
        target=QPushButton('Disposable test target')
        target.setGeometry(100,100,240,80)
        clicked=[]
        target.clicked.connect(lambda:clicked.append(True))
        target.show()
        spin(.2)
        pyautogui.moveTo(400,400)
        worker=TaskPlayer({'name':'test click','steps':[{'action':'click','x':180,'y':140}]})
        worker.start()
        until(lambda:not worker.isRunning())
        spin(.1)
        self.assertTrue(clicked)
        target.close()

    def test_vision_http(self):
        live=LiveAssistant(self.make_qwen())
        output=[]
        live.result.connect(lambda *args:output.append(args))
        live.start()
        live.submit('test')
        until(lambda:bool(output))
        self.assertEqual(output[0][1],'test')
        body=requests_seen[-1]
        if 'contents' in body:
            self.assertTrue(any('inlineData' in part for part in body['contents'][0]['parts']))
            self.assertTrue(any(k.lower()=='x-goog-api-key' and v=='test-only' for k,v in request_headers[-1].items()))
        else:
            self.assertTrue(any(c['type']=='image_url' for c in body['messages'][0]['content']))
        live.shutdown()
        until(lambda:not live.isRunning())

    def test_ui_auto_stop_restart_plan(self):
        with tempfile.TemporaryDirectory() as folder:
            db=DBManager(folder)
            # Completed historical segment for automatic-analysis test.
            image_path,relative=db.new_image_path(time.time()-65)
            from PIL import Image
            Image.new('RGB',(120,80),'blue').save(image_path)
            db.add_frame(time.time()-65,relative,1,1,'Test Editor',False)
            qwen=self.make_qwen()
            capture_patch=patch('recorder.backend_candidates',return_value=[FakeCapture()])
            if not os.environ.get('AGENT_TEST_X11'):
                capture_patch.start()
            with patch('ui_main.ask_permission',return_value=QMessageBox.StandardButton.Yes):
                w=MainWindow(db,qwen,source='mss')
                w.set_session_goal('Проверить рабочий процесс')
                w.mouse.idle = lambda: 12.0
                w.show()
                spin()
                w.btn_start.click()
                # Attach historical fixture to this explicit session, never mix other sessions.
                with db.connection() as conn:
                    conn.execute('UPDATE sessions SET started=? WHERE id=?', (time.time()-120, db.current_session))
                    conn.execute('UPDATE frames SET session_id=? WHERE session_id IS NULL', (db.current_session,))
                w.auto_timer.setInterval(300)
                w.hint_timer.setInterval(200)
                w._next_hint=0
                w.showMinimized()
                until(lambda:db.summaries_count()>0)
                until(lambda:any('Hint' in b.text() for b in w.chat_panel._bubbles))
                until(lambda:w._hint_pending is False)
                w.showNormal()
                spin(.1)
                w._on_user_message('Что на экране?')
                until(lambda:not w._live_pending and not w._snapshot_pending)
                w.plan_mode.setChecked(True)
                w.allow_terminal.setChecked(True)
                w._on_user_message('Выведи hello-agent')
                until(lambda:any('hello-agent' in b.text() and 'Код выхода' in b.text() for b in w.chat_panel._bubbles))
                until(lambda:w._command is None)
                # Exercise real clicked(bool) signal — formerly crashed setText(bool).
                w.btn_stop.click()
                until(lambda:not w._retiring)
                w.showNormal()
                self.assertTrue(w.isVisible())
                self.assertIsNone(w.capture)
                self.assertFalse(w.auto_timer.isActive())
                self.assertTrue(w.btn_start.isEnabled())
                w.btn_start.click()
                until(lambda:w.store.frame() is not None)
                w.stop_recording(False)
                until(lambda:not w._retiring)
                self.assertEqual(w.status_text,'Stopped')
                w.grab().save(str(Path(folder)/'agent-ui-tested.png'))
                w.close()
                until(lambda:not w.isVisible())
            if not os.environ.get('AGENT_TEST_X11'):
                capture_patch.stop()
            db.close_thread_connection()

class GeminiTests(AppTests):
    def make_qwen(self):
        return QwenVL(provider='gemini', url=f'http://127.0.0.1:{self.server.server_port}/v1beta', model='auto', api_key='test-only', autodetect=False)

    def test_separate_profiles_and_gemini_key_only(self):
        with tempfile.TemporaryDirectory() as folder:
            client=QwenVL(url='https://example.com/v1',model='qwen-vl-plus',api_key='qwen-test-key',autodetect=False)
            dialog=SettingsDialog(client,folder)
            dialog.show()
            dialog.provider.setCurrentIndex(dialog.provider.findData('gemini'))
            self.assertEqual(dialog.key.text(),'')
            self.assertFalse(dialog.url.isVisible())
            self.assertEqual(dialog.model.text(),'auto')
            dialog.key.setText('gemini-test-key')
            dialog.persist.setChecked(True)
            dialog.provider.setCurrentIndex(dialog.provider.findData('qwen'))
            self.assertEqual(dialog.key.text(),'qwen-test-key')
            dialog.provider.setCurrentIndex(dialog.provider.findData('gemini'))
            self.assertEqual(dialog.key.text(),'gemini-test-key')
            dialog.accept()
            self.assertEqual(dialog.values['provider'],'gemini')
            disk=load_settings(folder)
            self.assertEqual(disk['profiles']['gemini']['api_key'],'gemini-test-key')
            self.assertNotIn('api_key',disk['profiles']['qwen'])
            self.assertEqual(profiles_from_settings({'api_key':'legacy','url':'https://example.com/v1'})['qwen']['api_key'],'legacy')

    def test_gemini_blocked_empty_and_truncated(self):
        client=self.make_qwen()
        client.model='gemini-2.5-flash-lite'
        for response in ({'promptFeedback':{'blockReason':'SAFETY'}},
                         {'candidates':[{'finishReason':'MAX_TOKENS','content':{'parts':[{'text':'partial'}]}}]},
                         {'candidates':[{'finishReason':'STOP','content':{'parts':[]}}]}):
            with patch.object(client,'_gemini_request',return_value=response):
                with self.assertRaises(RuntimeError):
                    client.generate('test')


class AdditionalProviderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server=ThreadingHTTPServer(('127.0.0.1',0),MockAPI)
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def test_deepseek_uses_openai_compatible_vision_api(self):
        client = QwenVL(provider='deepseek',
                        url=f'http://127.0.0.1:{self.server.server_port}/v1',
                        model='deepseek-flash', api_key='deepseek-test', autodetect=False)
        answer = client.generate('Describe the image', [b'test-jpeg'], max_tokens=80)
        self.assertIn('Подключение работает', answer)
        body = requests_seen[-1]
        self.assertEqual(body['model'], 'deepseek-flash')
        self.assertTrue(any(part.get('type') == 'image_url' for part in body['messages'][0]['content']))
        self.assertEqual(request_headers[-1].get('Authorization'), 'Bearer deepseek-test')
        self.assertTrue(client.available)

    def test_claude_uses_anthropic_messages_api_and_image_blocks(self):
        client = QwenVL(provider='claude',
                        url=f'http://127.0.0.1:{self.server.server_port}',
                        model='claude-test', api_key='claude-test-key', autodetect=False)
        answer = client.generate('Describe the image', [b'test-jpeg'], max_tokens=80)
        self.assertIn('Подключение работает', answer)
        body = requests_seen[-1]
        self.assertEqual(body['model'], 'claude-test')
        self.assertTrue(any(part.get('type') == 'image' and part['source']['type'] == 'base64'
                            for part in body['messages'][0]['content']))
        headers = {name.lower(): value for name, value in request_headers[-1].items()}
        self.assertEqual(headers.get('x-api-key'), 'claude-test-key')
        self.assertEqual(headers.get('anthropic-version'), '2023-06-01')
        self.assertTrue(request_headers[-1].get('Host').startswith('127.0.0.1:'))
        self.assertTrue(client.available)

    def test_cloud_provider_requires_api_key(self):
        self.assertFalse(QwenVL(provider='deepseek', api_key='', autodetect=False).available)
        self.assertFalse(QwenVL(provider='claude', api_key='', autodetect=False).available)

    def test_settings_exposes_all_provider_profiles(self):
        with tempfile.TemporaryDirectory() as folder:
            client = QwenVL(autodetect=False)
            dialog = SettingsDialog(client, folder)
            expected = {
                'gemini': ('auto', 'https://generativelanguage.googleapis.com/v1beta'),
                'qwen': ('qwen-vl-plus', 'https://dashscope-intl.aliyuncs.com/compatible-mode/v1'),
                'deepseek': ('deepseek-chat', 'https://api.deepseek.com'),
                'claude': ('claude-sonnet-4-5', 'https://api.anthropic.com'),
            }
            self.assertEqual({dialog.provider.itemData(i) for i in range(dialog.provider.count())},
                             set(expected))
            for provider, (model, url) in expected.items():
                dialog.provider.setCurrentIndex(dialog.provider.findData(provider))
                self.assertEqual(dialog.model.text(), model)
                if provider != 'gemini':
                    self.assertEqual(dialog.url.text(), url)
            dialog.close()

if __name__=='__main__':
    unittest.main(verbosity=2)
