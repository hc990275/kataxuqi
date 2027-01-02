"""KataBump 登录后的语言、服务器详情及续期控件。"""

import re
import time
from urllib.parse import urljoin, urlsplit

from selenium.common.exceptions import ElementClickInterceptedException, StaleElementReferenceException, TimeoutException
from selenium.webdriver.support.ui import Select, WebDriverWait


class PageError(Exception):
    """可安全用于通知的页面检查结果。"""


LANGUAGE_FIELDS = (
    '[name="lang" i], [name="language" i], [name="locale" i], '
    '[id*="language" i], [id="lang" i], [id*="locale" i], '
    '[aria-label*="language" i], [title*="language" i], '
    '[aria-label*="语言"], [title*="语言"], [aria-label*="語言"]'
)
LANGUAGE_TOGGLE = (
    f':is(button, a, [role="button"]):is({LANGUAGE_FIELDS}), '
    'button[data-bs-toggle="dropdown"], a[data-bs-toggle="dropdown"], '
    'button[aria-haspopup="menu"], a[aria-haspopup="menu"]'
)
LANGUAGE_OPTIONS = (
    '[data-lang], [data-language], [data-locale], a[hreflang], '
    'a[href*="lang="], a[href*="locale="], a[href*="/lang/"], '
    'a[href*="/language/"], a[href*="/locale/"], '
    ':is(.dropdown-menu, [role="menu"], [role="listbox"]) :is(a, button), '
    '[role="menuitem"], [role="option"]'
)
DIALOG = '.modal-content, [role="dialog"], dialog[open]'
EXPIRY_LABEL = re.compile(r'\bExpiry(?:[ \t]+date)?\b\s*[:：]?\s*', re.I)
RENEW_LABEL = re.compile(r'renew(?: (?:now|(?:(?:my|your) )?server))?', re.I)


def _wait(driver, check, message, seconds=8):
    try:
        return WebDriverWait(driver, seconds, poll_frequency=0.5,
                             ignored_exceptions=(StaleElementReferenceException,)).until(check)
    except TimeoutException:
        if message is None:
            return None
        raise PageError(message) from None


def _visible(driver, selector):
    return [e for e in driver.find_elements('css selector', selector) if e.is_displayed()]


def _enabled(element):
    return element.is_enabled() and element.get_attribute('aria-disabled') != 'true'


def _one(elements, label):
    if len(elements) > 1:
        raise PageError(f'找到多个{label}，无法确定目标')
    return elements[0] if elements else None


def _english_option(element):
    text = element.text.strip()
    return bool(re.fullmatch(r'(?:🇬🇧|🇺🇸)?\s*English(?:\s*\((?:US|UK|United States|United Kingdom)\))?',
                             text, re.I))


def _language_toggle(element):
    attrs = ' '.join(element.get_attribute(key) or '' for key in ('id', 'aria-label', 'title', 'name'))
    return re.search(r'language|locale|\blang\b|语言|語言', attrs, re.I) or re.fullmatch(
        r'language|change language|语言|切换语言|語言|简体中文|繁體中文|中文|français|langue|deutsch|español',
        element.text.strip(), re.I)


def _click_language_item(driver, element):
    href = (element.get_attribute('href') or '').strip()
    if href and href.lower() not in ('javascript:void(0)', 'javascript:void(0);'):
        target = urlsplit(urljoin(driver.current_url, href))
        if target.scheme != 'https' or target.netloc != urlsplit(driver.current_url).netloc:
            raise PageError('语言选项不是站内链接')
    element.click()


def _choose_english(driver):
    fields = [e for e in _visible(driver, f'select:is({LANGUAGE_FIELDS})') if _enabled(e)]
    field = _one(fields, '语言选择框')
    if field:
        options = [o for o in Select(field).options if _enabled(o) and (
            _english_option(o) or re.fullmatch(r'en(?:[-_](?:US|GB))?', o.get_attribute('value') or '', re.I)
        )]
        option = _one(options, 'English 选项')
        if option:
            if option.is_selected():
                raise PageError('已选择 English，但页面语言与英文标识不一致')
            option.click()
            return

    def english_item(page):
        choices = [e for e in _visible(page, LANGUAGE_OPTIONS) if _english_option(e) and _enabled(e)]
        return _one(choices, 'English 选项')

    item = english_item(driver)
    if not item:
        toggles = [e for e in _visible(driver, LANGUAGE_TOGGLE) if _enabled(e) and _language_toggle(e)]
        toggle = _one(toggles, '语言菜单')
        if not toggle:
            raise PageError('无法确认英文页面或缺少 See / Expiry，未找到可识别的语言菜单')
        _click_language_item(driver, toggle)
        item = _wait(driver, english_item, '语言菜单中未找到 English')
    _click_language_item(driver, item)


def _page_lang(driver):
    return (driver.find_element('tag name', 'html').get_attribute('lang') or '').strip().lower()


