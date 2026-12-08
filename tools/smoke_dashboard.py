"""Check the native WebKit-to-Python bridge without opening any devices."""
from pathlib import Path
import threading
import webview

ROOT = Path(__file__).resolve().parents[1]
called = threading.Event()
result = []


class FakeAPI:
    def get_state(self):
        called.set()
        return {'message': 'Тест без устройств'}

    def action(self, name, value=None):
        return {'ok': True}


window = webview.create_window('Neiry Car UI test', str(ROOT / 'dashboard' / 'index.html'),
                               js_api=FakeAPI(), width=900, height=650)


def check():
    try:
        result.append(called.wait(10))
        threading.Event().wait(2)
    finally:
        window.destroy()


webview.start(check)
if not result or not result[0]:
    raise SystemExit('Мост WebKit не ответил')
print('Мост WebKit и Python отвечает. Устройства не открывались.')
