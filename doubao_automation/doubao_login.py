"""Shared Doubao login detection; never treat visitor cookies as authentication."""
import re
import time
from urllib.parse import urlsplit

from .config import get

SITE_CONFIGS = {
    'doubao': {
        'label': '豆包',
        'chat_url': 'https://www.doubao.com/chat/',
        'hosts': ('www.doubao.com', 'doubao.com'),
        'cookie_url': 'https://www.doubao.com',
        'cookie_key': 'login.doubao_logged_in_cookies',
    },
    'dola': {
        'label': 'Dola',
        'chat_url': 'https://www.dola.com/chat/',
        'hosts': ('www.dola.com', 'dola.com'),
        'cookie_url': 'https://www.dola.com',
        'cookie_key': 'login.dola_logged_in_cookies',
    },
}

_SESSION_COOKIES = frozenset(('sessionid', 'sessionid_ss', 'sid_tt', 'sid_guard',
                              'sid_ucp_v1', 'ssid_ucp_v1'))
_VISITOR_COOKIES = frozenset(('uid_tt', 'uid_tt_ss', 'ttwid', 'tt_webid', 'tt_webid_v2',
                              'odin_tt', 'passport_csrf_token', 'passport_csrf_token_default'))
_INPUTS = '[contenteditable="true"], textarea, [role="textbox"]'
_LOGIN_BUTTON = re.compile(r'^(登录|立即登录|登录[/／注册 ]*|扫码登录|Log in|Sign in)$', re.I)


def normalize_site(site) -> str:
    """Normalize account site identifier; defaults to 'doubao'."""
    if site is None or (isinstance(site, str) and not site.strip()):
        return 'doubao'
    value = str(site).strip().lower()
    if value not in SITE_CONFIGS:
        raise ValueError(f'不支持的账号平台: {site}')
    return value


def site_label(site) -> str:
    """Return display label for an account site."""
    return SITE_CONFIGS[normalize_site(site)]['label']


def site_hosts(site='doubao', chat_url=None) -> tuple:
    """Return allowed hostnames for the given site and optional custom chat_url."""
    normalized = normalize_site(site)
    hosts = list(SITE_CONFIGS[normalized]['hosts'])
    if chat_url:
        host = urlsplit(str(chat_url)).hostname
        if host and host not in hosts:
            hosts.append(host)
    return tuple(hosts)


def site_chat_url(acct_cfg=None, cfg=None) -> str:
    """Resolve chat URL for an account config, falling back to global config/site default."""
    acct_cfg = acct_cfg or {}
    site = normalize_site(acct_cfg.get('site'))
    explicit = str(acct_cfg.get('chat_url') or '').strip()
    if explicit:
        return explicit
    if site == 'doubao':
        configured = str(get(cfg or {}, 'doubao.chat_url', '') or '').strip()
        if configured:
            return configured
    else:
        configured = str(get(cfg or {}, f'{site}.chat_url', '') or '').strip()
        if configured:
            return configured
    return SITE_CONFIGS[site]['chat_url']


def site_cookie_url(site='doubao', chat_url=None) -> str:
    """Resolve origin URL for reading site cookies."""
    if chat_url:
        parsed = urlsplit(str(chat_url))
        if parsed.scheme and parsed.netloc:
            return f'{parsed.scheme}://{parsed.netloc}'
    return SITE_CONFIGS[normalize_site(site)]['cookie_url']


def session_pages(session):
    """Read pages only from the owning Playwright thread, including login popups."""
    pages = list(session.context.pages) if session.context is not None else []
    if session.page is not None and session.page not in pages:
        pages.insert(0, session.page)
    return [page for page in pages if not page.is_closed()]


def _visible(locator):
    return any(locator.nth(i).is_visible() for i in range(locator.count()))


def probe_doubao_login(session, cfg, *, site='doubao', chat_url=None):
    """Require an authenticated session AND usable chat UI on a trusted page.

    Empty/legacy cookie configuration falls back to built-in session names. A
    guest editor alone, a hidden editor, or a cached cookie on a login page is
    not sufficient. No cookie values or conversation text leave this function.
    """
    normalized_site = normalize_site(site)
    allowed_hosts = site_hosts(normalized_site, chat_url)
    cookie_key = SITE_CONFIGS[normalized_site]['cookie_key']
    configured = get(cfg, cookie_key, []) or []
    if isinstance(configured, str):
        configured = [configured]
    if not configured and normalized_site != 'doubao':
        fallback = get(cfg, 'login.doubao_logged_in_cookies', []) or []
        configured = [fallback] if isinstance(fallback, str) else list(fallback)
    expected = (_SESSION_COOKIES | set(configured)) - _VISITOR_COOKIES
    selectors = get(cfg, 'doubao.selectors.input_box', []) or []
    if isinstance(selectors, str):
        selectors = [selectors]
    inputs = ', '.join([_INPUTS, *selectors])
    label = site_label(normalized_site)
    note = f'等待{label}聊天页面加载或完成登录'
    for page in session_pages(session):
        try:
            url = urlsplit(page.url)
            if url.scheme not in ('http', 'https') or url.hostname not in allowed_hosts:
                continue
            if any(part in url.path.lower() for part in ('login', 'passport', 'sso')):
                continue
            if _visible(page.get_by_role('button', name=_LOGIN_BUTTON)):
                note = '页面仍显示登录入口，请完成登录后等待自动验证'
                continue
            if _visible(page.locator('input[type="tel"], input[autocomplete="one-time-code"]')):
                note = '页面仍显示登录表单，请完成登录后等待自动验证'
                continue
            cookies = session.cookies(page.url)
            authenticated = any(c.get('name') in expected and c.get('value')
                                and (c.get('expires', -1) <= 0 or c['expires'] > time.time())
                                for c in cookies)
            if not authenticated:
                note = '尚未检测到有效会话，请在此账号的独立浏览器窗口中登录'
                continue
            if not _visible(page.locator(inputs)):
                note = '已检测到会话，等待聊天输入框显示'
                continue
            session.page = page
            return dict(logged_in=True, note='登录已验证，浏览器配置已保存')
        except Exception:
            # Redirects/navigation can replace the document during a poll.
            note = '页面正在跳转或加载，稍后自动重试登录验证'
    return dict(logged_in=False, note=note)
