"""Overlay existing PEEK experimental exports without fitting each thickness.

Run: python3 plot_peek_dimensionless.py
Time scaling: tau = (t / t50_ref) * (L_ref / L)**2.
This is dimensionless without assuming a diffusion coefficient. All curves
share the 1 mm reference time. No theoretical curve is fitted here.
"""
from pathlib import Path
import json
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

BASE = Path(__file__).resolve().parent
OUT = BASE / "comparison_results" / "peek_dimensionless_RE"
# RE experimental exports selected by filename; dates checked against CSV timestamps.
DATASETS = [
    (1.0, "2026-10-30", "PEEK_1mm_RFL_RE", "#0072B2", "-"),
    (2.0, "2026-10-20", "PEEK_2mm_RE", "#D55E00", "--"),
    (3.0, "2026-11-04", "PEEK_3mm_RFL_RE", "#009E73", "-."),
]


def crossing(t, y, level=0.5):
    indices = np.flatnonzero((y[:-1] < level) & (y[1:] >= level))
    if not len(indices):
        raise ValueError("No upward 50% crossing in exported curve")
    i = indices[0]
    return float(t[i] + (level-y[i])*(t[i+1]-t[i])/(y[i+1]-y[i]))


def main():
    OUT.mkdir(exist_ok=True, parents=True)
    prepared, metadata = [], []
    for thickness, date, stem, color, style in DATASETS:
        source = BASE / "comparison_results" / f"{stem}_mse2600_filtered.csv"
        df = pd.read_csv(source)
        t = df.time_s.to_numpy(float)
        y = df.normalized.to_numpy(float)
        if not (np.isfinite(t).all() and np.isfinite(y).all()
                and np.all(np.diff(t) > 0) and np.all(t >= 0)):
            raise ValueError(f"Invalid time or normalized signal: {source}")
        # Long measurements may continue past midnight; date labels denote start.
        if not str(df.pc_datetime.iloc[0]).startswith(date):
            raise ValueError(f"Unexpected measurement date: {source}")
        ref = float((df.q_smooth_Pa_m3_s / df.normalized).median())
        np.testing.assert_allclose(y, df.q_smooth_Pa_m3_s / ref)
        onset = float((df.elapsed_s-df.time_s).median())
        np.testing.assert_allclose(df.elapsed_s-df.time_s, onset)
        t50 = crossing(t, y)
        prepared.append((thickness, date, df, color, style))
        metadata.append(dict(thickness_mm=thickness, date=date,
                             source=str(source.relative_to(BASE)), rows=len(df),
                             onset_elapsed_s=onset, flow_reference_Pa_m3_s=ref,
                             t50_s=t50, t50_over_L2_s_mm2=t50/thickness**2))
    reference_time = metadata[0]["t50_s"]
    reference_thickness = DATASETS[0][0]
    exported = []
    for (thickness, date, df, color, style), meta in zip(prepared, metadata):
        df = df.copy()
        df["t_over_L2_s_mm2"] = df.time_s / thickness**2
        df["tau"] = df.time_s/reference_time*(reference_thickness/thickness)**2
        df["thickness_mm"] = thickness
        df["measurement_date"] = date
        meta["tau50"] = meta["t50_s"]/reference_time*(reference_thickness/thickness)**2
        exported.append(df[["measurement_date", "thickness_mm", "time_s",
                            "q_smooth_Pa_m3_s", "normalized", "t_over_L2_s_mm2", "tau"]])
    data = pd.concat(exported, ignore_index=True)
    data.to_csv(OUT / "PEEK_dimensionless_data.csv", index=False)
    pd.DataFrame(metadata).to_csv(OUT / "PEEK_dimensionless_summary.csv", index=False)
    plt.rcParams.update({"font.size": 12, "axes.labelsize": 14})
    fig, axes = plt.subplots(1, 3, figsize=(18, 5.6), layout="constrained")
    columns = ["time_s", "tau", "tau"]
    for ax, column in zip(axes, columns):
        for (thickness, date, _, color, style), df in zip(prepared, exported):
            ax.plot(df[column], df.normalized, color=color, ls=style, lw=1.8,
                    label=f"{thickness:g} mm | {date}")
        ax.axhline(0.5, color="0.6", lw=0.8, ls=":")
        ax.axhline(1, color="0.6", lw=0.8, ls=":")
        ax.set_ylim(-0.03, max(1.12, float(data.normalized.max())*1.03))
        ax.grid(alpha=0.2)
        ax.set_ylabel(r"Normalized flow $Q(t)/Q_{ref}$ [-]")
        ax.legend(fontsize=10, loc="lower right")
    axes[0].set(xlabel="Time from stored onset [s]", title="Before thickness scaling",
                xlim=(0, data.time_s.max()))
    label = r"Dimensionless time $\tau=(t/t_{50,ref})(L_{ref}/L)^2$ [-]"
    axes[1].set(xlabel=label, title="Thickness-scaled overlay (full record)",
                xlim=(0, data.tau.max()))
    axes[2].set(xlabel=label, title="Thickness-scaled overlay (early response)", xlim=(0, 3))
    fig.suptitle("PEEK RE experimental permeation | 1, 2 and 3 mm", fontsize=18)
    fig.supxlabel(f"Shared reference: L_ref = 1 mm, t50_ref = {reference_time:.2f} s. "
                  "Stored end-value normalization; no baseline correction.\n"
                  "Stored onset times retained; end values are not independently verified steady states.",
                  fontsize=10)
    for suffix in ["png", "pdf"]:
        fig.savefig(OUT / f"PEEK_dimensionless_comparison.{suffix}", dpi=220)
    plt.close(fig)
    notes = dict(reference_time_s=reference_time, reference_thickness_mm=reference_thickness,
                 definition="tau=(t/t50_ref)*(L_ref/L)^2; normalized=stored Q/Q_ref",
                 assumptions=["Uses existing smoothed exports, no additional smoothing or fitting",
                              "Stored zero times are retained, not independently confirmed He onset",
                              "No background subtraction in selected legacy exports",
                              "End-value references are not proven steady states",
                              "Identical temperature/pressure/material state not established",
                              "RE series only; July measurements excluded",
                              "2 mm identity follows PEEK_2mm_RE filename; its legacy summary heading says PP 3 mm"],
                 datasets=metadata)
    (OUT / "PEEK_dimensionless_provenance.json").write_text(json.dumps(notes, indent=2)+"\n")
    print(pd.DataFrame(metadata)[["thickness_mm", "date", "t50_s", "tau50"]].to_string(index=False))
    print(f"Saved: {OUT}")


if __name__ == "__main__":
    main()
