# ABRIL-YMaze 1.0.0

Automated scoring of spontaneous alternation in the mouse Y-maze.
ABRIL-YMaze is the frozen, stand-alone release of the Y-maze module of **ABRIL** (Animal Behavior Real-time
Intelligent Lab-tracker), developed by Humberto Martínez-Orozco.

*Español: más abajo.*

## What it does

For each video (one mouse per video, top-down camera) ABRIL-YMaze:

1. **Detects the maze**: centre, arm directions, corridor half-width `hw` and arm lengths are fitted on a
   mouse-free background image and checked against the mouse's own track. The fitted maze can be reviewed and
   corrected by hand in *Detección y validación*.
2. **Tracks the mouse** by background subtraction (per-pixel 85th-percentile background, threshold 30 % of the
   median sawdust grey level, largest connected component after morphological opening), analysing every second
   frame (30 samples s⁻¹ for a 60-fps video), plus nose, head, body centre and tail points.
3. **Starts the test** 0.5 s after the experimenter's hand leaves the field and analyses a fixed window
   (180 s by default).
4. **Scores arm entries**: an entry is recorded when the centroid, projected onto the arm axis, passes the arm
   mouth (`hw/√3 = 0.577·hw`, the side of the central triangle) by `1.52·b`, where `b` is the square root of the
   median body area of that mouse in that video. At that moment the whole body except the tail is inside the
   arm, which is equivalent to the four-paws rule. The animal leaves the arm when its centroid returns to within
   `0.24·b` of the centre along that arm's axis.
5. **Reports** the arm-entry sequence, total entries, spontaneous alternations and % alternation
   (`alternations / (entries − 2) × 100`), SAP/AAR/SAR triplets, turn bias and the turn-corrected alternation
   index (IACG), locomotion, immobility and body-posture measures. Excel workbooks, figures, heat maps and PDF
   reports are generated from the *Reportes* tab.

ABRIL-YMaze 1.0.0 uses the same detection and scoring code as the Y-maze module of ABRIL (from which it was
derived), so analyses made with either program are directly comparable. See [`docs/METHOD.md`](docs/METHOD.md) for the full definitions.

## Install

**Windows executable (no Python needed).** Download `ABRIL-YMaze_v1.0.0_windows.zip` from the
[Releases](../../releases) page, unzip it and run `ABRIL-YMaze\ABRIL-YMaze.exe`.

