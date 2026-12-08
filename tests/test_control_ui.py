import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import matplotlib.pyplot as plt
from lesson_2.control import App


class ControlUITest(unittest.TestCase):
    def test_selectors_scroll_and_connect_requires_selection(self):
        plt.switch_backend('Agg')
        with tempfile.TemporaryDirectory() as root, \
             patch('lesson_2.control.ROOT', Path(root)), \
             patch('lesson_2.control.Capsule') as capsule, \
             patch('lesson_2.control.DeviceLocator'):
            capsule.return_value.get_lib.return_value = object()
            app = App()
            app.bands = {str(100 + i): 'Headband' for i in range(9)}
            app.cars = [{'name': 'neuro_car_red', 'id': str(i)} for i in range(9)]
            app.open_list('band')
            app.page('band', 1)
            app.choose_band(1)
            self.assertEqual(app.selected_band(), '105')
            self.assertFalse(app.band_open)
            app.open_list('car')
            app.page('car', 2)
            app.choose_car(0)
            self.assertEqual(app.selected_car()['id'], '8')
            self.assertFalse(app.car_open)
            app.paint()
            app.close(None)
            plt.close(app.figure)

    def test_control_geometry_at_small_and_large_sizes(self):
        plt.switch_backend('Agg')
        with tempfile.TemporaryDirectory() as root, \
             patch('lesson_2.control.ROOT', Path(root)), \
             patch('lesson_2.control.Capsule'), \
             patch('lesson_2.control.DeviceLocator'):
            app = App()
            app.bands = {'821733': 'Headband'}
            app.cars = [{'name': 'neuro_car_red', 'id': '1234'}]
            app.band_index = app.car_index = 0
            app.message = 'Калибровка готова. Открыты 82%, закрыты 90%'
            for width, height in ((600, 400), (1300, 800)):
                app.figure.set_size_inches(width / 100, height / 100)
                app.resize(None)
                app.paint()
                app.figure.canvas.draw()
                renderer = app.figure.canvas.get_renderer()
                text_bounds = [app.info.get_window_extent(renderer), app.state.get_window_extent(renderer), app.sensors.get_window_extent(renderer)]
                controls = [button.ax.get_window_extent(renderer) for button in app.buttons if button.ax.get_visible()]
                for label in text_bounds:
                    for control in controls:
                        self.assertFalse(label.overlaps(control), f'Label overlaps control at {width}x{height}')
            app.close(None)
            plt.close(app.figure)


if __name__ == '__main__':
    unittest.main()
