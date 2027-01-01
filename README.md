# Plánování směn v malé nemocnici

Konzolová aplikace, která paralelně hledá přípustné rozpisy denních a nočních služeb lékařů podle pravidel v konfiguračním souboru.

Autor: Oliver Pecka, SPŠE Ječná, školní projekt do PV 2026/2027. Vytvořeno s pomocí AI (Claude). Úplná dokumentace: [doc/documentation.md](doc/documentation.md)

## Spuštění

Je potřeba Python 3.8 nebo novější. Nic dalšího se neinstaluje.

- Windows: dvojklik na `bin\run.bat`
- jinak ve složce projektu: `python src/main.py`

## Základní použití

```
> load config/vo1.json
> start
> show 1
> quit
```

| Příkaz | Co udělá |
|---|---|
| `load SOUBOR` | vybere a zkontroluje konfigurační soubor |
| `start` | znovu načte soubor a zahájí hledání |
| `status` | stav výpočtu a činnost každého pracovníka |
| `pause` / `resume` | pozastaví / obnoví výpočet |
| `restart` | ukončí výpočet, znovu načte soubor a začne od začátku |
| `quit` | ukončí celou aplikaci včetně všech procesů |
| `show N` | zobrazí nalezený rozpis číslo N |
| `substitute N DEN SMĚNA LÉKAŘ` | kdo může v rozpisu N zaskočit, např. `substitute 1 3 night Adam` |
| `log` / `log N` | seznam běhů / co dělala vlákna a procesy v běhu N |
| `help` | seznam příkazů |

Změna zadání za běhu: uprav a ulož soubor JSON a napiš `restart`. Pokud je v souboru chyba, aplikace ji vypíše a původní výpočet běží dál.

Nalezené rozpisy jsou i v souboru `runs/<běh>/schedules.csv`, který jde otevřít v Excelu.

## Konfigurace

Jeden soubor JSON popisuje jednu situaci. Nejrychlejší je zkopírovat některý ze složky `config` a upravit ho. Všechny položky, filtry a tabulka převodu vět na pravidla jsou v [kapitole 7 dokumentace](doc/documentation.md#7-konfigurace).

## Testy

```
python -m unittest discover -s test -v
```
