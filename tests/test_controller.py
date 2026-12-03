import asyncio
import threading
import types
import csv
import json
from contextlib import ExitStack
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import numpy as np
from lesson_2.car import Decision
from lesson_2.model import features, predict, train
from lesson_2.session import LessonSession


class ControllerTest(unittest.TestCase):
    def test_decision_stops_on_open_and_bad_contact(self):
        d = Decision()
        self.assertEqual(d.command(True, True, 0), "S")
        self.assertEqual(d.command(True, True, 1.1), "F,30")
        self.assertEqual(d.command(False, True, 1.2), "S")
        self.assertEqual(d.command(True, True, 1.3), "S")
        self.assertEqual(d.command(True, False, 2.5), "S")
        self.assertEqual(d.command(True, True, 3), "S")

    def test_contact_needs_every_channel_fresh_and_changing(self):
        with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
            s = LessonSession(tmp, ["T3", "T4", "O1", "O2"], 2, "band", stack)
            with patch("lesson_2.session.time.monotonic", return_value=100):
                s.last_eeg = 100
                for ch in s.channels:
                    s.resistances[ch] = (1000, 100)
                    s.raw_windows[ch].extend([1, 2])
                self.assertTrue(s.contact_ok())
                s.resistances["O2"] = (float("inf"), 100)
                self.assertFalse(s.contact_ok())
                s.resistances["O2"] = (1000, 96)
                self.assertFalse(s.contact_ok())
                s.resistances["O2"] = (1000, 100)
                s.raw_windows["O2"].clear();s.raw_windows["O2"].extend([1, 1])
                self.assertFalse(s.contact_ok())

    def test_transport_stops_when_predictions_expire(self):
        from lesson_2.car import Car
        sent=[]
        clock=[10.0]
        car=Car.__new__(Car)
        car.live=True;car.name="test-car";car.stopping=threading.Event()
        car.command="F,30";car.updated=10.0
        class Client:
            def __init__(self, _):pass
            async def __aenter__(self):return self
            async def __aexit__(self,*_):pass
            async def write_gatt_char(self, uuid, payload, **kw):sent.append(payload)
        class Scanner:
            @staticmethod
            async def discover(**kw):return [types.SimpleNamespace(name="test-car")]
        async def sleep(_):
            clock[0]+=1
            if clock[0]>=13:car.stopping.set()
        module=types.SimpleNamespace(BleakClient=Client,BleakScanner=Scanner)
        with patch.dict("sys.modules",bleak=module), patch("lesson_2.car.time.monotonic",side_effect=lambda:clock[0]), patch("lesson_2.car.asyncio.sleep",sleep):
            asyncio.run(car.stream())
        self.assertEqual(sent[0],b"S")
        self.assertIn(b"F,30",sent)
        self.assertEqual(sent[-2:], [b"S",b"S"])

    def test_training_keeps_test_blocks_out(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp); channels=["T3", "T4", "O1", "O2"]
            (p/"summary.json").write_text(json.dumps(dict(completed=True,device="band",channels=channels)))
            (p/"contacts.csv").write_text("elapsed_s,channel,ohms\n")
            with (p/"psd.csv").open("w") as f:
                w=csv.writer(f);w.writerow(["device_ms","block","hz",*channels])
                for name in ["open_1","closed_1","open_2","closed_2","test_open","test_closed"]:
                    for i in range(10):
                        for hz in range(8,14):
                            power=1 if "open" in name else 10
                            w.writerow([i*1000,name,hz,*([power]*4)])
            model=train(p)
            self.assertTrue(model["ready_for_pilot"])
            self.assertEqual(predict(model, [1000]*4), -1)
            np.testing.assert_allclose(model["centers"][0],np.log([5]*4))
            self.assertEqual(predict(model,features(range(8,14),[[10]*6]*4)),1)
            summary=json.loads((p/"summary.json").read_text());summary["device"]="noise"
            (p/"summary.json").write_text(json.dumps(summary))
            with self.assertRaises(ValueError):train(p)


if __name__ == "__main__":unittest.main()
