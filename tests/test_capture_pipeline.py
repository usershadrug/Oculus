"""End-to-end safe mocks: no desktop capture, no external API."""
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PyQt6.QtWidgets import QApplication, QMessageBox
from PyQt6.QtGui import QImage, QColor
from recorder import ScreenCaptureWorker, FrameStore, CaptureBackend
from db_manager import DBManager
from qwen_vl import QwenVL
from ui_main import MainWindow, apply_theme
from player import SessionViewer

app = QApplication.instance() or QApplication([])
apply_theme(app)

def spin(seconds=.1):
    until=time.monotonic()+seconds
    while time.monotonic()<until:
        app.processEvents()
        time.sleep(.005)

def wait_for(predicate,timeout=6):
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline and not predicate():
        spin(.03)
    if not predicate():
        raise AssertionError('Timed out')

class FakeCapture(CaptureBackend):
    name='synthetic'
    calls=0
    def grab(self):
        self.calls += 1
        self.geometry=(0,0,320,180)
        image=QImage(320,180,QImage.Format.Format_RGB888)
        image.fill(QColor('#226699'))
        return image

SAFE=dict(title='Editor',process='Code.exe',window_id=1,verified=True)
BLOCKED=dict(title='Passwords',process='KeePassXC.exe',window_id=2,verified=True)

class PipelineTests(unittest.TestCase):
    def test_denied_frame_is_never_published(self):
        store=FrameStore()
        capture=ScreenCaptureWorker(store,fps=10)
        fake=FakeCapture()
        with patch('recorder.backend_candidates',return_value=[fake]), patch('recorder.foreground',return_value=BLOCKED):
            capture.start()
            spin(.35)
            self.assertIsNone(store.frame())
            self.assertEqual(store.rolling.snapshot(),[])
            # Backend's one probe image was discarded; no further captures in private window.
            self.assertEqual(fake.calls,1)
            capture.request_stop()
            wait_for(lambda:not capture.isRunning())

    def test_switch_during_capture_is_discarded(self):
        store=FrameStore()
        capture=ScreenCaptureWorker(store,fps=10)
        calls=iter([SAFE,BLOCKED]+[BLOCKED]*100)
        with patch('recorder.backend_candidates',return_value=[FakeCapture()]), patch('recorder.foreground',side_effect=lambda:next(calls)):
            capture.start()
            spin(.3)
            self.assertIsNone(store.frame())
            capture.request_stop()
            wait_for(lambda:not capture.isRunning())

    def test_stop_saves_report_and_viewer_seeks(self):
        with tempfile.TemporaryDirectory() as folder:
            db=DBManager(folder)
            window=MainWindow(db,QwenVL(autodetect=False))
            window.set_session_goal('Проверить сборку')
            window.show()
            with patch('recorder.backend_candidates',return_value=[FakeCapture()]), patch('recorder.foreground',return_value=SAFE):
                window.start_recording()
                sid=db.current_session
                wait_for(lambda:db.frame_count()>0)
                self.assertTrue(window.store.rolling.snapshot())
                window.stop_recording()
                wait_for(lambda:not window._retiring and window.analyzer is None)
                self.assertIsNotNone(db.session(sid)['report'])
                self.assertIsNotNone(db.latest_restorer())
                viewer=SessionViewer(db)
                viewer.seek(time.time())
                self.assertTrue(viewer.frames)
                self.assertTrue(viewer.comment.text())
                viewer.close()
            window.close()
            wait_for(lambda:not window.isVisible())
            db.close_thread_connection()

    def test_emergency_stop_never_starts_final_api_requests(self):
        with tempfile.TemporaryDirectory() as folder:
            db=DBManager(folder)
            model=QwenVL(url='https://example.invalid/v1',model='mock',autodetect=False)
            model.generate=MagicMock(side_effect=AssertionError('Unexpected API request'))
            window=MainWindow(db,model)
            window.set_session_goal('Проверить аварийный Stop')
            window.show()
            with patch('recorder.backend_candidates',return_value=[FakeCapture()]), patch('recorder.foreground',return_value=SAFE), patch('ui_main.ask_permission',return_value=QMessageBox.StandardButton.Yes):
                window.start_recording()
                sid=db.current_session
                wait_for(lambda:db.frame_count()>0)
                window.emergency_stop()
                wait_for(lambda:not window._retiring and window.analyzer is None)
                self.assertTrue(db.session(sid)['report'])
                model.generate.assert_not_called()
            window.close()
            wait_for(lambda:not window.isVisible())
            db.close_thread_connection()

    def test_notifications_wait_until_input_pause(self):
        with tempfile.TemporaryDirectory() as folder:
            db=DBManager(folder)
            window=MainWindow(db,QwenVL(autodetect=False))
            window.show()
            window.capture=object()  # Sentinel: no actual recorder/input.
            window._deferred_hints=['synthetic advice']
            window.mouse.idle=lambda:0.
            before=len(window.chat_panel._bubbles)
            window._automatic_hint()
            self.assertEqual(len(window.chat_panel._bubbles),before)
            self.assertTrue(window._deferred_hints)
            window.mouse.idle=lambda:12.
            window._automatic_hint()
            self.assertFalse(window._deferred_hints)
            self.assertEqual(len(window.chat_panel._bubbles),before+1)
            window.capture=None
            window.close()
            wait_for(lambda:not window.isVisible())
            db.close_thread_connection()

    def test_zen_has_no_background_analysis_or_hints(self):
        with tempfile.TemporaryDirectory() as folder:
            db=DBManager(folder)
            window=MainWindow(db,QwenVL(autodetect=False))
            window.mode='zen'
            window.show()
            window._automatic_analysis()
            window._deferred_hints=['should not show']
            window._automatic_hint()
            self.assertIsNone(window.analyzer)
            self.assertEqual(window._deferred_hints,[])
            window.close()
            wait_for(lambda:not window.isVisible())
            db.close_thread_connection()

if __name__=='__main__':
    unittest.main(verbosity=2)