**From source (Windows, macOS, Linux; Python 3.12).**

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt      # Windows: .venv\Scripts\pip install -r requirements.txt
.venv/bin/python ABRIL_YMaze.pyw                # graphical interface
.venv/bin/python ABRIL_YMaze.pyw VIDEO_FOLDER --duracion 180    # command line
```

On Windows, `INSTALAR.bat` does the same and creates a desktop shortcut.

**Build the executable yourself.** `packaging\BUILD_EXE.bat` (Windows) builds `dist\ABRIL-YMaze\ABRIL-YMaze.exe`
with PyInstaller. Pushing a tag `v*` to GitHub runs the same build in GitHub Actions and attaches the zip to the
release.

## Use

1. *New session* → Y-maze; add folders or videos.
2. *Detection and validation*: check the detected maze for each sample, correct it if needed, enter the animal data
   and validate.
3. *Videos and analysis*: set the arm length (cm), the analysis window and start the analysis.
4. *Reports*: individual and global Excel workbooks, figures and PDF reports.

## Reports and figures

In **Reports**, tick the animals or tests and generate individual reports (one folder per animal) or a global report laid
out as a pivot table. The panel **Figures available and examples** lists every figure with an example image and a short
description; tick the ones you want. The figures ticked in the global list are drawn for the global report (one group per
combination of rows and columns) and also for each animal in the individual reports, with one bar or panel per test, so
that the tests of an animal (e.g. one per treatment month) can be compared. The individual PDF report has a summary of
the animal and one section per test, each starting on a new page.

## Language (English / Spanish)

The interface, the analysis log and the generated Excel workbooks, figures and PDF reports are available in English
and Spanish. Choose the language in the sidebar (**Idioma · Language**) or on the start screen; the program offers to
restart so that the change takes effect. The first time, the language follows that of the operating system.
The choice is saved with the other preferences (`%APPDATA%\ABRIL\preferencias.json`, key `idioma`); the environment
variable `ABRIL_IDIOMA=en` or `es` overrides it for one run.

Only what is shown is translated. Sessions, internal keys, the raw-data CSV files of each video and the
measurement code are the same in both languages, so a session can be opened and analysed in either one and the
numbers are identical. The English texts are in `abril_ymaze_app/abril_idioma_en.json`; a text without a
translation is shown in Spanish. Codes inside the data (turns D/I/M = right/left/same arm; triplet strings S/a/r)
are kept as in ABRIL and explained in the glossary.

## Tests

```bash
pip install pytest
python -m pytest -q tests
```

## Scientific basis

The entry criterion is equivalent to the four-paws rule of manual scoring (Wall and Messier, 2002; Kraeuter et al.,
2019); % alternation and the SAP/AAR/SAR triplet classes follow Wall and Messier (2000, 2002); the turn-corrected
index is motivated by Bak et al. (2017); group summaries use one value per animal (Lazic, 2010). Definitions,
differences from the cited works and the full reference list with DOIs are in [`docs/METHOD.md`](docs/METHOD.md).

## Citation

Please cite the archived release of the version you used; its DOI is on the Zenodo record linked from the
[Releases](../../releases) page (GitHub's «Cite this repository» uses `CITATION.cff`):

> Martínez-Orozco H. (2026). ABRIL-YMaze: automated spontaneous-alternation analysis for the mouse Y-maze
> (version 1.0.0). Zenodo.

## License

[GNU GPL v3 or later](https://www.gnu.org/licenses/gpl-3.0.html) (see `LICENSE`). ABRIL-YMaze is free and
open-source software: you may use, study, modify and share it. Modified versions must keep the author's copyright
notice, be marked as changed and be distributed with their source code under the same license. The names "ABRIL"
and "ABRIL-YMaze" and the ABRIL logos are not licensed (GPL v3, section 7(e)): modified versions must use another
name. The bundled Sun Valley ttk theme (`abril_ymaze_app/sv_ttk`) keeps its own MIT license.

---

## Español

ABRIL-YMaze es la versión congelada e independiente del módulo de **Laberinto en Y** de ABRIL. Detecta el aparato
y al ratón en cada video, cuenta las entradas a los brazos con el criterio calibrado (cuerpo completo sin la cola
dentro del brazo, equivalente a las cuatro patas) y calcula el % de alternancia espontánea, el sesgo de giro, el
IACG y la locomoción. ABRIL-YMaze 1.0.0 usa el mismo código de detección y medición que el módulo de laberinto en Y de ABRIL, por lo que los análisis hechos con ambos programas son comparables.

La interfaz, el registro del análisis y los Excel, gráficos e informes PDF están en español o en inglés: elija el
idioma en la barra lateral (**Idioma · Language**) o en la pantalla de inicio; el programa ofrece reiniciarse para
aplicarlo. Las sesiones y los resultados son los mismos en ambos idiomas.

- **Ejecutable:** descargue `ABRIL-YMaze_v1.0.0_windows.zip` en *Releases*, descomprímalo y abra
  `ABRIL-YMaze.exe`.
- **Desde el código:** ejecute `INSTALAR.bat` (Windows; usa Python 3.12 si está instalado, o cualquier Python 3.10 o posterior) o siga las instrucciones de arriba.
- **Compilar el ejecutable:** `packaging\BUILD_EXE.bat`.

### Bases científicas y cita

El criterio de entrada equivale a la regla de las cuatro patas del conteo manual (Wall y Messier, 2002; Kraeuter et al.,
2019); el % de alternancia y las tripletas SAP/AAR/SAR siguen a Wall y Messier (2000, 2002); el IACG se basa en Bak et
al. (2017), y los resúmenes por grupo usan un valor por animal (Lazic, 2010). Las definiciones, las diferencias con los
trabajos citados y las referencias con DOI están en [`docs/METHOD.md`](docs/METHOD.md). Para citar ABRIL-YMaze use el
DOI de Zenodo de la versión utilizada, que aparece en la página de *Releases*.

### Licencia

[GNU GPL v3 o posterior](https://www.gnu.org/licenses/gpl-3.0.html) (archivo `LICENSE`). Es software libre y de código
abierto: puede usarse, estudiarse, modificarse y compartirse. Las versiones modificadas deben conservar el aviso de
autoría, indicar que fueron cambiadas y distribuirse con su código fuente bajo la misma licencia. Los nombres «ABRIL» y
«ABRIL-YMaze» y los logotipos de ABRIL no se licencian: una versión modificada debe usar otro nombre.
