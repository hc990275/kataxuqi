"""离线回归：不使用真实配置、网站、通知或日期文件。"""

import os
import sys
import unittest
from contextlib import chdir
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, call, patch

from selenium.common.exceptions import WebDriverException
from selenium.webdriver.support.ui import WebDriverWait

import renew_page as page

with (TemporaryDirectory() as tmp, chdir(tmp),
      patch.object(sys, 'path', [str(Path(__file__).resolve().parent), *sys.path]),
      patch.dict(os.environ, HOME=tmp, PATH=os.defpath, clear=True)):
    import kata_renew as app


def element(text, **attrs):
    el = Mock(text=text)
    el.is_displayed.return_value = True
    el.is_enabled.return_value = True
    el.get_attribute.side_effect = attrs.get
    return el


class ServerPageTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(app, 'get_beijing_now_date', return_value=datetime(2026, 12, 25)))
        self.enterContext(patch.object(page, 'WebDriverWait', lambda driver, *a, **kw: WebDriverWait(driver, 0)))
        self.enterContext(patch.object(page, 'time'))
        self.enterContext(patch.object(app, 'handle_altcha_in_modal'))
        self.enterContext(patch.object(app, 'handle_turnstile'))
        self.sb = Mock()
        self.driver = self.sb.driver
        self.driver.current_url = app.SERVER_URL_TPL.format(server_id='42')
        self.html = element('', lang='en-US')
        self.body = element('Expiry\n2026-12-26')
        self.driver.find_element.side_effect = lambda by, tag: {'html': self.html, 'body': self.body}[tag]
        self.main = element('Renew')
        self.confirm = element('Renew')
        self.controls = {'button': [element('Cancel renewal'), self.main]}
        self.driver.find_elements.side_effect = lambda by, css: self.controls.get(css, [])
        self.main.click.side_effect = self.show_dialog
        self.confirm.click.side_effect = lambda: self.finish('Expiry 30 December 2026')

    def show_dialog(self):
        self.controls[page.DIALOG] = [element('Renew')]
        self.controls[f':is({page.DIALOG}) button'] = [self.confirm]

    def finish(self, text):
        self.controls[page.DIALOG] = []
        self.body.text = text

    def check(self, server_id='42'):
        return app.process_server_page(self.sb, server_id, 'sample', {'success': False, 'is_skipped': False})

    def test_success_requires_two_clicks_and_later_date(self):
        result = self.check()
        self.assertTrue(result['success'])
        self.assertFalse(result['is_skipped'])
        self.assertFalse(result['pending'])
        self.assertEqual(result['actual_expiry'], '2026年12月30日')
        self.main.click.assert_called_once()
        self.confirm.click.assert_called_once()
        self.controls['button'][0].click.assert_not_called()

    def test_driver_is_refetched_after_navigation(self):
        stale = self.sb.driver
        fresh = Mock()
        fresh.current_url = app.SERVER_URL_TPL.format(server_id='42')
        fresh.find_element.side_effect = lambda by, tag: {'html': self.html, 'body': self.body}[tag]
        fresh.find_elements.side_effect = lambda by, css: self.controls.get(css, [])
        stale.current_url = 'about:blank'
        stale.find_element.side_effect = AssertionError('stale driver used')
        stale.find_elements.side_effect = AssertionError('stale driver used')
        stale.get.side_effect = lambda url: setattr(self.sb, 'driver', fresh)
        result = self.check()
        self.assertTrue(result['success'])
        stale.get.assert_called_once()

    def test_language_menu_and_english_recheck(self):
        self.html.get_attribute.side_effect = {'lang': 'zh-CN'}.get
        self.body.text = '到期时间\n2026年12月26日\n续期'
        toggle = element('中文', id='languageDropdown')
        english = element('English', href='/language/en')
        self.controls[page.LANGUAGE_TOGGLE] = [toggle]
        toggle.click.side_effect = lambda: self.controls.update({page.LANGUAGE_OPTIONS: [english]})

        def switch():
            self.html.get_attribute.side_effect = {'lang': 'en'}.get
            self.body.text = 'Expiry date: 26 December 2026'

        english.click.side_effect = switch
        self.assertTrue(self.check()['success'])
        toggle.click.assert_called_once()
        english.click.assert_called_once()

    def test_missing_or_ineffective_language_switch(self):
        self.html.get_attribute.side_effect = {'lang': 'zh-CN'}.get
        self.body.text = '到期时间 2026年12月26日\n续期'
        self.assertIn('语言菜单', self.check()['reason'])
        english = element('English', href='/language/en')
        self.controls[page.LANGUAGE_OPTIONS] = [english]
        self.assertIn('切换 English 后', self.check()['reason'])
        english.click.assert_called_once()
        self.main.click.assert_not_called()

    def test_english_page_without_expiry_reports_marker(self):
        self.body.text = 'Welcome to the dashboard'
        result = self.check()
        self.assertFalse(result['success'])
        self.assertIn('未找到 Expiry', result['reason'])
        self.main.click.assert_not_called()

    def test_unrelated_english_link_is_rejected(self):
        self.body.text = '续期'
        link = element('English', href='https://example.invalid/lang/en')
        self.controls[page.LANGUAGE_OPTIONS] = [link]
        self.assertFalse(self.check()['success'])
        link.click.assert_not_called()

    def test_ambiguous_or_wrong_server(self):
        self.controls['a'] = [element('See'), element('See')]
        self.assertIn('serverId', self.check('')['reason'])
        self.assertIn('不是指定', self.check('43')['reason'])
        self.main.click.assert_not_called()

    def test_skip_before_renewal_window(self):
        for body in ('Expiry 2026-12-27', 'Expiry 2026-12-26\nYou can’t renew your server yet'):
            with self.subTest(body=body):
                self.body.text = body
                self.assertTrue(self.check()['is_skipped'])
        self.main.click.assert_not_called()

    def test_invalid_or_ambiguous_date(self):
        for value in ('unknown', '2026-02-30', '26 December 203', '28 December 202X',
                      '2026-12-26\nExpiry 2026-12-30'):
            with self.subTest(value=value):
                self.body.text = f'Expiry: {value}'
                self.assertFalse(self.check()['success'])
        self.main.click.assert_not_called()

    def test_new_year(self):
        self.assertEqual(app.read_expiry('Expiry 2 January'), date(2027, 1, 2))
        self.assertEqual(app.read_expiry('Expiry: January 2, 2027'), date(2027, 1, 2))
        self.assertEqual(app.read_expiry('Expiry: 2 January, 2027'), date(2027, 1, 2))

    def test_deleted_server_redirect_is_reported(self):
        self.driver.get.side_effect = lambda url: setattr(
            self.driver, 'current_url', 'https://dashboard.katabump.com/dashboard')
        result = self.check()
        self.assertFalse(result['success'])
        self.assertIn('不是指定', result['reason'])
        self.main.click.assert_not_called()

    def test_disabled_or_duplicate_main_button(self):
        self.main.is_enabled.return_value = False
        self.assertFalse(self.check()['success'])
        self.main.is_enabled.return_value = True
        self.controls['button'].append(element('Renew'))
        self.assertFalse(self.check()['success'])
        self.main.click.assert_not_called()

    def test_no_dialog_or_no_english_confirmation(self):
        self.main.click.side_effect = None
        self.assertIn('未弹出', self.check()['reason'])
        self.main.click.side_effect = self.show_dialog
        self.confirm.text = '确认续期'
        self.assertIn('未找到', self.check()['reason'])
        self.confirm.click.assert_not_called()

    def test_no_new_date_is_pending(self):
        for text in ('Expiry 2026-12-26', 'Expiry 2026-12-25', '', '到期时间 2026年12月30日'):
            with self.subTest(text=text):
                self.body.text = 'Expiry 2026-12-26'
                self.confirm.click.side_effect = lambda: self.finish(text)
                result = self.check()
                self.assertFalse(result['success'])
                self.assertTrue(result['pending'])
                self.assertFalse(result['retryable'])

    def test_modal_preview_does_not_prove_renewal(self):
        self.confirm.click.side_effect = lambda: setattr(self.body, 'text', 'Expiry 2027-01-01')
        self.assertTrue(self.check()['pending'])

    def test_renewed_banner_reloads_expiry(self):
        calls = {'n': 0}

        def fake_get(url):
            calls['n'] += 1
            if calls['n'] >= 2:
                self.body.text = 'Expiry 2027-01-01'

        self.driver.get.side_effect = fake_get

        def renewed():
            self.controls[page.DIALOG] = []
            self.controls[f':is({page.DIALOG}) button'] = []
            self.body.text = 'Your service has been renewed.'

        self.confirm.click.side_effect = renewed
        result = self.check()
        self.assertTrue(result['success'])
        self.assertEqual(result['actual_expiry'], '2027年1月1日')
        self.assertGreaterEqual(calls['n'], 2)

    def test_banner_on_redirect_reopens_original_detail(self):
        original = self.driver.current_url

        def accepted():
            self.driver.current_url = original + '&message=renewed'
            self.finish('Your service has been renewed.\nExpiry 2026-12-26')

        def visit(url):
            if self.confirm.click.called:
                self.driver.current_url = url
                self.finish('Expiry 2026-12-30')

        self.confirm.click.side_effect = accepted
        self.driver.get.side_effect = visit
        result = self.check()
        self.assertTrue(result['success'])
        self.assertEqual(result['actual_expiry'], '2026年12月30日')
        self.assertEqual(self.driver.get.call_args_list, [call(original)] * 2)
        self.confirm.click.assert_called_once()

    def test_missing_banner_and_stale_first_recheck(self):
        original = self.driver.current_url
        self.confirm.click.side_effect = lambda: self.finish('Expiry 2026-12-26')

        def visit(url):
            if self.driver.get.call_count == 3:
                self.finish('Expiry 2026-12-30')

        self.driver.get.side_effect = visit
        result = self.check()
        self.assertEqual(result['actual_expiry'], '2026年12月30日')
        self.assertTrue(result['success'])
        self.assertEqual(self.driver.get.call_args_list, [call(original)] * 3)
        self.main.click.assert_called_once()
        self.confirm.click.assert_called_once()

    def test_banner_is_not_proof_when_dialog_stays_open(self):
        self.confirm.click.side_effect = lambda: setattr(
            self.body, 'text', 'Your service has\nbeen renewed.\nExpiry 2026-12-30')
        result = self.check()
        self.assertIn('平台已提示续期成功', result['reason'])
        self.assertTrue(result['pending'])
        self.assertFalse(result['success'])
        self.confirm.click.assert_called_once()

    def test_banner_recheck_rejects_other_server(self):
        self.confirm.click.side_effect = lambda: self.finish('Your service has been renewed.')

        def visit(url):
            if self.confirm.click.called:
                self.driver.current_url = app.SERVER_URL_TPL.format(server_id='43')
                self.finish('Expiry 2027-01-01')

        self.driver.get.side_effect = visit
        result = self.check()
        self.assertTrue(result['pending'])
        self.assertFalse(result['success'])
        self.assertFalse(result['retryable'])
        self.confirm.click.assert_called_once()
        save, _ = self.run_account(result, failed=True)
        save.assert_not_called()

    def test_banner_with_unchanged_date_keeps_old_record(self):
        self.confirm.click.side_effect = lambda: self.finish(
            'Your service has been renewed.\nExpiry 2026-12-26')
        result = self.check()
        self.assertTrue(result['pending'])
        self.assertFalse(result['success'])
        self.assertLessEqual(self.driver.get.call_count, 3)
        self.confirm.click.assert_called_once()
        save, _ = self.run_account(result, failed=True)
        save.assert_not_called()

    def test_other_server_cannot_prove_renewal(self):
        def redirect():
            self.driver.current_url = app.SERVER_URL_TPL.format(server_id='43')
            self.finish('Expiry 2027-01-01')

        self.confirm.click.side_effect = redirect
        self.assertTrue(self.check()['pending'])

    def test_uncertain_click_does_not_repeat(self):
        self.confirm.click.side_effect = WebDriverException('synthetic failure')
        result = self.check()
        self.assertTrue(result['pending'])
        self.confirm.click.assert_called_once()
        save, send = self.run_account(result, failed=True)
        save.assert_not_called()
        self.assertIn('待确认', send.call_args_list[0].args[0])
        self.assertIn('结果待确认: <b>1</b>', send.call_args.args[0])
        self.assertIn('续期成功: <b>0</b>', send.call_args.args[0])

    def run_account(self, result, *, failed):
        with (patch.object(app, 'get_accounts', return_value=[{'username': 'sample'}]),
              patch.object(app, 'PROXY_SOURCE', ''), patch.object(app, 'load_renew_dates', return_value={}),
              patch.object(app, 'save_renew_dates') as save, patch.object(app, 'tg_send') as send,
              patch.object(app, 'execute_account_flow', return_value=result) as run, patch('builtins.print')):
            if failed:
                with self.assertRaises(SystemExit) as status:
                    app.main()
                self.assertEqual(status.exception.code, 1)
            else:
                app.main()
        run.assert_called_once()
        return save, send

    def test_page_error_preserves_record_and_reports_reason(self):
        self.confirm.text = '确认续期'
        save, send = self.run_account(self.check(), failed=True)
        save.assert_not_called()
        self.assertIn('确认弹窗未找到', send.call_args_list[0].args[0])
        self.assertIn('执行失败: <b>1</b>', send.call_args.args[0])

    def test_verified_date_is_saved_and_reported(self):
        save, send = self.run_account(self.check(), failed=False)
        save.assert_called_once_with({'sample': '2026年12月30日'})
        self.assertIn('续期成功: <b>1</b>', send.call_args.args[0])
        self.assertIn('结果待确认: <b>0</b>', send.call_args.args[0])
