# Helium Figure Studio

Open `index.html` in a normal browser. No installation, server, or internet connection is needed.

- Pick Thesis, Poster or Slides, then adjust the width and height in mm, font size in pt, and legend placement.
- Zoom affects the screen preview only. The size line below the preview shows the exact exported dimensions and PNG resolution.
- Export PNG for slides or posters, or SVG for a scalable figure. To save PDF, click Print / PDF, choose Save as PDF, and turn off headers/footers if the browser offers them. Confirm the paper size in the print preview; the SVG retains its exact physical dimensions regardless of print settings.
- This is a plotting prototype for the saved PP 3 mm run of 2026-11-24. It does not recompute the baseline, t50, D, or P and does not control the instrument. Abaqus _2 and _22 are variants of the same experiment.

## Data

Data are embedded in the application. In the HTML, the JSON block uses [minutes after He introduction, leak rate in Pa·m³/s, normalized leak rate]. The smoothed experiment comes from `comparison_results/PP_3mm_RFL_22_mse2600_filtered.csv`, which matches the _2 file byte for byte. The two simulation series use their respective `*_comparison_at_sim_times.csv` exports at matched times. The source CSVs were left unchanged.

## Quick check

Open `index.html?selftest` in Chromium and inspect `document.body.dataset.selftest` in Developer Tools. This checks live controls, dimensional independence, and the generated PNG.
