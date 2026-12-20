# Tracker

Malý lokální nástroj pro sledování toho, **kolik času trávíš na kterém OS, v jakých aplikacích a na jakých typech aktivit**.

- běží jako malý agent na **Windows / macOS / Linuxu** (X11 i Wayland)
- každých pár sekund zaznamená aktivní aplikaci, titulek okna a idle čas
- ukládá data lokálně do **SQLite**
- umí **CLI report** i jednoduchý **web dashboard**
- umí `merge` více DB (hodí se, když máš každý OS zvlášť a sdílíš složku / syncthing)

> Cíl projektu: jednoduchý, malý, rozšiřitelný GitHub projekt. Ne cloud, ne telemetrie.

## Jak to funguje

1. Na každém OS běží agent `tracker run`.
2. Agent vzorkuje aktivní okno každých `N` sekund (default 5 s).
3. Pokud jsi idle déle než práh (default 120 s), čas se počítá jako idle.
4. Záznamy se zapisují do lokální SQLite DB.
5. `tracker report` nebo `tracker web` ukáže souhrny (per OS / app / kategorie).

## Instalace

```bash
cd tracker
python -m venv .venv
# Linux/macOS
source .venv/bin/activate
# Windows (PowerShell)
# .venv\Scripts\Activate.ps1

pip install -e ".[web]"
```

Minimální závislost: `psutil`. Web dashboard potřebuje `flask` (volitelný extra `web`).

## Použití

### 1) Spusť agenta (foreground)

```bash
tracker run
# nebo
python -m tracker run
```

Užitečné volby:

```bash
tracker run --interval 5 --idle-threshold 120 --db ~/tracker.db
```

### 2) Report v terminálu

```bash
tracker report --since today --by category
tracker report --since week --by app
tracker report --since month --by os
tracker report --since today --by title
```

CSV export:

```bash
tracker report --since week --by app --csv > report.csv
tracker report --since all --csv --out all.csv
```

### 3) Web dashboard

```bash
tracker web --host 127.0.0.1 --port 8787
```

Otevři: http://127.0.0.1:8787

Dashboard čte stejnou SQLite DB a ukazuje souhrny + poslední vzorky.

### 4) Merge DB z více OS

Pokud máš na každém OS vlastní DB (doporučeno), můžeš je sloučit:

```bash
tracker --db ~/merged.db merge /mnt/shared/tracker-linux.db
tracker --db ~/merged.db merge /mnt/shared/tracker-windows.db
tracker report --db ~/merged.db --since week --by os
```

Deduplikace je jednoduchá (podle timestamp+os+app+title+seconds).

## Autostart

```bash
tracker autostart install
tracker autostart status
tracker autostart uninstall
```

- **Linux:** vytvoří `~/.config/systemd/user/tracker.service` a zapne ho (`systemctl --user`)
- **macOS:** vytvoří `~/Library/LaunchAgents/com.user.tracker.plist` a načte ho přes `launchctl`
- **Windows:** vytvoří Scheduled Task `TrackerAgent` (spouštění při přihlášení)

> Na macOS může být potřeba povolit Accessibility permission pro čtení titulku okna. Na Linuxu/Waylandu závisí dostupnost titulku na compositoru.

## Pravidla kategorií

Soubor `rules.default.yaml` mapuje app/titulek na kategorie (`code`, `web`, `chat`, `media`, ...).

Vlastní pravidla můžeš dát do:

- `~/.local/share/tracker/rules.yaml` (Linux)
- `~/Library/Application Support/tracker/rules.yaml` (macOS)
- `%APPDATA%\tracker\rules.yaml` (Windows)

nebo spustit s `--rules /cesta/k/rules.yaml`.

Formát:

```yaml
rules:
  - app: "^(firefox|chrome)$"
    title: "github|localhost"
    category: code
  - app: "^(discord|slack)$"
    category: chat
default_category: other
```

Pravidla se vyhodnocují shora dolů, první shoda vyhrává.

## Podpora OS / backendů

| OS | Backend | App | Titulek okna | Idle | Poznámka |
|---|---|---:|---:|---:|---|
| Windows | Win32 API (`ctypes`) | ano | ano | ano | bez extra závislostí |
| macOS | AppKit/Quartz (`pyobjc`) / osascript | ano | většinou | ano | titulky mohou vyžadovat Accessibility permission |
| Linux X11 | `xprop`/`xdotool` + `xprintidle` | ano | ano | ano | nejjednodušší cesta |
| Linux Wayland (Hyprland) | `hyprctl` | ano | ano | částečně | funguje dobře |
| Linux Wayland (Sway/wlroots) | `swaymsg`/IPC | ano | ano | částečně | funguje dobře |
| Linux Wayland (KDE) | best-effort (`kdotool`/XWayland) | částečně | částečně | částečně | závisí na nástrojích/prostředí |
| Linux Wayland (GNOME) | best-effort (DBus extension) | částečně | částečně | ano (Mutter IdleMonitor) | nativně omezené; pro plná data je potřeba GNOME extension |

## Struktura projektu

```text
tracker/
  tracker/
    backends/      # OS-specifické získávání aktivního okna/idle
    web/           # statický dashboard (Flask šablona + JS/CSS)
    cli.py         # CLI
    core.py        # sampling loop
    storage.py     # SQLite
    rules.py       # kategorizace
    report.py      # report/export
  rules.default.yaml
  pyproject.toml
```

## Omezení (upřímně)

- Na **GNOME Wayland** není standardní API pro aktivní okno; bez extension může být app/title omezené.
- Titulky oken mohou obsahovat citlivé info (názvy dokumentů). Data jsou lokální, ale ber to v potaz.
- `merge` je jednoduchý (bez pokročilého conflict resolution).

## Vývoj

```bash
pip install -e ".[web,dev]"
pytest -q
```

## Licence

MIT
