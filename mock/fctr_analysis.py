#!/usr/bin/env python3
"""Simulate and analyze the fictitious FCTR dataset for manuscript review tests.

All measurements are simulated. See README.md for commands and requirements.

Inputs written by `simulate` (and read by `analyze`):
    rnaseq_counts.csv, rnaseq_samples.csv, genes.csv   RNA-seq (Figs 1A, 3A)
    promoters.fa                                       1 kb upstream of TSS (Fig 4B, C)
    qpcr_timecourse.csv                                RT-qPCR Ct values (Fig 1B)
    growth_curves.csv                                  cell counts (Fig 2A, B)
    dose_response.csv                                  72 h cell counts (Fig 2C)
    glycerol.csv                                       intracellular glycerol (Fig 3B)
    chip_qpcr.csv                                      ChIP-qPCR Ct values (Fig 4A)
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd
from scipy import optimize, stats

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

SEED = 20261208
STRAINS = ["WT", "fctr-1", "fctr-2", "fctr-1::FCTR"]
STRAIN_COLORS = {"WT": "#000000", "fctr-1": "#D55E00",
                 "fctr-2": "#E69F00", "fctr-1::FCTR": "#0072B2"}
COND_COLORS = {"control": "#999999", "sorbitol": "#0072B2"}
TF_COLOR = "#009E73"
DEPENDENT_COLOR = "#CC79A7"
MOTIF = "TCACGTGA"          # palindromic, so one strand suffices
PROMOTER_LEN = 1000
Q_CUT, LFC_CUT = 0.05, 1.0


# Simulation

def _nb(rng, mu, alpha):
    """Negative-binomial draws as a gamma-Poisson mixture."""
    shape = 1.0 / alpha
    return rng.poisson(rng.gamma(shape, mu / shape))


def simulate_rnaseq_and_promoters(rng, data: Path):
    n = 8000
    ids: set[str] = set()
    while len(ids) < n:
        ids.add(f"Cre{rng.integers(1, 18):02d}.g{rng.integers(1000, 80000) * 10:06d}")
    ids = list(sorted(ids))
    rng.shuffle(ids)
    symbol = np.array([""] * n, dtype=object)
    symbol[:5] = ["FCTR", "GPD2", "GPD3", "FDG1", "CBLP"]
    is_tf = rng.random(n) < 0.04
    is_tf[0], is_tf[1:5] = True, False

    cat = np.array(["none"] * n, dtype=object)
    cat[0] = "fctr"
    t = np.r_[1:4, 5:47]                 # 45 FCTR targets; index 4 is CBLP
    cat[t] = "target"
    cat[47:747] = "stress"

    base = rng.normal(7.0, 1.8, n)
    base[0], base[4] = 6.5, 11.0
    eff_wt, eff_mut = np.zeros(n), np.zeros(n)
    eff_wt[0] = 4.0
    eff_wt[t] = np.clip(rng.normal(2.8, 0.7, 45), 1.5, None)
    eff_wt[1:4] = [3.5, 3.0, 2.6]
    residual = rng.uniform(0.0, 0.25, 45)
    residual[:3] = 0.1
    eff_mut[t] = eff_wt[t] * residual
    s = slice(47, 747)
    sign = np.where(rng.random(700) < 0.6, 1.0, -1.0)
    e = sign * rng.uniform(0.8, 3.0, 700)
    eff_wt[s] = e
    eff_mut[s] = e * rng.normal(1.0, 0.1, 700)
    tf_other = is_tf.copy()
    tf_other[0] = False
    eff_wt[tf_other] = np.clip(eff_wt[tf_other], -2.5, 2.5)
    eff_mut[tf_other] = np.clip(eff_mut[tf_other], -2.5, 2.5)

    rows, cols = [], {}
    for geno in ["WT", "fctr-1"]:
        for cond in ["control", "sorbitol"]:
            for rep in (1, 2, 3):
                name = f"{geno}_{cond}_{rep}"
                eff = (eff_wt if geno == "WT" else eff_mut) if cond == "sorbitol" else 0.0
                log2mu = base + eff
                if geno == "fctr-1":
                    log2mu = log2mu.copy()
                    log2mu[0] = 0.5          # insertion abolishes the transcript
                sf = rng.uniform(0.75, 1.3)
                mu = sf * 2.0 ** log2mu
                cols[name] = _nb(rng, mu, 0.02 + 1.0 / np.maximum(mu, 1.0))
                rows.append({"sample": name, "genotype": geno,
                             "condition": cond, "replicate": rep})
    counts = pd.DataFrame(cols, index=pd.Index(ids, name="gene_id"))
    counts.to_csv(data / "rnaseq_counts.csv")
    pd.DataFrame(rows).to_csv(data / "rnaseq_samples.csv", index=False)
    pd.DataFrame({"gene_id": ids, "symbol": symbol, "is_tf": is_tf}).to_csv(
        data / "genes.csv", index=False)

    # promoters: GC-rich background (Chlamydomonas ~64 % GC) with planted motifs
    seqs = rng.choice(np.array(list("ACGT")), size=(n, PROMOTER_LEN),
                      p=[0.18, 0.32, 0.32, 0.18])
    plant_p = {"target": 0.75, "stress": 0.08, "fctr": 0.0, "none": 0.0}
    for i in range(n):
        k = 0
        if rng.random() < plant_p[cat[i]]:
            k = 2 if rng.random() < 0.2 else 1
        for _ in range(k):
            centre = int(np.clip(rng.normal(-160, 70), -950, -20))
            start = PROMOTER_LEN + centre - len(MOTIF) // 2
            seqs[i, start:start + len(MOTIF)] = list(MOTIF)
    with open(data / "promoters.fa", "w") as fh:
        for gid, row in zip(ids, seqs):
            s_ = "".join(row)
            fh.write(f">{gid} upstream=-{PROMOTER_LEN}..-1\n")
            for j in range(0, PROMOTER_LEN, 80):
                fh.write(s_[j:j + 80] + "\n")


def simulate_qpcr(rng, data: Path):
    times = [0, 0.25, 0.5, 1, 2, 4, 8]
    rows = []
    for cond in ["control", "sorbitol"]:
        for t in times:
            log2_ind = 5.0 * (1 - np.exp(-t / 0.35)) * np.exp(-t / 5.0) if cond == "sorbitol" else 0.0
            for bio in (1, 2, 3):
                ref = rng.normal(18.2, 0.25)
                ref2 = rng.normal(21.5, 0.25) - 0.97 * log2_ind
                tgt = rng.normal(27.0, 0.25) - log2_ind
                for tech in (1, 2, 3):
                    rows.append({"condition": cond, "time_h": t, "bio_rep": bio, "tech_rep": tech,
                                 "target": "CBLP", "Ct": round(rng.normal(ref, 0.12), 2)})
                    rows.append({"condition": cond, "time_h": t, "bio_rep": bio, "tech_rep": tech,
                                 "target": "UBC8", "Ct": round(rng.normal(ref2, 0.12), 2)})
                    rows.append({"condition": cond, "time_h": t, "bio_rep": bio, "tech_rep": tech,
                                 "target": "FCTR", "Ct": round(rng.normal(tgt, 0.15), 2)})
    pd.DataFrame(rows).to_csv(data / "qpcr_timecourse.csv", index=False)


def _logistic(t, n0, r, k):
    return k / (1 + (k / n0 - 1) * np.exp(-r * t))


def _four_pl(c, top, bottom, log_ic50, hill):
    c = np.asarray(c, float)
    return bottom + (top - bottom) / (1 + (c / 10 ** log_ic50) ** hill)


def simulate_growth(rng, data: Path):
    params = {0: {s: (0.085, 1.1e7) for s in STRAINS},
              200: {"WT": (0.072, 8.0e6), "fctr-1": (0.034, 2.4e6),
                    "fctr-2": (0.038, 2.8e6), "fctr-1::FCTR": (0.068, 7.4e6)}}
    rows = []
    for conc, p in params.items():
        for strain in STRAINS:
            r0, k0 = p[strain]
            for rep in (1, 2, 3):
                r, k = r0 * rng.normal(1, 0.05), k0 * rng.normal(1, 0.05)
                for t in range(0, 97, 12):
                    n_ = _logistic(t, 2e5, r, k) * np.exp(rng.normal(0, 0.08))
                    rows.append({"strain": strain, "sorbitol_mM": conc, "replicate": rep,
                                 "time_h": t, "cells_per_ml": round(n_, -2)})
    pd.DataFrame(rows).to_csv(data / "growth_curves.csv", index=False)

    ic50 = {"WT": 285, "fctr-1": 148, "fctr-2": 160, "fctr-1::FCTR": 270}
    rows = []
    for strain in STRAINS:
        for rep in (1, 2, 3):
            d0 = _logistic(72, 2e5, 0.085, 1.1e7) * rng.normal(1, 0.05)
            for c in [0, 50, 100, 150, 200, 250, 300, 400, 500, 600]:
                rel = _four_pl(c, 1.0, 0.03, np.log10(ic50[strain]), 3.5)
                rows.append({"strain": strain, "sorbitol_mM": c, "replicate": rep,
                             "cells_per_ml_72h": round(d0 * rel * np.exp(rng.normal(0, 0.06)), -2)})
    pd.DataFrame(rows).to_csv(data / "dose_response.csv", index=False)


def simulate_glycerol(rng, data: Path):
    means = {"WT": (2.1, 18.0, 46.0), "fctr-1": (2.0, 7.0, 15.0),
             "fctr-2": (2.2, 8.0, 17.0), "fctr-1::FCTR": (2.0, 16.5, 42.0)}
    rows = []
    for strain, m in means.items():
        for t, mu in zip([0, 1, 4], m):
            for rep in range(1, 5):
                rows.append({"strain": strain, "time_h": t, "replicate": rep,
                             "glycerol_fmol_per_cell": round(mu * np.exp(rng.normal(0, 0.15)), 2)})
    pd.DataFrame(rows).to_csv(data / "glycerol.csv", index=False)


def simulate_chip(rng, data: Path):
    loci = ["GPD2", "GPD3", "FDG1", "CBLP", "intergenic"]
    pct = {("untagged", "sorbitol"): [0.05] * 5,
           ("FCTR-HA", "control"): [0.40, 0.30, 0.25, 0.06, 0.05],
           ("FCTR-HA", "sorbitol"): [2.4, 1.8, 1.2, 0.07, 0.05]}
    rows = []
    for (strain, cond), vals in pct.items():
        for rep in (1, 2, 3):
            for locus, p in zip(loci, vals):
                ct_in = rng.normal(24.0, 0.3)
                ct_ip = ct_in - np.log2(100) - np.log2(p / 100) + rng.normal(0, 0.3)
                rows.append({"strain": strain, "condition": cond, "replicate": rep, "locus": locus,
                             "input_fraction": 0.01, "Ct_input": round(ct_in, 2), "Ct_IP": round(ct_ip, 2)})
    pd.DataFrame(rows).to_csv(data / "chip_qpcr.csv", index=False)


def simulate(data: Path):
    data.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(SEED)
    simulate_rnaseq_and_promoters(rng, data)
    simulate_qpcr(rng, data)
    simulate_growth(rng, data)
    simulate_glycerol(rng, data)
    simulate_chip(rng, data)


# Analysis

def bh(p):
    """Compute Benjamini-Hochberg q-values, preserving NaNs."""
    p = np.asarray(p, float)
    q = np.full_like(p, np.nan)
    ok = ~np.isnan(p)
    q[ok] = stats.false_discovery_control(p[ok], method="bh")
    return q


def analyze_rnaseq(data: Path):
    counts = pd.read_csv(data / "rnaseq_counts.csv", index_col=0)
    meta = pd.read_csv(data / "rnaseq_samples.csv").set_index("sample")
    genes = pd.read_csv(data / "genes.csv", keep_default_na=False).set_index("gene_id")
    counts = counts[meta.index]

    # median-of-ratios size factors (genes with no zero count)
    pos = counts[(counts > 0).all(axis=1)]
    log_geo = np.log(pos).mean(axis=1)
    sf = np.exp(np.log(pos).sub(log_geo, axis=0).median(axis=0))
    norm = counts / sf
    expressed = norm.mean(axis=1) >= 10
    logn = np.log2(norm[expressed] + 1)

    def cols(g, c):
        return meta.index[(meta.genotype == g) & (meta.condition == c)]

    wc, ws, fc, fs = cols("WT", "control"), cols("WT", "sorbitol"), cols("fctr-1", "control"), cols("fctr-1", "sorbitol")
    res = pd.DataFrame(index=logn.index)
    res["symbol"] = genes.loc[res.index, "symbol"]
    res["is_tf"] = genes.loc[res.index, "is_tf"].astype(str).str.lower().eq("true")
    res["base_mean"] = norm.loc[res.index].mean(axis=1)
    # one-way linear model on the four genotype-condition groups: residual
    # variance pooled across all groups (df = 12 - 4 = 8); contrasts tested by t
    groups = [wc, ws, fc, fs]
    ss = sum(((logn[g].sub(logn[g].mean(axis=1), axis=0)) ** 2).sum(axis=1) for g in groups)
    df_ = sum(len(g) for g in groups) - 4
    s2 = ss / df_
    for tag, a, b in [("wt", wc, ws), ("fctr", fc, fs)]:
        lfc = logn[b].mean(axis=1) - logn[a].mean(axis=1)
        p_ = 2 * stats.t.sf(np.abs(lfc / np.sqrt(s2 * (1 / len(a) + 1 / len(b)))), df_)
        res[f"lfc_{tag}"] = lfc
        res[f"p_{tag}"] = p_
        res[f"q_{tag}"] = bh(p_)
    # genotype x condition interaction: difference of differences
    se = np.sqrt(s2 * sum(1 / len(g) for g in groups))
    est = res.lfc_fctr - res.lfc_wt
    res["interaction"] = est
    res["p_int"] = 2 * stats.t.sf(np.abs(est / se), df_)
    res["q_int"] = bh(res.p_int)

    induced = (res.q_wt < Q_CUT) & (res.lfc_wt > LFC_CUT)
    res["wt_sig"] = (res.q_wt < Q_CUT) & (res.lfc_wt.abs() > LFC_CUT)
    res["fctr_dependent"] = (induced & (res.q_int < Q_CUT) & (res.lfc_fctr < 0.5 * res.lfc_wt)
                             & (res.symbol != "FCTR"))
    return res, sf, int(expressed.sum())


def analyze_qpcr(data: Path, reference: str = "CBLP"):
    """Delta-delta Ct of FCTR against one reference gene (CBLP or UBC8)."""
    d = pd.read_csv(data / "qpcr_timecourse.csv")
    m = d.groupby(["condition", "time_h", "bio_rep", "target"]).Ct.mean().unstack("target")
    m["dCt"] = m.FCTR - m[reference]
    calib = m.loc[("control", 0), "dCt"].mean()
    m["log2_fold"] = -(m.dCt - calib)
    m = m.reset_index()
    rows = []
    for t, g in m.groupby("time_h"):
        a = g[g.condition == "control"].log2_fold
        b = g[g.condition == "sorbitol"].log2_fold
        _, p = stats.ttest_ind(b, a, equal_var=False)
        rows.append({"time_h": t, "mean_log2_fold_control": a.mean(), "sd_control": a.std(ddof=1),
                     "mean_log2_fold_sorbitol": b.mean(), "sd_sorbitol": b.std(ddof=1),
                     "fold_sorbitol": 2 ** b.mean(), "p": p})
    summ = pd.DataFrame(rows)
    summ["q"] = bh(summ.p)
    return m, summ


def analyze_growth(data: Path):
    d = pd.read_csv(data / "growth_curves.csv")
    fits = []
    for (strain, conc, rep), g in d.groupby(["strain", "sorbitol_mM", "replicate"]):
        def f(t, n0, r, k):
            return np.log10(_logistic(t, n0, r, k))
        p, _ = optimize.curve_fit(f, g.time_h, np.log10(g.cells_per_ml),
                                  p0=[2e5, 0.07, g.cells_per_ml.max()],
                                  bounds=([1e3, 1e-3, 1e4], [1e7, 1.0, 1e9]), maxfev=20000)
        fits.append({"strain": strain, "sorbitol_mM": conc, "replicate": rep,
                     "N0": p[0], "r_per_h": p[1], "K_cells_per_ml": p[2]})
    fits = pd.DataFrame(fits)
    tests = []
    for conc, g in fits.groupby("sorbitol_mM"):
        samples = [g[g.strain == s].r_per_h.values for s in STRAINS]
        anova = stats.f_oneway(*samples)
        dn = stats.dunnett(*samples[1:], control=samples[0], rng=SEED)
        for s, p in zip(STRAINS[1:], dn.pvalue):
            tests.append({"sorbitol_mM": conc, "strain": s, "vs": "WT",
                          "anova_F": anova.statistic, "anova_p": anova.pvalue, "dunnett_p": p})
    return d, fits, pd.DataFrame(tests)


def analyze_dose(data: Path):
    d = pd.read_csv(data / "dose_response.csv")
    ref = d[d.sorbitol_mM == 0].set_index(["strain", "replicate"]).cells_per_ml_72h
    d["relative_density"] = d.cells_per_ml_72h / ref.loc[list(zip(d.strain, d.replicate))].values
    fits = []
    curves = {}
    for strain in STRAINS:
        g = d[d.strain == strain]
        p, cov = optimize.curve_fit(_four_pl, g.sorbitol_mM, g.relative_density,
                                    p0=[1.0, 0.05, np.log10(250), 3.0],
                                    bounds=([0.5, 0.0, 1.0, 0.5], [1.5, 0.5, 3.5, 15]), maxfev=20000)
        se = np.sqrt(np.diag(cov))
        tcrit = stats.t.ppf(0.975, len(g) - 4)
        fits.append({"strain": strain, "IC50_mM": 10 ** p[2],
                     "IC50_lo95": 10 ** (p[2] - tcrit * se[2]), "IC50_hi95": 10 ** (p[2] + tcrit * se[2]),
                     "hill": p[3], "top": p[0], "bottom": p[1]})
        xs = np.linspace(0, 600, 300)
        curves[strain] = (xs, _four_pl(xs, *p))
    return d, pd.DataFrame(fits), curves


def analyze_glycerol(data: Path):
    d = pd.read_csv(data / "glycerol.csv")
    rows = []
    for t, g in d.groupby("time_h"):
        samples = [g[g.strain == s].glycerol_fmol_per_cell.values for s in STRAINS]
        an = stats.f_oneway(*samples)
        dn = stats.dunnett(*samples[1:], control=samples[0], rng=SEED)
        for s, p in zip(STRAINS[1:], dn.pvalue):
            rows.append({"time_h": t, "strain": s, "vs": "WT", "mean": g[g.strain == s].glycerol_fmol_per_cell.mean(),
                         "wt_mean": samples[0].mean(), "anova_F": an.statistic, "anova_p": an.pvalue,
                         "dunnett_p": p})
    return d, pd.DataFrame(rows)


def analyze_chip(data: Path):
    d = pd.read_csv(data / "chip_qpcr.csv")
    d["Ct_input_adj"] = d.Ct_input - np.log2(1 / d.input_fraction)
    d["pct_input"] = 100 * 2 ** (d.Ct_input_adj - d.Ct_IP)
    d["group"] = d.strain + " " + d.condition
    rows = []
    for locus, g in d.groupby("locus", sort=False):
        lg = np.log10(g.pct_input)
        ha_s = lg[g.group == "FCTR-HA sorbitol"]
        for other in ["untagged sorbitol", "FCTR-HA control"]:
            b = lg[g.group == other]
            _, p = stats.ttest_ind(ha_s, b, equal_var=False)
            rows.append({"locus": locus, "comparison": f"FCTR-HA sorbitol vs {other}",
                         "fold": 10 ** (ha_s.mean() - b.mean()), "p": p})
    t = pd.DataFrame(rows)
    t["q"] = bh(t.p)
    return d, t


def read_fasta(path: Path):
    seqs, name, buf = {}, None, []
    for line in open(path):
        line = line.strip()
        if line.startswith(">"):
            if name:
                seqs[name] = "".join(buf)
            name, buf = line[1:].split()[0], []
        else:
            buf.append(line)
    if name:
        seqs[name] = "".join(buf)
    return seqs


def analyze_motif(data: Path, de: pd.DataFrame):
    seqs = read_fasta(data / "promoters.fa")
    pat = re.compile(f"(?={MOTIF})")  # overlapping matches; motif is palindromic
    hits = {g: [m.start() + len(MOTIF) / 2 - PROMOTER_LEN for m in pat.finditer(seqs[g])] for g in de.index}
    has = pd.Series({g: len(v) > 0 for g, v in hits.items()})
    induced = (de.q_wt < Q_CUT) & (de.lfc_wt > LFC_CUT)
    sets = {"FCTR-dependent": de.index[de.fctr_dependent],
            "FCTR-independent\ninduced": de.index[induced & ~de.fctr_dependent & (de.symbol != "FCTR")],
            "Other expressed": de.index[~induced]}
    rows = []
    for k, idx in sets.items():
        rows.append({"set": k.replace("\n", " "), "n": len(idx), "with_motif": int(has[idx].sum()),
                     "pct": 100 * has[idx].mean()})
    tab = pd.DataFrame(rows)
    a, b = has[sets["FCTR-dependent"]], has[sets["Other expressed"]]
    odds, p = stats.fisher_exact([[a.sum(), (~a).sum()], [b.sum(), (~b).sum()]], alternative="greater")
    a2 = has[sets["FCTR-independent\ninduced"]]
    odds2, p2 = stats.fisher_exact([[a.sum(), (~a).sum()], [a2.sum(), (~a2).sum()]], alternative="greater")
    pos_dep = np.concatenate([hits[g] for g in sets["FCTR-dependent"]] or [np.array([])])
    pos_bg = np.concatenate([hits[g] for g in sets["Other expressed"]] or [np.array([])])
    return tab, sets, {"odds_vs_other": odds, "p_vs_other": p, "odds_vs_independent": odds2,
                       "p_vs_independent": p2}, pos_dep, pos_bg


# Figures

def style():
    plt.rcParams.update({
        "font.size": 9, "axes.titlesize": 9, "axes.labelsize": 9, "legend.fontsize": 8,
        "xtick.labelsize": 7, "ytick.labelsize": 7, "axes.spines.top": False,
        "axes.spines.right": False, "axes.titlelocation": "left", "axes.titleweight": "normal",
        "legend.frameon": False, "xtick.direction": "out", "ytick.direction": "out",
        "savefig.dpi": 400, "savefig.bbox": "tight", "pdf.fonttype": 42, "ps.fonttype": 42,
        "axes.linewidth": 0.8, "lines.linewidth": 1.2,
    })


def letter(ax, s, dx=-0.2):
    ax.text(dx, 1.06, s, transform=ax.transAxes, fontsize=10, fontweight="bold", va="bottom")


def fig1(de, qpcr_m, qpcr_s):
    fig, (a, b) = plt.subplots(1, 2, figsize=(7.2, 3.0), gridspec_kw={"width_ratios": [1.15, 1], "wspace": 0.35})
    y = -np.log10(de.q_wt)
    sig = de.wt_sig
    tf_sig = sig & de.is_tf
    a.scatter(de.lfc_wt[~sig], y[~sig], s=3, c="#CCCCCC", lw=0, rasterized=True, label="Not significant")
    a.scatter(de.lfc_wt[sig & ~de.is_tf], y[sig & ~de.is_tf], s=3, c="#777777", lw=0, rasterized=True,
              label="Significant, other genes")
    a.scatter(de.lfc_wt[tf_sig], y[tf_sig], s=9, c=TF_COLOR, lw=0, label="Significant, TF genes")
    fx = de[de.symbol == "FCTR"].iloc[0]
    a.scatter([fx.lfc_wt], [-np.log10(fx.q_wt)], s=22, facecolor=TF_COLOR, edgecolor="black", lw=0.8, zorder=5)
    a.annotate("FCTR", (fx.lfc_wt, -np.log10(fx.q_wt)), xytext=(14, -30), textcoords="offset points",
               fontsize=8, fontstyle="italic", ha="center",
               arrowprops=dict(arrowstyle="-", lw=0.6, color="black", shrinkA=0, shrinkB=3))
    for v in (-LFC_CUT, LFC_CUT):
        a.axvline(v, color="#999999", lw=0.6, ls=(0, (3, 3)), zorder=0)
    a.axhline(-np.log10(Q_CUT), color="#999999", lw=0.6, ls=(0, (3, 3)), zorder=0)
    a.set_xlabel("log$_2$ fold change, sorbitol vs control")
    a.set_ylabel("−log$_{10}$ $q$")
    a.set_title("$\\it{FCTR}$ is the most strongly induced TF gene")
    a.legend(loc="upper left", fontsize=7, handletextpad=0.2, markerscale=1.6, borderaxespad=0)
    a.margins(0.04)
    a.set_ylim(-0.3, y.max() * 1.45)
    letter(a, "A", -0.16)

    rng = np.random.default_rng(1)
    for cond in ["control", "sorbitol"]:
        g = qpcr_m[qpcr_m.condition == cond]
        jit = rng.uniform(-0.08, 0.08, len(g))
        b.scatter(g.time_h + jit, g.log2_fold, s=10, color=COND_COLORS[cond], alpha=0.5, lw=0)
        mm = g.groupby("time_h").log2_fold.mean()
        b.plot(mm.index, mm.values, "-o", color=COND_COLORS[cond], ms=3.5)
        b.text(mm.index[-1] + 0.25, mm.values[-1], "200 mM sorbitol" if cond == "sorbitol" else "Control",
               color=COND_COLORS[cond], fontsize=8, va="center")
    peak = qpcr_s.loc[qpcr_s.mean_log2_fold_sorbitol.idxmax(), "time_h"]
    b.set_xlabel("Time after treatment (h)")
    b.set_ylabel("$\\it{FCTR}$ mRNA, log$_2$ fold vs. 0 h")
    b.set_title(f"$\\it{{FCTR}}$ mRNA peaks {peak:g} h after sorbitol")
    b.set_xlim(-0.4, 8.4)
    b.margins(y=0.06)
    letter(b, "B", -0.2)
    return fig


def fig2(gdata, gfits, dose, dose_fits, curves):
    fig = plt.figure(figsize=(7.2, 2.9))
    gs = fig.add_gridspec(1, 3, width_ratios=[1, 1, 1.15], wspace=0.12)
    a = fig.add_subplot(gs[0])
    b = fig.add_subplot(gs[1], sharey=a)
    gs2 = gs[2].subgridspec(1, 1)
    c = fig.add_subplot(gs2[0])
    for ax, conc, title in [(a, 0, "0 mM: strains grow alike"),
                            (b, 200, "200 mM: mutants grow slowly")]:
        g = gdata[gdata.sorbitol_mM == conc]
        for s in STRAINS:
            gs_ = g[g.strain == s]
            ax.scatter(gs_.time_h, gs_.cells_per_ml, s=6, color=STRAIN_COLORS[s], alpha=0.45, lw=0)
            mm = gs_.groupby("time_h").cells_per_ml.apply(lambda v: np.exp(np.log(v).mean()))  # geometric mean
            ax.plot(mm.index, mm.values, "-", color=STRAIN_COLORS[s], label=s)
        ax.set_yscale("log")
        ax.set_title(title)
        ax.set_xlabel("Time (h)")
        ax.set_xticks(range(0, 97, 24))
        ax.margins(0.04)
    a.set_ylabel("Cells per mL")
    plt.setp(b.get_yticklabels(), visible=False)
    leg = a.legend(loc="lower right", fontsize=7, handlelength=1.2, borderaxespad=0.2)
    for t in leg.get_texts():
        t.set_fontstyle("italic" if t.get_text() != "WT" else "normal")
    letter(a, "A", -0.3)
    letter(b, "B", -0.08)

    for s in STRAINS:
        g = dose[dose.strain == s].groupby("sorbitol_mM").relative_density
        c.errorbar(g.mean().index, g.mean().values, yerr=g.std(ddof=1).values, fmt="o", ms=3,
                   color=STRAIN_COLORS[s], elinewidth=0.8, capsize=0)
        xs, ys = curves[s]
        c.plot(xs, ys, color=STRAIN_COLORS[s], lw=1)
    ratio = (dose_fits.set_index("strain").IC50_mM[["fctr-1", "fctr-2"]].mean()
             / dose_fits.set_index("strain").IC50_mM["WT"])
    c.set_title(f"$\\it{{fctr}}$ IC$_{{50}}$ is {ratio:.0%} of WT")
    c.set_xlabel("Sorbitol (mM)")
    c.set_ylabel("Cell density at 72 h\n(relative to 0 mM)")
    c.set_ylim(-0.05, 1.2)
    c.margins(x=0.04)
    letter(c, "C", -0.3)
    fig.subplots_adjust(wspace=0.45)
    c.set_position([c.get_position().x0 + 0.07, c.get_position().y0,
                    c.get_position().width - 0.07, c.get_position().height])
    return fig


def fig3(de, gly):
    fig, (a, b) = plt.subplots(1, 2, figsize=(7.2, 3.0), gridspec_kw={"width_ratios": [1.1, 1], "wspace": 0.35})
    sel = de[(de.q_wt < Q_CUT) & (de.lfc_wt > LFC_CUT) & (de.symbol != "FCTR")]
    dep = sel.fctr_dependent
    a.scatter(sel.lfc_wt[~dep], sel.lfc_fctr[~dep], s=5, c="#999999", lw=0, alpha=0.7,
              label=f"FCTR-independent (n = {int((~dep).sum())})")
    a.scatter(sel.lfc_wt[dep], sel.lfc_fctr[dep], s=10, c=DEPENDENT_COLOR, lw=0,
              label=f"FCTR-dependent (n = {int(dep.sum())})")
    lim = [min(-0.5, sel.lfc_fctr.min() - 0.2), max(sel.lfc_wt.max(), sel.lfc_fctr.max()) + 0.3]
    a.plot(lim, lim, color="black", lw=0.6, ls=(0, (3, 3)))
    a.text(lim[1] - 0.9, lim[1] - 0.2, "y = x", fontsize=7, ha="right", color="#555555")
    offsets = {"GPD2": (8, 14), "GPD3": (34, -26), "FDG1": (-14, 16)}
    for sym, off in offsets.items():
        r = sel[sel.symbol == sym]
        if len(r):
            r = r.iloc[0]
            a.annotate(sym, (r.lfc_wt, r.lfc_fctr), xytext=off, textcoords="offset points", fontsize=8,
                       fontstyle="italic", ha="center",
                       arrowprops=dict(arrowstyle="-", lw=0.6, shrinkA=0, shrinkB=2))
    a.set_xlabel("log$_2$ fold change in WT")
    a.set_ylabel("log$_2$ fold change in $fctr$-1")
    a.set_title(f"{int(dep.sum())} sorbitol-induced genes need FCTR")
    a.legend(loc="upper left", fontsize=7, handletextpad=0.2, markerscale=1.5, borderaxespad=0)
    a.margins(0.04)
    letter(a, "A", -0.16)

    rng = np.random.default_rng(2)
    xpos = {0: 0, 1: 1, 4: 4}          # true time spacing
    off = dict(zip(STRAINS, [-0.21, -0.07, 0.07, 0.21]))
    for s in STRAINS:
        g = gly[gly.strain == s]
        x = g.time_h.map(xpos) + off[s]
        b.scatter(x + rng.uniform(-0.03, 0.03, len(g)), g.glycerol_fmol_per_cell, s=8,
                  color=STRAIN_COLORS[s], alpha=0.55, lw=0)
        mm = g.groupby("time_h").glycerol_fmol_per_cell.mean()
        b.plot([xpos[t] + off[s] for t in mm.index], mm.values, "-", color=STRAIN_COLORS[s], lw=1, label=s)
        b.hlines(mm.values, [xpos[t] + off[s] - 0.06 for t in mm.index],
                 [xpos[t] + off[s] + 0.06 for t in mm.index], color=STRAIN_COLORS[s], lw=1.8)
    b.set_xticks([0, 1, 4], ["0", "1", "4"])
    b.set_xlabel("Time in 200 mM sorbitol (h)")
    b.set_ylabel("Glycerol (fmol per cell)")
    g4 = gly[gly.time_h == 4].groupby("strain").glycerol_fmol_per_cell.mean()
    frac = g4[["fctr-1", "fctr-2"]].mean() / g4["WT"]
    b.set_title(f"$\\it{{fctr}}$ mutants contain ~{frac:.0%} of WT glycerol")
    leg = b.legend(loc="upper left", fontsize=7, handlelength=1.2, borderaxespad=0)
    for t in leg.get_texts():
        t.set_fontstyle("italic" if t.get_text() != "WT" else "normal")
    b.set_ylim(0, None)
    b.margins(x=0.06)
    letter(b, "B", -0.2)
    return fig


def fig4(chip, motif_tab, pos_dep, pos_bg):
    fig = plt.figure(figsize=(7.2, 2.9))
    gs = fig.add_gridspec(1, 3, width_ratios=[1.45, 0.9, 1], wspace=0.55)
    a, b, c = (fig.add_subplot(gs[i]) for i in range(3))
    loci = ["GPD2", "GPD3", "FDG1", "CBLP", "intergenic"]
    groups = [("untagged sorbitol", "Untagged, sorbitol", "white", "black"),
              ("FCTR-HA control", "FCTR-HA, control", COND_COLORS["control"], COND_COLORS["control"]),
              ("FCTR-HA sorbitol", "FCTR-HA, sorbitol", COND_COLORS["sorbitol"], COND_COLORS["sorbitol"])]
    rng = np.random.default_rng(3)
    for k, (grp, lab, fc, ec) in enumerate(groups):
        g = chip[chip.group == grp]
        for i, locus in enumerate(loci):
            v = g[g.locus == locus].pct_input
            x = i + (k - 1) * 0.25
            a.scatter(x + rng.uniform(-0.04, 0.04, len(v)), v, s=11, facecolor=fc, edgecolor=ec, lw=0.7,
                      label=lab if i == 0 else None, zorder=3)
            gm = 10 ** np.log10(v).mean()
            a.hlines(gm, x - 0.09, x + 0.09, color=ec if fc == "white" else fc, lw=1.6, zorder=2)
    a.set_yscale("log")
    a.set_xticks(range(len(loci)))
    a.set_xticklabels(loci, rotation=30, ha="right", rotation_mode="anchor")
    for t in a.get_xticklabels():
        if t.get_text() != "intergenic":
            t.set_fontstyle("italic")
    a.set_ylabel("ChIP signal (% of input)")
    a.set_title("FCTR binds three target\npromoters under stress")
    a.legend(loc="upper right", fontsize=7, handletextpad=0.1, borderaxespad=0)
    a.margins(0.05)
    a.set_ylim(None, a.get_ylim()[1] * 4)
    letter(a, "A", -0.17)

    cols = [DEPENDENT_COLOR, "#999999", "#DDDDDD"]
    labels = ["FCTR-\ndep.", "FCTR-\nindep.", "Other"]
    b.bar(range(3), motif_tab.pct, color=cols, edgecolor="black", lw=0.5, width=0.7)
    b.text(0, motif_tab.pct.iloc[0] + 2, f"{motif_tab.pct.iloc[0]:.0f}%", ha="center", fontsize=8)
    b.set_xticks(range(3), labels, fontsize=7)
    b.set_ylabel(f"Promoters with {MOTIF} (%)")
    b.set_title("Motif enriched")
    b.set_ylim(0, max(100, motif_tab.pct.max() + 12))
    letter(b, "B", -0.45)

    bins = np.arange(-1000, 1, 50)
    c.hist(pos_dep, bins=bins, color=DEPENDENT_COLOR, alpha=0.85, label="FCTR-dependent",
           weights=np.full(len(pos_dep), 1 / max(len(pos_dep), 1)))
    c.hist(pos_bg, bins=bins, histtype="step", color="#555555", lw=1, label="Other expressed",
           weights=np.full(len(pos_bg), 1 / max(len(pos_bg), 1)))
    c.set_xlabel("Motif position relative to TSS (bp)")
    c.set_ylabel("Fraction of motifs")
    c.set_title(f"Motifs sit ~{abs(np.median(pos_dep)):.0f} bp upstream")
    c.legend(loc="upper left", fontsize=7, borderaxespad=0)
    c.set_ylim(0, c.get_ylim()[1] * 1.25)
    c.margins(x=0.02)
    letter(c, "C", -0.3)
    return fig


# Driver

def analyze(data: Path, out: Path):
    (out / "figures").mkdir(parents=True, exist_ok=True)
    (out / "tables").mkdir(parents=True, exist_ok=True)
    style()

    de, sf, n_expr = analyze_rnaseq(data)
    qpcr_m, qpcr_s = analyze_qpcr(data)
    # alternative normalisation: UBC8 as the reference gene
    _, qpcr_s_ubc8 = analyze_qpcr(data, reference="UBC8")
    gdata, gfits, gtests = analyze_growth(data)
    dose, dose_fits, curves = analyze_dose(data)
    gly, gly_t = analyze_glycerol(data)
    chip, chip_t = analyze_chip(data)
    motif_tab, sets, fisher, pos_dep, pos_bg = analyze_motif(data, de)

    # Check the claims in the figure titles.
    tf_sig = de[de.wt_sig & de.is_tf]
    assert tf_sig.lfc_wt.idxmax() == de.index[de.symbol == "FCTR"][0], "FCTR is not the top induced TF"
    r0 = gfits[gfits.sorbitol_mM == 0].groupby("strain").r_per_h.mean()
    assert (r0 / r0["WT"]).sub(1).abs().max() < 0.1, "growth differs without sorbitol"

    de.to_csv(out / "tables" / "rnaseq_differential_expression.csv")
    sf.rename("size_factor").to_csv(out / "tables" / "rnaseq_size_factors.csv")
    qpcr_s.to_csv(out / "tables" / "qpcr_summary.csv", index=False)
    qpcr_s_ubc8.to_csv(out / "tables" / "qpcr_summary_ubc8_reference.csv", index=False)
    gfits.to_csv(out / "tables" / "growth_logistic_fits.csv", index=False)
    gtests.to_csv(out / "tables" / "growth_rate_tests.csv", index=False)
    dose_fits.to_csv(out / "tables" / "dose_response_ic50.csv", index=False)
    gly_t.to_csv(out / "tables" / "glycerol_tests.csv", index=False)
    chip_t.to_csv(out / "tables" / "chip_qpcr_tests.csv", index=False)
    motif_tab.to_csv(out / "tables" / "motif_occurrence.csv", index=False)
    de[de.fctr_dependent].sort_values("lfc_wt", ascending=False).to_csv(
        out / "tables" / "fctr_dependent_genes.csv")

    fx = de[de.symbol == "FCTR"].iloc[0]
    r200 = gfits[gfits.sorbitol_mM == 200].groupby("strain").r_per_h.agg(["mean", "std"])
    k200 = gfits[gfits.sorbitol_mM == 200].groupby("strain").K_cells_per_ml.mean()
    obs96 = (gdata[gdata.time_h == 96].groupby(["sorbitol_mM", "strain"]).cells_per_ml
             .apply(lambda v: float(np.exp(np.log(v).mean()))))      # geometric mean of replicates
    cblp = de[de.symbol == "CBLP"].iloc[0]
    indep = de[(de.q_wt < Q_CUT) & (de.lfc_wt > LFC_CUT) & ~de.fctr_dependent & (de.symbol != "FCTR")]
    fctr_counts = pd.read_csv(data / "rnaseq_counts.csv", index_col=0).loc[fx.name]
    summary = {
        "n_genes_expressed": n_expr,
        "n_wt_sig_up": int(((de.q_wt < Q_CUT) & (de.lfc_wt > LFC_CUT)).sum()),
        "n_wt_sig_down": int(((de.q_wt < Q_CUT) & (de.lfc_wt < -LFC_CUT)).sum()),
        "n_tf_sig": int(len(tf_sig)),
        "fctr_lfc_wt": float(fx.lfc_wt), "fctr_q_wt": float(fx.q_wt),
        "qpcr_peak_time_h": float(qpcr_s.loc[qpcr_s.mean_log2_fold_sorbitol.idxmax(), "time_h"]),
        "qpcr_peak_fold": float(qpcr_s.fold_sorbitol.max()),
        "qpcr": qpcr_s.round(4).to_dict(orient="records"),
        "qpcr_ubc8_reference": qpcr_s_ubc8.round(4).to_dict(orient="records"),
        "growth_r_0mM": r0.round(4).to_dict(),
        "growth_r_200mM_mean": r200["mean"].round(4).to_dict(),
        "growth_r_200mM_sd": r200["std"].round(4).to_dict(),
        "growth_K_200mM": k200.round(-3).to_dict(),
        "growth_tests": gtests.round(6).to_dict(orient="records"),
        "ic50": dose_fits.round(2).to_dict(orient="records"),
        "glycerol_tests": gly_t.round(6).to_dict(orient="records"),
        "observed_96h_geomean_cells_per_ml": {f"{c} mM {st}": round(v, -3) for (c, st), v in obs96.items()},
        "cblp_rnaseq": {"lfc_wt": float(cblp.lfc_wt), "q_wt": float(cblp.q_wt),
                        "lfc_fctr": float(cblp.lfc_fctr), "q_fctr": float(cblp.q_fctr)},
        "independent_set": {"n": int(len(indep)), "n_q_int_below_cut": int((indep.q_int < Q_CUT).sum()),
                            "median_log2fc_ratio": float((indep.lfc_fctr / indep.lfc_wt).median())},
        "dependent_median_log2fc_ratio": float((de[de.fctr_dependent].lfc_fctr / de[de.fctr_dependent].lfc_wt).median()),
        "fctr_raw_counts": {"wt_min": int(fctr_counts.filter(like="WT").min()),
                            "wt_max": int(fctr_counts.filter(like="WT").max()),
                            "fctr1_max": int(fctr_counts.filter(like="fctr-1").max())},
        "n_fctr_dependent": int(de.fctr_dependent.sum()),
        "fctr_dependent_named": de[de.fctr_dependent & (de.symbol != "")][["symbol", "lfc_wt", "lfc_fctr", "q_int"]]
        .round(4).to_dict(orient="records"),
        "median_residual_induction_fraction": float((de[de.fctr_dependent].lfc_fctr / de[de.fctr_dependent].lfc_wt).median()),
        "n_independent_induced": int(len(sets["FCTR-independent\ninduced"])),
        "chip_tests": chip_t.round(6).to_dict(orient="records"),
        "motif": motif_tab.round(2).to_dict(orient="records"),
        "fisher": {k: float(v) for k, v in fisher.items()},
        "motif_median_position_dependent": float(np.median(pos_dep)),
        "motif_iqr_dependent": [float(np.percentile(pos_dep, 25)), float(np.percentile(pos_dep, 75))],
        "n_motifs_dependent": int(len(pos_dep)),
    }
    with open(out / "summary.json", "w") as fh:
        json.dump(summary, fh, indent=2, default=float)

    figs = {"fig1": fig1(de, qpcr_m, qpcr_s), "fig2": fig2(gdata, gfits, dose, dose_fits, curves),
            "fig3": fig3(de, gly), "fig4": fig4(chip, motif_tab, pos_dep, pos_bg)}
    for name, f in figs.items():
        f.savefig(out / "figures" / f"{name}.png")
    return figs, summary


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=["simulate", "analyze", "all"])
    ap.add_argument("--data", type=Path, default=Path("data"))
    ap.add_argument("--out", type=Path, default=Path("output"))
    a = ap.parse_args(argv)
    if a.step in ("simulate", "all"):
        simulate(a.data)
    if a.step in ("analyze", "all"):
        figs, _ = analyze(a.data, a.out)
        for f in figs.values():
            plt.close(f)


if __name__ == "__main__":
    main()
