"""Made-up rows with the dataset's column layout, for checking that the code runs. Contains no real data.

python fake_data.py OUT_DIR
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

DAY = 86_400


def write(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(0)
    size, clients = 26_000, 9_000
    client = rng.integers(0, clients, size)
    bad = rng.random(clients) < 0.04
    card = rng.integers(1000, 3000, clients)
    address = np.where(rng.random(clients) < 0.1, np.nan, rng.integers(100, 400, clients))
    opened = rng.integers(-300, 100, clients)
    seconds = np.sort(rng.integers(DAY, 183 * DAY, size))
    fraud = (bad[client] & (rng.random(size) < 0.9)).astype(int)
    payments = pd.DataFrame(
        {
            "TransactionID": np.arange(size),
            "isFraud": fraud,
            "TransactionDT": seconds,
            "TransactionAmt": rng.lognormal(4, 1, size).round(2),
            "ProductCD": rng.choice(list("WCHRS"), size),
            "card1": card[client],
            "card2": (card[client] % 500).astype(float),
            "card3": 150.0,
            "card4": rng.choice(["visa", "mastercard"], size),
            "card5": 226.0,
            "card6": np.where(card[client] % 3 == 0, "credit", "debit"),
            "addr1": address[client],
            "addr2": 87.0,
            "P_emaildomain": rng.choice(["example.com", None], size),
            "D1": np.where(rng.random(size) < 0.002, np.nan, np.maximum(seconds // DAY - opened[client], 0)),
            "M4": rng.choice(["M0", "M1", None], size),
        }
    )
    for i in range(1, 6):
        payments[f"V{i}"] = rng.normal(size=size) + fraud * 0.4
    ring = np.where(bad, rng.integers(0, 60, clients), rng.integers(60, 6000, clients))  # bad clients share few devices
    identity = pd.DataFrame(
        {
            "TransactionID": payments.TransactionID,
            "DeviceInfo": [f"dev{number}" for number in ring[client]],
            "id_30": rng.choice(["Windows 10", None], size),
            "id_31": "chrome 63",
            "id_33": "1920x1080",
            "id_13": 52.0,
            "id_17": 166.0,
            "id_19": rng.integers(100, 600, size).astype(float),
            "id_20": rng.integers(100, 600, size).astype(float),
            "DeviceType": "desktop",
        }
    )
    payments.to_csv(folder / "train_transaction.csv", index=False)
    identity[rng.random(size) < 0.4].to_csv(folder / "train_identity.csv", index=False)
    return folder


if __name__ == "__main__":
    write(Path(sys.argv[1]))
