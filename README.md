# Terra

One command deck for every system run by **Terra Hunter 01**:

- **MIDAS**: Solana memecoin bot, crypto trend book and the NASDAQ/ASX stock book (all paper)
- **GOLDBRAIN**: XAU/USD engine on an MT5 demo account
- **AI Skills Lab**: [ai-skills-lab-ar26.web.app](https://ai-skills-lab-ar26.web.app)

Live status, equity curve, trades, Shariah screen results and a merged activity feed. It's animated (rain, a tilting and scanning portrait, number counters, a self-drawing chart) and interactive (jump cards, sortable and filterable tables, chart readouts, keyboard shortcuts `1`–`6`, `R`, `T`, `?`).

## Two modes

| Where | Data |
|---|---|
| `python server.py` → http://127.0.0.1:7777 | **Live**, refreshed every 15 s from the local systems. Localhost only. |
| GitHub Pages | **Demo**: `demo.json`, synthetic numbers. No real figure ever leaves the machine. |

Add `?demo` to the local URL to preview the public version.

## Run

```
start_terra.bat        (or: python server.py)
```

Python 3.10+, standard library only. MIDAS must be running on :8080 and GOLDBRAIN's console on :5000. If one is down, its card says so.

All trading shown is simulated. Nothing here is financial advice.