def _english_page(driver, details):
    lang = _page_lang(driver)
    if lang and lang.replace('_', '-').split('-')[0] != 'en':
        return False
    if details:
        text = driver.find_element('tag name', 'body').text
        if re.search(r'(?m)^\s*(?:立即)?(?:续期|續期|续费|續費)\s*$', text):
            return False
        return text if EXPIRY_LABEL.search(text) else None
    links = [a for a in _visible(driver, 'a') if a.text.strip().lower() == 'see']
    if len(links) > 1:
        raise PageError('找到多个 See 链接，请指定 serverId')
    return links[0] if links else None


def english_page(driver, *, details):
    """以可见的业务文字复核语言；浏览器偏好和根元素语言都不足以单独确认。"""
    def read(page):
        return _english_page(page, details)

    initial = _wait(driver, read, None, seconds=6)
    if initial:
        return initial
    marker = 'Expiry' if details else 'See'
    lang = _page_lang(driver)
    if lang and lang.replace('_', '-').split('-')[0] == 'en':
        hint = '服务器页面可能已删除或不存在' if details else '可能没有服务器'
        raise PageError(f'页面已是英文，但未找到 {marker}（{hint}）')
    print('[语言] 未确认英文页面，检查站内 English 选项')
    _choose_english(driver)
    verified = _wait(driver, read, f'切换 English 后未能确认英文页面，缺少 {marker} 或网页语言不符')
    print(f'[语言] 切换后已确认英文标识 {marker}')
    return verified


def renew_button(driver, server_url, *, confirm):
    def find(page):
        if not confirm and _visible(page, DIALOG):
            return None
        selector = f':is({DIALOG}) button' if confirm else 'button'
        buttons = []
        for button in _visible(page, selector):
            label = ' '.join(button.text.split())
            is_confirm = confirm and label.lower() in ('confirm renewal', 'confirm renew')
            if (RENEW_LABEL.fullmatch(label) or is_confirm) and _enabled(button):
                buttons.append(button)
        return _one(buttons, 'Renew 按钮')

    where = '确认弹窗' if confirm else '服务器页面'
    button = _wait(driver, find, f'{where}未找到可点击的 Renew 按钮')
    if driver.current_url.split('#')[0] != server_url:
        raise PageError('服务器页面已切换，停止本轮续期')
    return button



def click_button(driver, element):
    try:
        driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", element)
        time.sleep(0.4)
    except Exception:
        pass
    for _ in range(2):
        try:
            element.click()
            return
        except ElementClickInterceptedException:
            time.sleep(0.8)
    try:
        driver.execute_script("arguments[0].click();", element)
    except Exception as exc:
        raise PageError('按钮点击失败') from exc

def wait_for_dialog(driver):
    _wait(driver, lambda page: _visible(page, DIALOG), '续期确认弹窗未弹出')


def _renewed_banner(page):
    text = page.find_element('tag name', 'body').text
    return bool(re.search(r'\bhas\s+been\s+renewed\b', text, re.I))


def wait_for_extension(driver, server_url, before, read_expiry):
    """成功提示只触发复查。仅凭原服务器详情页上严格变晚的到期日确认续期。"""
    issue = '未读到到期日'

    def on_original_detail(page):
        nonlocal issue
        if page.current_url.partition('#')[0] != server_url:
            issue = '详情页地址已变化'
            return False
        if _visible(page, DIALOG):
            issue = '页面仍有弹窗'
            return False
        return True

    def newer_expiry(page):
        nonlocal issue
        if not on_original_detail(page):
            return False
        text = _english_page(page, details=True)
        after = read_expiry(text) if text else None
        if not after:
            issue = '无法确认唯一有效的到期日'
        elif after <= before:
            issue = f'到期日未延长（{after.isoformat()}）'
        elif on_original_detail(page):  # 读取正文期间也可能发生跳转。
            return after
        return False

    def outcome(page):
        after = newer_expiry(page)
        if after:
            return after, False
        # 回执可能带额外查询参数，或出现在弹窗消失之前。
        if _renewed_banner(page):
            return None, True
        return False

    after, banner = _wait(driver, outcome, None, seconds=20) or (None, False)
    if after:
        return after

    hint = '平台已提示续期成功' if banner else '未捕获成功提示'
    print(f'[续期] {hint}，{issue}，重新读取原服务器详情')
    # 只 GET 提交前保存的详情地址，避免刷新提交页时重放表单。
    old_timeout = driver.timeouts.page_load
    driver.set_page_load_timeout(25)
    try:
        for _ in range(2):
            try:
                driver.get(server_url)
            except TimeoutException:
                issue = '读取原服务器详情超时'
                continue
            after = _wait(driver, newer_expiry, None, seconds=6)
            if after:
                return after
    finally:
        driver.set_page_load_timeout(old_timeout)
    raise PageError(f'续期结果待确认：{hint}，复查原服务器时{issue}')
