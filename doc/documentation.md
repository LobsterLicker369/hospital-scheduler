# Plánování směn v malé nemocnici – dokumentace

| | |
|---|---|
| Autor | Oliver Pecka |
| Kontakt | pecka@spsejecna.cz |
| Škola | SPŠE Ječná, Praha |
| Předmět | PV, třída C4, 2026/2027 |
| Datum vypracování | prosinec 2026 |
| Verze | 1.0 |

Jedná se o školní projekt. S tvorbou kódu a dokumentace pomohla AI, ale za obsah plně odpovídá autor. Totéž platí pro soubory ve složce `config`, do kterých JSON neumožňuje napsat komentář s autorem; jejich obsah vychází z ukázek v zadání.

## 1. Specifikace požadavků

Zadání: „I. Plánování směn v malé nemocnici“, kurz PV C4abc 2026/2027.

| Č. | Požadavek | Kde je splněn |
|---|---|---|
| P1 | Fyzicky paralelní hledání přípustných rozpisů denních a nočních služeb | procesy, `solver.py` |
| P2 | Použitelnost pro různé nemocnice, lékaře, kvalifikace a pravidla | soubor JSON, `problem.py`, `rules.py` |
| P3 | Nastavení před výpočtem včetně počtu procesů | `workers`, `load` |
| P4 | Režimy BEZ OMEZENÍ, LIMIT N, TIMEOUT X | `mode` |
| P5 | Po spuštění se čeká na pokyn uživatele | `main.py` |
| P6 | Ovládání za běhu: start, stav, pauza, obnovení, restart, ukončení | příkazy `start`, `status`, `pause`, `resume`, `restart`, `quit` |
| P7 | Záznam činnosti vláken a procesů použitelný i po poruše | `journal.py`, příkaz `log` |
| P8 | Žádná práce dvakrát, žádné zaseknutí | kapitola 4 |
| P9 | Změna požadavků během výpočtu | úprava souboru a `restart` |
| P10 | Něco navíc | `substitute` – kdo může zaskočit za chybějícího lékaře |

```mermaid
flowchart LR
    user((Uživatel))
    user --> load([Načíst konfiguraci])
    user --> start([Zahájit / restartovat hledání])
    user --> status([Zobrazit stav pracovníků])
    user --> pause([Pozastavit a obnovit])
    user --> show([Zobrazit rozpis])
    user --> substitute([Najít záskok])
    user --> log([Zpětně prohlédnout běh])
    user --> quit([Ukončit aplikaci])
```

## 2. Architektura

| Soubor | Odpovědnost |
|---|---|
| `src/main.py` | konzole, příkazy uživatele |
| `src/coordinator.py` | spuštění, řízení a sledování procesů, ukládání výsledků |
| `src/solver.py` | rozdělení práce, sdílené prostředky, výpočetní proces |
| `src/problem.py` | načtení a kontrola konfigurace, možné týmy, hledání rozporů |
| `src/rules.py` | jednotlivá pravidla |
| `src/journal.py` | záznam činnosti |

```mermaid
classDiagram
    Console --> Run : řídí
    Run --> Problem
    Run --> Shared : vytváří
    Run --> Journal
    Run ..> Worker : spouští v procesech
    Worker --> Problem
    Worker --> Shared
    Worker --> Journal
    Problem *-- Rule
    Rule <|-- Unavailable
    Rule <|-- Qualification
    Rule <|-- NotTogether
    Rule <|-- OnlyWith
    Rule <|-- ShiftCount
    Rule <|-- ForbiddenSequence
    Rule <|-- Preference
    class Rule {
        team_only
        doctors
        slots
        allows(schedule, slot)
        allows_team(team)
    }
    class Problem {
        slots
        candidates
        order
        broken_rules(schedule)
        find_contradiction()
    }
    class Run {
        pause()
        resume()
        stop(reason)
        status()
    }
    class Worker {
        take_task()
        search(depth)
        report()
        obey_signals()
    }
```

Návrhové vzory:

- **Strategy** – každé pravidlo je třída se stejnou metodou `allows`. Hledání neví, jaká pravidla existují.
- **Factory** – slovník `RULE_TYPES` vytváří pravidlo podle názvu v konfiguraci. Nové pravidlo znamená novou třídu a jeden řádek ve slovníku.
- **Producer–consumer** – pracovníci posílají rozpisy do fronty, vlákno monitoru je ukládá.

