# Terra

One command deck for every system run by **Terra Hunter 01**:

- **MIDAS**: Solana memecoin bot, crypto trend book and the NASDAQ/ASX stock book (all paper)
- **GOLDBRAIN**: XAU/USD engine on an MT5 demo account
- **Paper tests**: forward tests with pretend money. Every `* paper trader` folder beside GOLDBRAIN that writes a `results.json` shows up by itself
- **AI Skills Lab**: [ai-skills-lab-ar26.web.app](https://ai-skills-lab-ar26.web.app)

Live status, equity curve, trades, Shariah screen results and a merged activity feed. It's animated (rain, a tilting and scanning portrait, number counters, a self-drawing chart) and interactive (a drop-down menu, one system at a time on a phone, jump cards, sortable and filterable tables, chart readouts, keyboard shortcuts `1`–`8`, `R`, `T`, `?`).

## Three modes

| Where | Data |
|---|---|
| `python server.py` → http://127.0.0.1:7777 | **Live**, refreshed every 15 s. Access code required. |
| GitHub Pages, with snapshots on | **Real numbers, encrypted.** Every 5 minutes the laptop seals a snapshot with AES-256-GCM (key = PBKDF2-SHA256 of your passphrase, 600,000 rounds) and force-pushes it to the `data` branch. The page decrypts it in your browser. Anyone without the passphrase sees only ciphertext. |
| GitHub Pages, no snapshot yet / `?demo` | **Demo**: `demo.json`, synthetic numbers. |

## Notifications on an iPhone

The laptop can send a message to the phone when a paper trade is taken, changes or closes. Add the GitHub Pages site to the Home Screen (iOS 18.4 or newer), open it from its icon, then Menu → Notifications → Turn on. The page shows a code; give it to the laptop once:

```
python push.py <code>
```

Every paper trader can write an `alerts.json` (`{"trade": ["title", "text"]}`). Terra looks every 30 seconds and sends what is new or changed, as long as snapshots are on. Messages are sealed for the phone (Web Push, RFC 8291), so Apple passes them on without being able to read them. The keys stay in `terra.push.json` (git-ignored). `python check_push.py` tests it all without sending anything.

## Run

```
start_terra.bat        (or: python server.py)
```

**Access code.** On first start the console asks you to choose a code (4+ characters, typed twice). Only a salted PBKDF2 hash is stored, in `terra.secret.json`, which git ignores. Change it any time with `python server.py --set-code`. The live data endpoint answers only to an unlocked session. Five wrong tries block entry for 60 seconds, and the deck relocks after 10 idle minutes or when you press `L`. The public demo has no lock because it holds no real data.

**Publish passphrase.** On first start the console also asks for a publish passphrase (9+ characters, not a word or a name). It unlocks the real numbers on the GitHub site. The encrypted file is public, so a long passphrase is what keeps it private. Only a key derived from it is stored, in `terra.publish.json` (git-ignored). Change both codes any time with `reset_codes.bat`. Run with `--no-publish` to keep everything local. Snapshots only go up while Terra is running, and the site warns when the latest one is over 20 minutes old.

Python 3.10+, with `cryptography` and `certifi`; the rest is the standard library. MIDAS must be running on :8080 and GOLDBRAIN's console on :5000. If one is down, its card says so.

All trading shown is simulated. Nothing here is financial advice.
