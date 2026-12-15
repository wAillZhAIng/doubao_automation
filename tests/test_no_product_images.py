import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import dashboard
from doubao_automation.orchestrator import Pipeline
from doubao_automation.state import JsonStore


class NoProductImagesTests(unittest.TestCase):
    def test_stage_plan_allows_missing_product_images(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = JsonStore(
                Path(tmp) / 'pipeline_state.json',
                initial={
                    'products': [],
                    'sources': [{'record_id': 'r1', 'keyword': '起号视频', 'videos': ['ref.mp4']}],
                    'scripts': [{
                        'id': 's0_1',
                        'source_index': 0,
                        'keyword': '起号视频',
                        'text': '0-5s 开场特写，口播：大家好，今天分享一个实用技巧。',
                    }],
                    'tasks': [],
                },
            )
            p = Pipeline.__new__(Pipeline)
            p.cfg = {'video': {'target_segment_seconds': 13}}
            p.store = store
            p._run_lock = lambda: nullcontext()
            p._stage_plan_locked(force=False)
            snap = store.snapshot()
            self.assertEqual(len(snap['tasks']), 1)
            self.assertEqual(snap['tasks'][0]['product_images'], [])
            self.assertEqual(p._task_images(snap['tasks'][0]), [])

    def test_dashboard_run_allows_source_with_reference_video_without_product_images(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = JsonStore(
                root / 'pipeline_state.json',
                initial={
                    'products': [],
                    'sources': [{'record_id': 'r1', 'keyword': '起号视频', 'videos': ['ref.mp4'], 'prompt_text': ''}],
                    'scripts': [],
                    'tasks': [],
                },
            )
            cfg = {'accounts': {'doubao': [{'name': 'doubao1', 'profile': 'profiles/doubao1', 'enabled': True}]}, 'video': {'model': 'mini'}}
            fake_proc = SimpleNamespace(pid=99999, poll=lambda: None, wait=lambda: 0)

            with patch.object(dashboard, 'store', return_value=store), \
                 patch.object(dashboard, 'LOGS_DIR', root / 'logs'), \
                 patch.object(dashboard, 'STATE_DIR', root / 'state'), \
                 patch.object(dashboard, 'running', return_value=False), \
                 patch.object(dashboard, 'account_windows_open', return_value=False), \
                 patch.object(dashboard, 'load_config', return_value=cfg), \
                 patch.object(dashboard, 'require_doubao_accounts', return_value=None), \
                 patch.object(dashboard.subprocess, 'Popen', return_value=fake_proc):
                client = dashboard.app.test_client()
                resp = client.post(
                    '/api/run',
                    base_url='http://127.0.0.1:8782',
                    json={},
                    headers={'Origin': 'http://127.0.0.1:8782', 'X-CSRF-Token': dashboard.CSRF_TOKEN},
                )
                self.assertEqual(resp.status_code, 200)
                self.assertTrue(resp.json['ok'])


if __name__ == '__main__':
    unittest.main()
