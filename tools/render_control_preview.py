"""Render simulated desktop states to PNG without Bluetooth devices."""

import sys
import tempfile
from pathlib import Path
from unittest.mock import patch
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lesson_2.control import App
root_out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path('logs/ui-preview')
root_out.mkdir(parents=True, exist_ok=True)
with tempfile.TemporaryDirectory() as root, patch('lesson_2.control.ROOT', Path(root)), patch('lesson_2.control.Capsule'), patch('lesson_2.control.DeviceLocator'):
    app=App()
    app.bands={'821733':'Headband','822587':'Headband'}
    app.cars=[{'name':'neuro_car_red','id':'12345678'},{'name':'neuro_car_black','id':'87654321'}]
    app.band_index=0
    app.car_index=0
    app.message='Калибровка готова. Открыты 82%, закрыты 90%. Ошибка до 0.3 с'
    for w,h in [(1300,800),(600,400)]:
        app.figure.set_size_inches(w/100,h/100)
        app.resize(None)
        app.paint()
        app.figure.savefig(Path(root_out) / f'neiry-{w}.png', dpi=100)
        app.open_list('car')
        app.paint()
        app.figure.savefig(Path(root_out) / f'neiry-{w}-list.png', dpi=100)
        app.open_list('car')
    app.close(None)
    plt.close(app.figure)
