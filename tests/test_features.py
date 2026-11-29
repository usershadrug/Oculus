"""Windows-independent tests for new invariants; native Windows needs manual smoke testing."""
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PIL import Image
import numpy as np
from context_tools import PrivacyGuard, RollingBuffer, SmartSampler
from db_manager import DBManager
from insights import parse_observation, detect_patterns, rabbit_holes, all_patterns
from session_report import build_report
from qwen_vl import QwenVL, ModelUnavailable


class ContextTests(unittest.TestCase):
    def test_privacy_case_insensitive_wildcards_and_fail_closed(self):
        guard = PrivacyGuard()
        for meta in [dict(process='KeePassXC.exe'), dict(title='Мой БАНК'), dict(verified=False)]:
            self.assertTrue(guard.blocked(meta))
        self.assertFalse(guard.blocked(dict(title='Рабочий код',process='Code.exe',verified=True)))
        custom = PrivacyGuard({'privacy':{'processes':['custom.exe'], 'titles':[]}})
        self.assertTrue(custom.blocked({'process':'CUSTOM.EXE'}))

    def test_buffer_expiration_and_memory_cap(self):
        b = RollingBuffer(seconds=300, max_bytes=10, max_frames=3)
        now = time.time()
        b.append(now-301,b'old',{})
        b.append(now-1,b'123456',{'title':'test'})
        b.append(now,b'abcdef',{})
        self.assertEqual(len(b.snapshot()),1)
        self.assertEqual(b.snapshot()[0].jpeg,b'abcdef')
        b.clear()
        self.assertEqual(b.snapshot(),[])

    def test_phash_dedup_force_and_heartbeat(self):
        sampler = SmartSampler()
        rng = np.random.default_rng(1)
        image = Image.fromarray(rng.integers(0,256,(180,320,3),dtype=np.uint8))
        self.assertTrue(sampler.accept(image,now=0))
        self.assertFalse(sampler.accept(image,now=5))
        self.assertTrue(sampler.accept(image,now=6,force=True))
        self.assertTrue(sampler.accept(image,now=67))
        altered = Image.fromarray(rng.integers(0,256,(180,320,3),dtype=np.uint8))
        self.assertTrue(sampler.accept(altered,now=68))


class OfflineTests(unittest.TestCase):
    def test_offline_blocks_http_and_autodetection(self):
        with patch('urllib.request.urlopen',side_effect=AssertionError('NETWORK')), patch.object(QwenVL,'_transformers_installed',return_value=True):
            client = QwenVL(provider='gemini',api_key='fake',local_model='/cached',offline=True)
            client._generate_local = MagicMock(return_value='local')
            self.assertEqual(client.generate('test'),'local')
            with self.assertRaises(ModelUnavailable):
                client._generate_http('test',[],1)
            with self.assertRaises(ModelUnavailable):
                client._gemini_request('/models')
            client._autodetect_ollama()

    def test_local_loader_requires_cached_files(self):
        processor, model = MagicMock(), MagicMock()
        transformer = types.SimpleNamespace(AutoProcessor=processor, AutoModelForImageTextToText=model)
        with patch.dict(sys.modules,{'transformers':transformer,'torch':types.ModuleType('torch')}):
            with patch.object(QwenVL,'_transformers_installed',return_value=True):
                client=QwenVL(local_model='/missing-or-cached',offline=True,autodetect=False)
                client._load_local()
        self.assertTrue(processor.from_pretrained.call_args.kwargs['local_files_only'])
        self.assertTrue(model.from_pretrained.call_args.kwargs['local_files_only'])


