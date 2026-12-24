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


def diagnose(proc, exe):
    """Пишет в аннотации то, по чему видно, почему не вышло (журнал сборки виден не всем)."""
    def note(title, text):
        print(f"::warning title={title}::" + text.strip().replace("%", "%25").replace("\r", "").replace("\n", "%0A")[-3000:])

    note("process", f"exit code: {proc.poll()}")
    log = os.path.join(os.path.dirname(exe), "data", "launcher.log")
    if os.path.isfile(log):
        with open(log, encoding="utf-8", errors="replace") as f:
            note("launcher.log", f.read() or "(пусто)")
    else:
        note("launcher.log", "файла нет")
    ps = ("Get-CimInstance Win32_Process -Filter \"Name='msedgewebview2.exe' or Name='HvoyaLauncher.exe'\" | "
          "Where-Object { $_.CommandLine -notmatch '--type=' } | ForEach-Object { $_.Name + ' ' + $_.CommandLine }")
    out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, errors="replace")
    note("processes", out.stdout or "(нет)")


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
        diagnose(proc, exe)
        sys.exit(1)
    finally:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], check=False)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