### Datová reprezentace

Rozpis je seznam, ve kterém má každá služba jednu pozici (den 1 denní, den 1 noční, den 2 denní…). Na pozici je n-tice jmen lékařů, nebo `None`, pokud ještě není rozhodnuto.

## 3. Algoritmus

1. **Možné týmy.** Pro každou službu se předem vytvoří všechny skupiny lékařů, které splňují pravidla týkající se jediné služby (dostupnost, kvalifikace, vztahy).
2. **Hledání rozporů.** Porovná se potřeba lékařů s jejich kapacitou pro den, týden a celé období. Zjevně neřešitelné zadání (například R5X) se tak odhalí hned a i s důvodem.
3. **Pořadí služeb.** Nejdřív se obsazují služby s nejmenším počtem možných týmů, protože slepá ulička se tam ukáže nejdřív.
4. **Prohledávání do hloubky s návratem (backtracking).** Obsadí se jedna služba, ověří se pravidla spojující více služeb (počty, posloupnosti) a pokračuje se další službou. Když žádný tým nevyhovuje, vrátí se o krok zpět.
5. **Pořadí týmů.** Dříve se zkoušejí týmy se splněnými preferencemi, potom týmy s méně vytíženými lékaři. Ovlivňuje to jen to, co se najde dřív, ne kolik rozpisů existuje.

## 4. Paralelní zpracování a synchronizace

Výpočet běží v **procesech**, ne ve vláknech. Standardní Python má zámek GIL, který dovolí v jednom procesu vykonávat kód Pythonu jen jednomu vláknu. Více procesů opravdu počítá současně na více jádrech.

**Rozdělení práce.** Hlavní proces obsadí několik prvních služeb všemi povolenými způsoby. Každý takový začátek rozpisu je jeden úkol. Začátky se liší, takže dva pracovníci nikdy nemohou najít stejný rozpis. Úkolů je alespoň 20krát víc než pracovníků (pokud jich tolik existuje) a každý si bere další, až když dokončí předchozí.

| Prostředek | K čemu slouží | Co by se stalo bez něj |
|---|---|---|
| `Value` se zámkem `next_task` | číslo dalšího volného úkolu | dva pracovníci by mohli vzít stejný úkol |
| `Value` se zámkem `found` | počet nalezených rozpisů | ztracené přičtení a víc než N výsledků v režimu LIMIT N |
| `Event` `go` | pauza; čekající proces nezatěžuje procesor | pracovník by se musel stále dokola ptát |
| `Event` `stop` | konec výpočtu | procesy by šlo ukončit jen násilně |
| `Queue` `results` | předávání rozpisů; omezená velikost brání zaplnění paměti | procesy by si navzájem poškodily soubor |
| `Array` bez zámku | stav pracovníků | zámek není potřeba, každý píše jen na svou pozici |

**Proč se aplikace nezasekne.** Žádný proces nedrží dva zámky najednou, takže nemůže vzniknout kruhové čekání. Zámky se drží jen při čtení a zvýšení čísla. Pozastavené pracovníky příkaz stop nejdřív probudí. Kdo na signál do 2 sekund nereaguje, je ukončen násilně. Každý běh má nové sdílené prostředky, takže se poškozené z minula nepoužijí.

**Signály** se kontrolují 10krát za sekundu, protože ptát se v každém kroku by výpočet zbytečně brzdilo.

**Vlákna hlavního procesu.** Hlavní vlákno čeká na příkazy. Vlákno monitoru sbírá výsledky, měří čas, hlídá pády a konec výpočtu.

**Dva programy najednou** spustit lze. Každý běh má vlastní složku s časem a číslem procesu v názvu, takže si nic nepřepíšou. Jen se dělí o výkon procesoru.

## 5. Běh aplikace