class AnalyticsTests(unittest.TestCase):
    def test_observation_validation(self):
        r=parse_observation('{"category":"invented","confidence":2,"artifact_verified":"true"}')
        self.assertEqual(r['category'],'unknown')
        self.assertEqual(r['confidence'],1.)
        self.assertFalse(r['artifact_verified'])
        for bad in ['no JSON','[]']:
            with self.assertRaises((ValueError,TypeError)):
                parse_observation(bad)

    def rows(self):
        return [dict(timestamp=i*60,window='IDE' if i%2 else 'Browser', confidence=.9,
                     category='research',error_signature='ModuleNotFoundError',progress='') for i in range(20)]

    def test_stuck_requires_duration_switches_and_no_progress(self):
        self.assertIn('stuck',[r['kind'] for r in detect_patterns(self.rows())])
        short=self.rows()[:5]
        self.assertEqual(detect_patterns(short),[])
        rows=self.rows()
        rows[-1]['progress']='Тесты прошли'
        self.assertEqual(detect_patterns(rows),[])

    def test_resolved_early_stuck_remains_in_report(self):
        rows=self.rows()
        rows += [dict(timestamp=2400,window='IDE',confidence=.9,category='focus',progress='Solved')]
        self.assertFalse(detect_patterns(rows))
        self.assertIn('stuck',[p['kind'] for p in all_patterns(rows)])

    def test_routine_six_cycles_not_five(self):
        def rows(n):
            return [dict(timestamp=i,action_signature=('copy','rename')[i%2],confidence=.9) for i in range(n)]
        self.assertFalse(detect_patterns(rows(10)))
        self.assertIn('automation',[p['kind'] for p in detect_patterns(rows(12))])

    def test_reading_is_not_fake_productivity(self):
        rows=[dict(timestamp=i*60,confidence=.9,category='research',action_signature='reading') for i in range(16)]
        self.assertEqual(detect_patterns(rows),[])
        for row in rows:
            row.update(category='off_task',action_signature='aimless_scroll')
        self.assertIn('focus',[p['kind'] for p in detect_patterns(rows)])

    def test_related_workflows_and_rabbit_holes(self):
        rows=[dict(timestamp=i*60,category=category,confidence=.9,description=category)
              for i,category in enumerate(['focus','research','off_task','focus'])]
        self.assertEqual(len(rabbit_holes(rows)),1)
        self.assertEqual([r['category'] for r in rabbit_holes(rows)[0]],['focus','research','off_task'])

    def test_report_omits_failed_commands_and_keeps_formulas(self):
        session=dict(goal='Тест',started=time.time(),mode='zen')
        rows=[dict(timestamp=time.time(),artifact='DELETE BAD',artifact_verified=False,confidence=.9),
              dict(timestamp=time.time(),artifact='x = y + 1',artifact_kind='formula',confidence=.9,file_line='main.py:42')]
        report,restorer=build_report(session,rows)
        self.assertNotIn('DELETE BAD',report)
        self.assertIn('x = y + 1',report)
        self.assertEqual(restorer['file_line'],'main.py:42')


class DatabaseTests(unittest.TestCase):
    def test_migration_sessions_metadata_and_restorer(self):
        import sqlite3
        from db_manager import SCHEMA
        with tempfile.TemporaryDirectory() as folder:
            # Actual legacy schema first, then migrate twice to check idempotence.
            conn=sqlite3.connect(str(Path(folder)/'agent_memory.db'))
            conn.executescript(SCHEMA)
            conn.close()
            db=DBManager(folder)
            sid=db.start_session({'goal':'Проверка','success_criteria':['Готово']},'zen')
            db.add_frame(time.time(),'frames/test.jpg',1,2,'редактор',False,process_name='Code.exe',session_id=sid)
            frame=db.session_frames(sid)[0]
            self.assertEqual(frame['process_name'],'Code.exe')
            db.save_observation(sid,frame['timestamp'],{'category':'focus'})
            self.assertEqual(len(db.observations(sid)),1)
            db.end_session(sid)
            db.save_report(sid,'# Отчёт',{'file_line':'тест.py:3'})
            self.assertEqual(db.latest_restorer()['restorer']['file_line'],'тест.py:3')
            self.assertTrue((Path(folder)/'reports'/f'session-{sid}.md').exists())
            db.close_thread_connection()
            again=DBManager(folder)
            self.assertEqual(again.frame_count(),1)
            again.close_thread_connection()

if __name__=='__main__':
    unittest.main(verbosity=2)
