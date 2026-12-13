# Terra

One command deck for every system run by **Terra Hunter 01**:

- **MIDAS**: Solana memecoin bot, crypto trend book and the NASDAQ/ASX stock book (all paper)
- **GOLDBRAIN**: XAU/USD engine on an MT5 demo account
- **AI Skills Lab**: [ai-skills-lab-ar26.web.app](https://ai-skills-lab-ar26.web.app)

Live status, equity curve, trades, Shariah screen results and a merged activity feed. It's animated (rain, a tilting and scanning portrait, number counters, a self-drawing chart) and interactive (jump cards, sortable and filterable tables, chart readouts, keyboard shortcuts `1`–`6`, `R`, `T`, `?`).

## Three modes

| Where | Data |
|---|---|
| `python server.py` → http://127.0.0.1:7777 | **Live**, refreshed every 15 s. Access code required. |
| GitHub Pages, with snapshots on | **Real numbers, encrypted.** Every 5 minutes the laptop seals a snapshot with AES-256-GCM (key = PBKDF2-SHA256 of your passphrase, 600,000 rounds) and force-pushes it to the `data` branch. The page decrypts it in your browser. Anyone without the passphrase sees only ciphertext. |
| GitHub Pages, no snapshot yet / `?demo` | **Demo**: `demo.json`, synthetic numbers. |

## Run

```
start_terra.bat        (or: python server.py)
```

**Access code.** On first start the console asks you to choose a code (4+ characters, typed twice). Only a salted PBKDF2 hash is stored, in `terra.secret.json`, which git ignores. Change it any time with `python server.py --set-code`. The live data endpoint answers only to an unlocked session. Five wrong tries block entry for 60 seconds, and the deck relocks after 10 idle minutes or when you press `L`. The public demo has no lock because it holds no real data.

**Publish passphrase.** On first start the console also asks for a publish passphrase (12+ characters; four random words is ideal). It unlocks the real numbers on the GitHub site. The encrypted file is public, so a long passphrase is what keeps it private. Only a key derived from it is stored, in `terra.publish.json` (git-ignored). Change it with `python server.py --set-publish-code`. Run with `--no-publish` to keep everything local. Snapshots only go up while Terra is running, and the site warns when the latest one is over 20 minutes old.

Python 3.10+, standard library only. MIDAS must be running on :8080 and GOLDBRAIN's console on :5000. If one is down, its card says so.

All trading shown is simulated. Nothing here is financial advice.