```mermaid
sequenceDiagram
    actor U as Uživatel
    participant C as Hlavní vlákno
    participant M as Vlákno monitoru
    participant W as Výpočetní procesy
    U->>C: start
    C->>C: načte konfiguraci, hledá rozpory, rozdělí úkoly
    C->>W: spustí procesy
    C->>M: spustí monitor
    loop dokud jsou úkoly
        W->>W: vezme si úkol (zámek) a prohledá ho
        W-->>M: nalezený rozpis (fronta)
        M->>M: uloží do CSV
    end
    U->>C: status
    C-->>U: stav každého pracovníka
    U->>C: pause
    C->>W: go.clear()
    U->>C: resume
    C->>W: go.set()
    W-->>M: procesy skončily
    M-->>U: výsledek
```

```mermaid
stateDiagram-v2
    [*] --> Čeká
    Čeká --> Běží : start
    Běží --> Pozastaveno : pause
    Pozastaveno --> Běží : resume
    Běží --> Běží : restart
    Pozastaveno --> Běží : restart
    Běží --> Dokončeno : vše prohledáno, LIMIT, TIMEOUT, rozpor, pád
    Dokončeno --> Běží : start, restart
    Čeká --> [*] : quit
    Běží --> [*] : quit
    Pozastaveno --> [*] : quit
    Dokončeno --> [*] : quit
```

TIMEOUT ukončí výpočet, ne aplikaci, aby bylo možné prohlédnout nalezené rozpisy. Doba pauzy se do limitu nepočítá.

## 6. Rozhraní a závislosti

- Python 3.8 nebo novější.
- Knihovny třetích stran: **žádné**. Používá se jen standardní knihovna (`multiprocessing`, `threading`, `queue`, `json`, `csv`, `itertools`, `unittest` a další). Proto projekt nemá složku `lib`.
- Externí služby, databáze a síťová komunikace: nepoužívají se.

## 7. Konfigurace

Jeden soubor JSON popisuje jednu situaci. Nejrychlejší je zkopírovat některý ze složky `config` a upravit ho.

| Položka | Význam |
|---|---|
| `title` | název situace |
| `start_date` | první den, `"RRRR-MM-DD"` |
| `days` | počet dní, 1 až 366 |
| `workers` | počet výpočetních procesů, 1 až 64, ideálně počet jader procesoru |
| `mode` | `"UNLIMITED"`, `"LIMIT 10"` (počet rozpisů) nebo `"TIMEOUT 30"` (sekundy) |
| `max_saved` | kolik rozpisů se nejvýš uloží (aspoň 1), počítají se vždy všechny; v režimu LIMIT N se uloží všech N |
| `doctors` | `"jméno": ["kvalifikace", ...]`, bez kvalifikace `[]` |
| `staffing` | počty lékařů ve službě (`count`), pozdější řádek přepíše dřívější; bez řádku je počet 0 |
| `rules` | seznam pravidel |

### Filtry

Fungují ve `staffing` i ve všech pravidlech. Vynechaný filtr znamená „vše“, více filtrů platí současně.

| Filtr | Příklad |
|---|---|
| `shifts` | `["day"]`, `["night"]` |
| `weekdays` | `["mon", "tue", "wed", "thu", "fri", "sat", "sun"]` |
| `weeks` | `[1, 2]` – kalendářní týdny od pondělí, první je týden s prvním dnem |
| `days` | `[1, 15]` – pořadí dne v období |
| `doctors` | `["Adam", "Eva"]` – jen v pravidlech, vynechané = všichni |

### Převod vět na pravidla

