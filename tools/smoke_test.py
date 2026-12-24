"""Проверка собранного exe: запускается, показывает нужную версию, открывает окно «Моды Hvoya».

python tools/smoke_test.py dist\\HvoyaLauncher.exe 2.4.0
Нужен playwright (только для подключения к WebView2, браузеры не скачиваются). Пишет smoke.png.
"""
import os
import subprocess
import sys
import time
import traceback
import urllib.request

from playwright.sync_api import sync_playwright

PORT = 9333


def wait_port():
    end = time.time() + 120
    while time.time() < end:
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json", timeout=3)
            return
        except OSError:
            time.sleep(1)
    raise RuntimeError("Окно лаунчера не появилось за 2 минуты")


def check(version):
    wait_port()
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(f"http://127.0.0.1:{PORT}")
        page = browser.contexts[0].pages[0]
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.wait_for_function("typeof S !== 'undefined' && !!S.version", timeout=60000)
        found = page.evaluate("S.version")
        assert found == version, f"версия в окне {found}, ожидалась {version}"
        page.wait_for_timeout(3000)
        page.evaluate("document.querySelector('#layer').innerHTML = ''")   # окна первого запуска
        page.click("[data-act=studio]")
        page.wait_for_selector(".studio-mod, .modal .list-empty", timeout=120000)
        page.screenshot(path="smoke.png")
        print("Окно модов:", page.inner_text(".modal"))
        assert not errors, f"ошибки в окне: {errors}"


def main():
    exe, version = os.path.abspath(sys.argv[1]), sys.argv[2]
    env = dict(os.environ, WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=f"--remote-debugging-port={PORT}")
    proc = subprocess.Popen([exe], env=env)
    try:
        check(version)
        print("Проверка пройдена")
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        print("::error::" + str(e).replace("\n", " ")[:900])
        sys.exit(1)
    finally:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], check=False)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
