import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import dashboard
from doubao_automation.doubao_agent import DoubaoAgent
from doubao_automation.doubao_batch import formal_doubao_chat_path
from doubao_automation.doubao_login import (
    normalize_site,
    probe_doubao_login,
    site_chat_url,
    site_cookie_url,
    site_hosts,
)


class _FakeLocator:
    def __init__(self, count_val=0, visible=False):
        self._count = count_val
        self._visible = visible

    def count(self):
        return self._count

    def nth(self, _index):
        return self

    def is_visible(self):
        return self._visible


class _FakePage:
    def __init__(self, url, *, login_visible=False, input_visible=True):
        self.url = url
        self._login_visible = login_visible
        self._input_visible = input_visible

    def is_closed(self):
        return False

    def get_by_role(self, role, name=None):
        if role == 'button':
            return _FakeLocator(1 if self._login_visible else 0, self._login_visible)
        return _FakeLocator(0, False)

    def locator(self, selector):
        if 'tel' in selector or 'one-time-code' in selector:
            return _FakeLocator(0, False)
        return _FakeLocator(1 if self._input_visible else 0, self._input_visible)


class _FakeSession:
    def __init__(self, page, cookies):
        self.page = page
        self.context = SimpleNamespace(pages=[page])
        self._cookies = cookies

    def cookies(self, _url):
        return self._cookies


class DolaSupportTests(unittest.TestCase):
    def test_site_helpers(self):
        self.assertEqual(normalize_site(None), 'doubao')
        self.assertEqual(normalize_site('dola'), 'dola')
        self.assertEqual(site_chat_url({'site': 'dola'}, {}), 'https://www.dola.com/chat/')
        self.assertEqual(site_hosts('dola'), ('www.dola.com', 'dola.com'))
        self.assertEqual(site_cookie_url('dola'), 'https://www.dola.com')
        with self.assertRaises(ValueError):
            normalize_site('unknown')

    def test_probe_dola_login_accepts_dola_session_and_rejects_login_button(self):
        logged_out_page = _FakePage('https://www.dola.com/chat/', login_visible=True, input_visible=True)
        sess_out = _FakeSession(logged_out_page, [{'name': 'sessionid', 'value': 'abc'}])
        self.assertFalse(probe_doubao_login(sess_out, {}, site='dola')['logged_in'])

        wrong_host_page = _FakePage('https://www.doubao.com/chat/', login_visible=False, input_visible=True)
        sess_wrong = _FakeSession(wrong_host_page, [{'name': 'sessionid', 'value': 'abc'}])
        self.assertFalse(probe_doubao_login(sess_wrong, {}, site='dola')['logged_in'])

        logged_in_page = _FakePage('https://www.dola.com/chat/', login_visible=False, input_visible=True)
        sess_in = _FakeSession(logged_in_page, [{'name': 'sessionid', 'value': 'abc'}])
        res = probe_doubao_login(sess_in, {}, site='dola')
        self.assertTrue(res['logged_in'])

    def test_agent_and_batch_routes_for_dola(self):
        page = _FakePage('https://www.dola.com/chat/')
        sess = _FakeSession(page, [])
        agent = DoubaoAgent(sess, {}, 'dola1', site='dola')
        self.assertEqual(agent.chat_url, 'https://www.dola.com/chat/')
        self.assertEqual(agent.allowed_hosts, ('www.dola.com', 'dola.com'))
        self.assertEqual(agent.cookie_url, 'https://www.dola.com')
        self.assertTrue(agent._fresh_chat_route('https://www.dola.com/chat/'))
        self.assertFalse(agent._fresh_chat_route('https://www.doubao.com/chat/'))
        self.assertEqual(
            formal_doubao_chat_path('https://www.dola.com/chat/123456', agent.allowed_hosts),
            '/chat/123456',
        )

    def test_dashboard_add_and_list_dola_account(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            profiles = root / 'profiles'
            profiles.mkdir()
            cfg = {'accounts': {'doubao': [], 'gemini': {}}, 'video': {'model': 'mini'}}

            def fake_save(new_cfg):
                if new_cfg is not cfg:
                    cfg.clear()
                    cfg.update(new_cfg)

            ready_ev = SimpleNamespace(wait=lambda _t: True)
            fake_job = {'ready': ready_ev, 'finished': SimpleNamespace(is_set=lambda: False), 'error': None}

            with patch.object(dashboard, 'PROFILES', profiles), \
                 patch.object(dashboard, 'require_idle', return_value=None), \
                 patch.object(dashboard, 'load_config', return_value=cfg), \
                 patch.object(dashboard, '_savecfg', side_effect=fake_save), \
                 patch.object(dashboard, 'start_login', return_value=fake_job), \
                 patch.object(dashboard, 'running', return_value=False):
                client = dashboard.app.test_client()
                resp = client.post(
                    '/api/accounts/add',
                    base_url='http://127.0.0.1:8782',
                    json={'site': 'dola'},
                    headers={'Origin': 'http://127.0.0.1:8782', 'X-CSRF-Token': dashboard.CSRF_TOKEN},
                )
                self.assertEqual(resp.status_code, 200)
                self.assertEqual(resp.json['name'], 'dola1')
                self.assertEqual(cfg['accounts']['doubao'][0]['site'], 'dola')

                list_resp = client.get('/api/accounts')
                self.assertEqual(list_resp.status_code, 200)
                acct = list_resp.json['accounts'][0]
                self.assertEqual(acct['name'], 'dola1')
                self.assertEqual(acct['site'], 'dola')
                self.assertEqual(acct['site_label'], 'Dola')


if __name__ == '__main__':
    unittest.main()