| Věta | Zápis |
|---|---|
| Na denní službě ve všední dny jsou tři lékaři, jinak dva. | `"staffing": [{"count": 2}, {"shifts": ["day"], "weekdays": ["mon","tue","wed","thu","fri"], "count": 3}]` |
| Na každé službě jsou alespoň dva lékaři, nejvýš tři. | `"staffing": [{"count": [2, 3]}]` – výčet povolených počtů |
| Nikdo nesmí mít víc než jednu službu denně. | `{"type": "shift_count", "per": "day", "max": 1}` |
| David musí mít týdně alespoň dvě služby. | `{"type": "shift_count", "doctors": ["David"], "per": "week", "min": 2}` |
| David má nejvýš osm služeb za celé období. | `{"type": "shift_count", "doctors": ["David"], "per": "period", "max": 8}` |
| Adam nemůže v pondělí a ve středu. | `{"type": "unavailable", "doctors": ["Adam"], "weekdays": ["mon","wed"]}` |
| Cyril může pracovat pouze v noci. | `{"type": "unavailable", "doctors": ["Cyril"], "shifts": ["day"]}` |
| Adam má druhý týden dovolenou. | `{"type": "unavailable", "doctors": ["Adam"], "weeks": [2]}` |
| Na každé službě je alespoň jeden chirurg. | `{"type": "qualification", "qualification": "surgery", "min": 1}` |
| Barbora a Cyril nesmějí sloužit společně. | `{"type": "not_together", "doctors": ["Barbora","Cyril"]}` |
| David slouží jen s Adamem nebo Gabrielou. | `{"type": "only_with", "doctors": ["David"], "partners": ["Adam","Gabriela"]}` |
| Po noční nesmí být další den denní. | `{"type": "forbidden_sequence", "sequence": ["night","day"]}` |
| Po noční má mít aspoň dva dny volno. | dvě pravidla: `{"type": "forbidden_sequence", "sequence": ["night","work"]}` a `{"type": "forbidden_sequence", "sequence": ["night","any","work"]}` |
| Gabriela pracuje nejvýš tři dny za sebou. | `{"type": "forbidden_sequence", "doctors": ["Gabriela"], "sequence": ["work","work","work","work"]}` |
| Ivan preferuje noční, ale není to závazné. | `{"type": "preference", "doctors": ["Ivan"], "shifts": ["night"]}` |

V `sequence` je jedna položka pro každý po sobě jdoucí den: `day`, `night`, `work` (denní nebo noční) a `any` (cokoli).

Pozor: aplikace sama nepřidává žádné pravidlo. I „nejvýš jedna služba denně“ se musí napsat.

### Instalace, spuštění a použití

Nic se neinstaluje, stačí Python. Na Windows se aplikace spouští souborem `bin\run.bat`, jinak příkazem `python src/main.py` ve složce projektu. Příkazy aplikace popisuje [README.md](../README.md) a příkaz `help`.

## 8. Vstup a výstup dat

**Vstup** – soubor JSON v kódování UTF-8. Všechny hlavní položky z kapitoly 7 jsou povinné. U pravidel je povinný `type`, dále:

| Typ | Povinné | Nepovinné |
|---|---|---|
| `unavailable` | – | `doctors`, filtry |
| `qualification` | `qualification` | `min` (1), filtry |
| `not_together` | – | `doctors`, filtry |
| `only_with` | `partners` | `doctors`, filtry |
| `shift_count` | `per` (`day`, `week`, `period`) | `min` (0), `max` (bez omezení), `doctors`, filtry |
| `forbidden_sequence` | `sequence` | `doctors`, filtry |
| `preference` | – | `doctors`, filtry |

Neznámá položka, jméno nebo hodnota je chyba a soubor se nepoužije.

**Výstup** – složka `runs/<datum_čas_pid>/`:

| Soubor | Obsah |
|---|---|
| `schedules.csv` | rozpisy, oddělovač středník, UTF-8; řádek = rozpis, sloupec = služba |
| `config.json` | kopie použité konfigurace |
| `main_thread.log`, `monitor_thread.log`, `worker_N.log` | záznam činnosti: `čas \| kdo \| pid \| událost` |

Každý záznam se ihned zapisuje až na disk (`fsync`), takže přežije i pád operačního systému. Každé vlákno a proces má vlastní soubor, proto není potřeba zámek. Příkaz `log N` je spojí a seřadí podle času. Běh bez záznamu `RUN FINISHED` je v seznamu označen `RUNNING OR INTERRUPTED`. Každých 10 sekund se zapisuje průběh, takže je vidět, jak daleko se výpočet před poruchou dostal.

## 9. Chybové stavy

| Hlášení | Příčina | Řešení |
|---|---|---|
| `cannot use SOUBOR: ...` | soubor neexistuje, není platný JSON (čárka, závorka, uvozovky), nebo v něm chybí či přebývá hlavní položka | opravit podle textu a porovnat se vzorem v `config` |
| `wrong rule {...}: ...` | chyba ve vypsaném pravidle | opravit podle textu |
| `NO VALID SCHEDULE EXISTS` | pravidla nelze splnit | upravit pravidla podle uvedeného důvodu |
| `a worker crashed` | proces spadl nebo ho někdo ukončil | příkaz `log`, potom `start` |
| `there is no schedule with this number`, `there is nothing with this number` | číslo rozpisu, dne nebo běhu neexistuje | zvolit jiné číslo |

