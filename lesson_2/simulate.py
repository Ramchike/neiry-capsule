"""Deterministic end-to-end software check. No SDK or Bluetooth required."""
import csv
import json
from datetime import datetime
from pathlib import Path
import sys
import numpy as np
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from lesson_2.model import features, predict, train
from lesson_2.car import Decision


def simulate(root):
    root.mkdir(parents=True, mode=0o700)
    channels = ["T3", "T4", "O1", "O2"]
    labels = ["open_1", "closed_1", "open_2", "closed_2", "test_open", "test_closed"]
    rng = np.random.default_rng(42)
    frequencies = np.arange(1., 41.)
    packets = []
    with (root / "psd.csv").open("w") as f, (root / "eeg.csv").open("w") as raw:
        writer = csv.writer(f); writer.writerow(["device_ms", "block", "hz", *channels])
        eeg = csv.writer(raw); eeg.writerow(["device_ms", "block", *["raw_"+c for c in channels],
                                            *["processed_"+c for c in channels]])
        for block_index, label in enumerate(labels):
            closed = "closed" in label
            for i in range(5000):
                timestamp = block_index * 20000 + i * 4
                amplitude = 40e-6 if closed else 8e-6
                samples = amplitude*np.sin(2*np.pi*10*i/250)+rng.normal(0, 2e-6, 4)
                eeg.writerow([timestamp, label, *samples, *samples])
            for i in range(40):
                timestamp = block_index * 20000 + i * 500
                level = 1e-10 if closed else 1e-12
                psd = np.array([(1e-13 + level*np.exp(-((frequencies-10)/1.5)**2))*
                                rng.uniform(.85,1.15,len(frequencies)) for _ in channels])
                for hz, values in zip(frequencies, psd.T):
                    writer.writerow([timestamp, label, hz, *values])
                packets.append((timestamp, label, features(frequencies,psd)))
    with (root / "contacts.csv").open("w") as f:
        writer=csv.writer(f);writer.writerow(["elapsed_s","channel","ohms"])
        for second in range(120):
            for ch in channels:writer.writerow([second,ch,10000])
    (root/"summary.json").write_text(json.dumps(dict(completed=True,device="synthetic",channels=channels,
                                                   sample_rate_hz=250,eeg_samples=30000),indent=2))
    model=train(root,allow_synthetic=True)
    (root/"model.json").write_text(json.dumps(model,indent=2))
    decision=Decision(); commands=[]
    for timestamp,label,x in packets:
        # Only the final two blocks evaluate the command path.
        if not label.startswith("test_"):continue
        good = not (label == "test_closed" and 105000 <= timestamp < 106000)
        command=decision.command(predict(model,x)==1,good,timestamp/1000)
        commands.append(dict(device_ms=timestamp,block=label,contact_ok=good,command=command))
    false_starts=sum(c["command"]!="S" for c in commands if c["block"]=="test_open")
    lost_contact_stops=all(c["command"]=="S" for c in commands if not c["contact_ok"])
    forward=sum(c["command"].startswith("F") for c in commands)
    assert false_starts==0 and lost_contact_stops and forward>0
    assert not model["ready_for_pilot"]
    (root/"commands.json").write_text(json.dumps(commands,indent=2))
    result=dict(source="synthetic",false_starts_open=false_starts,closed_forward_packets=forward,
                lost_contact_stops=lost_contact_stops,model_enabled_for_live=False,output=str(root))
    (root/"simulation.json").write_text(json.dumps(result,indent=2))
    print(json.dumps(result,indent=2))
    return result


if __name__ == "__main__":
    simulate(ROOT/"recordings"/("synthetic-"+datetime.now().strftime("%Y%m%d-%H%M%S-%f")))
