# Changelog

## 1.0.0 — 2026-12-29
First release of ABRIL-YMaze, the stand-alone Y-maze module of ABRIL (Animal Behavior Real-time Intelligent
Lab-tracker).

**Analysis**
- Same detection, tracking, entry criterion and measures as the Y-maze module of ABRIL, so analyses made with either
  program are directly comparable.
- Entry criterion calibrated against manual counts: the threshold (0.577·hw + 1.52·b) corresponds to the whole body
  excluding the tail inside the arm (≈ four-paws rule).
- Spontaneous alternation, SAP/AAR/SAR triplets, turn bias, turn-corrected alternation (IACG), exploration strategy,
  arm use, locomotion and posture.
- Rearings, peeks without entering, head sweeps, stretched postures, nose path, nose exploration while still and body
  length are labelled as unvalidated estimates (measure names, glossary, figure captions and a note in the individual
  PDF): they are inferred from the top-view silhouette with heuristic thresholds or from the detected nose, head and
  tail, and have not been compared with a human observer.

**Reports**
- Individual reports (one folder per animal) and a global report laid out as a pivot table, each with raw-data Excel,
  figures and PDF report.
- «Figures available and examples» panel: each global and individual figure has a tick box, an example image (click
  to enlarge) and a short description; only the chosen figures are generated. Examples drawn from demonstration data,
  in English and Spanish.
- The figures chosen for the global report are also drawn for each animal in the individual reports, with one bar or
  panel per test (measures, triplets, turn bias, entry sequences, course per minute, arm use, heat maps, trajectories,
  locomotion, posture, strategy and first arm), so that the tests of an animal can be compared.
- Individual PDF report: contents list; summary of the animal's tests in chronological order; one section per test,
  starting on a new page with a banner («Test 2 of 6 · month 1 · date»), a sheet with the video, date,
  quality-control note and main results, and its figures; PDF bookmarks for every section; notes at the end.
- Group trajectories and heat maps drawn with the same style as the individual ones.
- Progress window while the reports are generated (step, figure or animal and percentage), with a «Cancel» button
  that stops at the next step and keeps the files already saved; at 100 % it closes and the reports folder opens.
- Individual reports of 3 or more animals are generated several at a time in separate processes (all the cores up to 4,
  one core free above that, at most 6).
- Figures inside the PDF reports are stored at 200 dpi (JPEG), so the reports are about half the size; the PNG files in
  «graficos» keep their full resolution.
- «Entry sequences» with more than 60 tests is drawn as a compact image of fixed height, ordered and separated by group,
  so that global reports with hundreds or thousands of tests stay fast and legible.
- Apparatus detections saved by the earlier ABRIL program with the same algorithm are reused, so existing sessions are
  not detected again.
- Figures in a classic publication style (GraphPad Prism-like): black axes with outward ticks, no grid, Arial, bars with
  black outline, mean ± SEM with caps and one point per animal; groups and tests coloured with the viridis palette of
  the trajectory maps (in chronological order for the tests of an animal). Arm colours (A, B, C) are kept.

**Interface**
- English or Spanish, selectable in the sidebar and on the start screen (applied after a restart). The analysis log,
  Excel workbooks, figures and PDF reports follow the chosen language; sessions, internal keys and results are
  identical in both.
- «?» help buttons next to each control or section title.
- ABRIL-YMaze logo and Y-maze desktop icon.

**Installation and distribution**
- `INSTALAR.bat` finds any installed Python 3.10 or later (3.12 preferred), falls back to compatible library versions
  (`requirements-compat.txt`) when the exact ones are not available, and creates a desktop shortcut.
- Windows executable built with PyInstaller (GitHub Actions workflow and `packaging/BUILD_EXE.bat`).
- Licensed under the GNU GPL v3 or later, with additional terms under section 7 (preserve the author notice; modified
  versions marked as changed; no trademark rights to the ABRIL names and logos).