## 10. Rozporná a neetická pravidla

Rozporná pravidla aplikace hledá před výpočtem (kapacita dne, týdne a období, nedosažitelná minima). Ostatní rozpory odhalí až prohledání všech možností.

Etiku aplikace neposuzuje a nic sama nepřidává. Bez pravidel o odpočinku klidně vytvoří rozpis, ve kterém lékař slouží 24 hodin v kuse. Za zadání pravidel odpovídá uživatel. Pravidla jsou podle zadání modelová a nemusí odpovídat zákoníku práce.

## 11. Testování a ověření

Testy jsou v `test/test_planner.py`, celkem 15. Všechny prošly na Linuxu (Python 3.8 a 3.13) i s verzí Pythonu 3.12 pro Windows v prostředí Wine, kde byl vyzkoušen také soubor `run.bat`.

| Situace | Výsledek | Ověření |
|---|---|---|
| VO1 | 4 rozpisy | ručně: každý den 2 možnosti, 2 × 2 = 4 |
| VT2 | rozpis existuje, celkem 4 066 278 | stejná pravidla ověřena na zkrácené variantě (další řádek) |
| VT2 zkrácené na 4 dny | shoda | hrubá síla přes všech 5⁸ kombinací, porovnány i samotné rozpisy |
| VU3 | 10 různých rozpisů | zkrácená varianta na 2 dny porovnána s hrubou silou |
| O4V | 1 rozpis | každé pravidlo zkontrolováno na hotovém rozpisu |
| R5X | rozpis neexistuje | v pátek jsou 4 místa, ale jen 2 dostupní lékaři |

Dále se testuje: přesný počet v režimu LIMIT, konec při TIMEOUT, pauza a obnovení, ukončení během pauzy, pád pracovníka, úplnost záznamu a odmítnutí chybných konfigurací. Ručně byly na Windows s Pythonem 3.12 přes `bin\run.bat`, bez vývojového prostředí, vyzkoušeny všechny ukázky z tabulky, pauza, obnovení a restart, změna zadání, chybný soubor při běžícím výpočtu, násilné ukončení pracovníka i celé aplikace, čtení záznamu přerušeného běhu, běh dvou aplikací najednou, `substitute` a `quit`. Úplné prohledání VT2 trvalo 23 s, při dvou aplikacích najednou 32 s. Na Linuxu bylo navíc ověřeno, že se pracovníci po násilném ukončení hlavního procesu sami ukončí.

**Splnění požadavků:** P1 až P10 jsou splněny.

## 12. Verze, známé chyby a omezení

| Verze | Datum | Změny |
|---|---|---|
| 1.0 | prosinec 2026 | první verze |

- Počet možností roste exponenciálně. Projít miliardy rozpisů trvá hodiny, pro takové zadání je vhodný LIMIT nebo TIMEOUT.
- Neřešitelné zadání, které neodhalí kontrola kapacity, se může prohledávat velmi dlouho.
- LIMIT N může při každém spuštění vrátit jiné rozpisy, protože záleží na tom, který pracovník je rychlejší.
- Preference jen ovlivňují pořadí hledání. Nalezený rozpis je nemusí splňovat nejlépe, jak to jde.
- Nejde zapsat pravidlo typu „buď, anebo“ (například volná aspoň jedna sobota). Vyžaduje novou třídu v `rules.py`.
- Aplikace nezná služby před začátkem období, například noční z předchozího dne.
- Přerušený výpočet nelze po pádu obnovit, začíná se znovu.
- Uloží se jen prvních `max_saved` rozpisů, ostatní se jen spočítají.
- Když úkoly dojdou, část pracovníků na konci čeká na dokončení posledních úkolů.
- Pokud je proces násilně ukončen přesně během zápisu do fronty, monitor může zůstat čekat. Řešením je `restart` nebo `quit`.

## 13. Právní a licenční informace

© 2026 Oliver Pecka. Školní projekt, který lze používat a upravovat pro účely výuky na SPŠE Ječná. Python je šířen pod licencí PSF, jiný cizí kód ani grafiku projekt neobsahuje. Jména lékařů v ukázkách pocházejí ze zadání a jsou smyšlená.
