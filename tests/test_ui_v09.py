import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PyQt6.QtWidgets import QApplication,QPushButton
from PyQt6.QtGui import QImage,QColor
from db_manager import DBManager
from qwen_vl import QwenVL
from ui_main import MainWindow,ChatPanel,apply_theme,load_app_icon
from settings import SettingsDialog,load_settings,save_settings
from recorder import CaptureBackend
from appearance import design_values
from config import DEFAULT_FPS
from main import parse_args
from i18n import tr

app=QApplication.instance() or QApplication([])
apply_theme(app)

def spin(seconds=.05):
    stop=time.monotonic()+seconds
    while time.monotonic()<stop:app.processEvents();time.sleep(.005)

def until(fn,seconds=5):
    stop=time.monotonic()+seconds
    while time.monotonic()<stop and not fn():spin()
    if not fn():raise AssertionError('Timeout')

class FakeCapture(CaptureBackend):
    def grab(self):
        self.geometry=(0,0,320,180)
        image=QImage(320,180,QImage.Format.Format_RGB888);image.fill(QColor('#142857'));return image

class UITests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory();self.addCleanup(self.folder.cleanup)
        self.db=DBManager(self.folder.name);self.addCleanup(self.db.close_thread_connection)
        self.window=MainWindow(self.db,QwenVL(autodetect=False));self.window.show();spin()
        self.addCleanup(self.close_window)

    def close_window(self):
        self.window.close();until(lambda:not self.window.isVisible())

    def test_removed_dashboard_controls_and_settings_icon(self):
        w=self.window
        self.assertFalse(hasattr(w,'goal_input'))
        self.assertFalse(hasattr(w,'st_buffer'))
        self.assertFalse(hasattr(w,'fps_slider'))
        texts=[b.text() for b in w.findChildren(QPushButton) if b.isVisible()]
        self.assertNotIn('Настройки ИИ',texts)
        self.assertFalse(any('JSON' in t for t in texts))
        self.assertTrue(w.settings_button.text()=='')
        self.assertFalse(w.settings_button.icon().isNull())
        self.assertFalse(load_app_icon().isNull())
        self.assertFalse(w.windowIcon().isNull())
        self.assertFalse(w.title_bar.brand_icon.pixmap().isNull())
        self.assertIn('Add Goal',w.goal_button.text())

    def test_recording_without_goal(self):
        safe=dict(title='Synthetic editor',process='Code.exe',window_id=1,verified=True)
        with patch('recorder.backend_candidates',return_value=[FakeCapture()]),patch('recorder.foreground',return_value=safe):
            self.window.start_recording();sid=self.db.current_session
            self.assertIsNotNone(sid)
            self.assertEqual(self.db.session(sid)['goal'],'')
            self.assertEqual(self.db.session(sid)['mode'],'copilot')
            until(lambda:self.db.frame_count()>0)
            self.window.stop_recording();until(lambda:not self.window._retiring and self.window.analyzer is None)

    def test_goal_button_sets_and_removes_optional_goal(self):
        self.window.set_session_goal('Закончить тесты')
        self.assertEqual(self.window.goal_button.text(),'Edit Goal')
        self.window.set_session_goal('')
        self.assertIn('Добавить цель',self.window.goal_button.text())

    def test_short_greeting_gets_a_local_reply_instead_of_a_model_misfire(self):
        before = len(self.window.chat_panel._bubbles)
        with patch.object(self.window.live, 'submit') as submit:
            self.window._on_user_message('ку!')
        self.assertEqual(
            [bubble.text() for bubble in self.window.chat_panel._bubbles[before:]],
            ['ку!', tr(self.window.lang, 'msg_greeting_reply')],
        )
        submit.assert_not_called()

    def test_fps_is_fixed_and_settings_only_save_design_without_api(self):
        save_settings(self.folder.name,{'fps':5})
        dialog=SettingsDialog(self.window.qwen,self.folder.name,self.window)
        self.assertFalse(hasattr(dialog,'tabs'))
        self.assertFalse(hasattr(dialog,'fps'))
        self.assertEqual(DEFAULT_FPS,15)
        self.assertEqual(self.window.fps,15)
        dialog.accept()
        self.assertTrue(dialog.result())
        values=load_settings(self.folder.name)
        self.assertNotIn('fps',values)
        self.assertEqual(values['design']['glow_color'],'#EAECEF')

    def test_settings_is_an_in_window_provider_overlay(self):
        self.window.configure_qwen()
        dialog=self.window._settings_dialog
        self.assertIsNotNone(dialog)
        self.assertIs(dialog.parentWidget(),self.window)
        self.assertFalse(dialog.isWindow())
        self.assertTrue(dialog.isVisible())
        self.assertEqual(set(dialog.provider_cards),{'gemini','qwen','deepseek','claude'})
        self.assertEqual(set(dialog.provider_logo_labels),{'gemini','qwen','deepseek','claude'})
        self.assertTrue(all(not logo.pixmap().isNull() for logo in dialog.provider_logo_labels.values()))
        dialog.provider_cards['deepseek'].click()
        self.assertEqual(dialog.provider.currentData(),'deepseek')
        self.assertTrue(dialog.provider_cards['deepseek'].isChecked())

    def test_save_and_test_keeps_overlay_open_and_reports_unconfigured_provider(self):
        self.window.configure_qwen()
        dialog=self.window._settings_dialog
        dialog.provider_cards['deepseek'].click()
        requested=[]
        dialog.connection_test_requested.connect(lambda:requested.append(True))
        dialog.save_and_test()
        self.assertEqual(requested,[True])
        self.assertTrue(dialog.isVisible())
        self.assertEqual(dialog.connection_status.property('connectionState'),'error')
        self.assertIn('API key',dialog.connection_status.text())

    def test_synthetic_connection_success_sets_provider_glow_and_pulses(self):
        self.window.configure_qwen()
        dialog=self.window._settings_dialog
        self.window._settings_test_qid=77
        bubble=self.window.chat_panel.add_message('testing',False,True)
        self.window._live_pending[77]=bubble
        before=self.window.background.pulse_count
        self.window._on_live_result(77,'test','blue square',None)
        self.assertEqual(self.window._connected_provider,self.window.qwen.provider)
        self.assertEqual(dialog.connection_status.property('connectionState'),'connected')
        self.assertEqual(self.window.background._blobs[0].color,'#1D4ED8')
        self.assertEqual(self.window.background.pulse_count,before+1)
        self.assertIn('Connection verified',bubble.text())

    def test_fps_cli_override_is_removed(self):
        self.assertFalse(hasattr(parse_args([]),'fps'))
        with self.assertRaises(SystemExit):
            parse_args(['--fps','2'])

    def test_locked_ai_settings_preserve_original_private_settings(self):
        original={'provider':'qwen','profiles':{'qwen':{'api_key':'test-only-secret','url':'https://example.invalid/v1','model':'mock'}},'offline':False,'fps':5}
        save_settings(self.folder.name,original)
        dialog=SettingsDialog(self.window.qwen,self.folder.name,ai_locked=True)
        dialog.accept()
        result=load_settings(self.folder.name)
        self.assertEqual(result['profiles'],original['profiles'])
        self.assertNotIn('fps',result)
        self.assertFalse(dialog.values['ai_changed'])

    def test_watchdog_updates_instead_of_leaving_blank_or_waiting_forever(self):
        w=self.window
        bubble=w.chat_panel.add_message('pending',False,True)
        w._live_pending[55]=bubble
        w._request_clocks[('live',55)]=(time.monotonic()-3,1,bubble)
        w._refresh_requests()
        self.assertIn('timed out',bubble.text())
        self.assertFalse(w._live_pending)
        w._on_live_result(55,'chat','late answer',None)
        self.assertNotIn('late answer',bubble.text())

    def test_blank_bubble_has_actionable_error(self):
        bubble=self.window.chat_panel.add_message('',False)
        self.assertTrue(bubble.text().strip())
        ChatPanel.update_message(bubble,' ')
        self.assertIn('empty response',bubble.text())

    def test_design_config_sanitization(self):
        result=design_values({'glow_color':'red; evil','font_size':100,'corner_radius':-10})
        self.assertEqual(result['glow_color'],'#EAECEF')
        self.assertEqual(result['font_size'],18)
        self.assertEqual(result['corner_radius'],6)

if __name__=='__main__':unittest.main(verbosity=2)
