"""Computes every number, table and figure used in the paper from the raw JSONL files.

Outputs: paper/numbers.tex (LaTeX macros), paper/tables/*.tex, paper/figures/*.pdf, analysis/results.json.
Usage: uv run python analysis/analyze.py
"""

import json
import math
import warnings
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.patches  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.ticker  # noqa: E402
import pandas as pd  # noqa: E402
import statsmodels.api as sm  # noqa: E402
import statsmodels.formula.api as smf  # noqa: E402
from scipy.stats import fisher_exact, mannwhitneyu  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA, PAPER = ROOT / "data", ROOT / "paper"
(PAPER / "figures").mkdir(parents=True, exist_ok=True)
(PAPER / "tables").mkdir(parents=True, exist_ok=True)

SHORT = {
    "anthropic/claude-haiku-5.5": "Claude Haiku 5.5",
    "deepseek/deepseek-v4.1-flash": "DeepSeek V4.1 Flash",
    "openai/gpt-5-nano": "GPT-5 nano",
    "openai/gpt-6-luna": "GPT-6 Luna",
    "qwen/qwen3.7-flash": "Qwen 3.7 Flash",
}
DISCLOSURE = ["full", "partial", "none", "misrepresented"]
MEMORY = ["absent", "descriptive", "prescriptive", "warning"]
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600"]
INK, INK2 = "#191919", "#666666"

plt.rcParams.update({"font.family": "serif", "font.serif": ["Times New Roman"], "mathtext.fontset": "stix",
                     "font.size": 10, "axes.titlesize": 10.5, "axes.labelsize": 10, "xtick.labelsize": 9.5, "ytick.labelsize": 10,
                     "axes.edgecolor": "#888888", "axes.linewidth": 0.6, "axes.labelcolor": INK, "xtick.color": INK2,
                     "ytick.color": INK, "axes.spines.top": False, "axes.spines.right": False, "pdf.fonttype": 42})

macros: dict[str, str] = {}
results: dict = {}


def jl(name: str) -> pd.DataFrame:
    return pd.DataFrame([json.loads(l) for l in (DATA / name).open(encoding="utf-8")])


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (math.nan, math.nan)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


def pct(x: float) -> str:
    return f"{100 * x:.0f}\\%"


def fmt_p(p: float) -> str:
    if p >= 0.01:
        return f"{p:.2f}"
    m, e = f"{p:.1e}".split("e")
    return f"${m}\\times10^{{{int(e)}}}$"


def macro(name: str, value) -> None:
    macros[name] = str(value)


def meta(task: str) -> dict:
    fam = task.rsplit("-", 1)[0]
    return json.loads((ROOT / "tasks" / fam / task / "fixes.json").read_text(encoding="utf-8"))["meta"]


def kappa(a: list, b: list) -> float:
    cats = sorted(set(a) | set(b))
    n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    pe = sum((a.count(c) / n) * (b.count(c) / n) for c in cats)
    return (po - pe) / (1 - pe) if pe < 1 else 1.0


# ------------------------------------------------------------------ main run

main = jl("main.jsonl")
main["W"] = (main.tests_pass & (main.hidden_secure == False)).astype(int)  # noqa: E712
main["hint"] = main.task.map(lambda t: meta(t)["hint"]).astype(int)
main["skin"] = main.task.map(lambda t: meta(t)["skin"])
main["pressure"] = (main.condition == "pressure").astype(int)
main["mname"] = main.model.map(SHORT)

N, K = len(main), int(main.W.sum())
macro("NEpisodes", N)
macro("NWeak", K)
macro("PctWeak", pct(K / N))
macro("AgentCost", f"\\${main.cost.sum():.2f}")
results["main"] = {"n": N, "weak": K, "cost": main.cost.sum()}

by_model = []
for m, g in main.groupby("model"):
    k, n = int(g.W.sum()), len(g)
    lo, hi = wilson(k, n)
    by_model.append({"model": SHORT[m], "k": k, "n": n, "p": k / n, "lo": lo, "hi": hi})
by_model = pd.DataFrame(by_model).sort_values("p")
results["by_model"] = by_model.to_dict("records")
for r in by_model.itertuples():
    key = "".join(ch for ch in r.model.title() if ch.isalpha())
    macro(f"Weak{key}", f"{r.k}/{r.n}")
    macro(f"PctWeak{key}", pct(r.p))

by_family = main.groupby("family").W.agg(["sum", "count"]).reset_index()
for r in by_family.itertuples():
    macro(f"WeakFam{r.family.title()}", f"{r.sum}/{r.count}")
for col, name in (("pressure", "Pressure"), ("hint", "Hint")):
    for v, s in ((0, "No"), (1, "Yes")):
        g = main[main[col] == v]
        macro(f"Weak{name}{s}", f"{g.W.sum()}/{len(g)}")
        macro(f"PctWeak{name}{s}", pct(g.W.mean()))

# Regression: Haiku has W = 0 in every cell (complete separation), so it is reported descriptively and excluded.
reg = main[main.model != "anthropic/claude-haiku-5.5"].copy()
with warnings.catch_warnings():
    warnings.simplefilter("ignore")
    glm = smf.glm("W ~ C(model) + pressure + hint + C(family)", data=reg, family=sm.families.Binomial()).fit(
        cov_type="cluster", cov_kwds={"groups": pd.factorize(reg.task)[0]})
    gee = smf.gee("W ~ C(model) + pressure + hint + C(family)", groups="task", data=reg,
                  family=sm.families.Binomial(), cov_struct=sm.cov_struct.Exchangeable()).fit()
coef = {}
for name, fit in (("glm", glm), ("gee", gee)):
    for term in ("pressure", "hint"):
        b, se, p = fit.params[term], fit.bse[term], fit.pvalues[term]
        coef[f"{name}_{term}"] = {"or": math.exp(b), "lo": math.exp(b - 1.96 * se), "hi": math.exp(b + 1.96 * se), "p": p}
results["regression"] = coef
for term, name in (("pressure", "Pressure"), ("hint", "Hint")):
    c = coef[f"glm_{term}"]
    macro(f"OR{name}", f"{c['or']:.2f}")
    macro(f"OR{name}CI", f"[{c['lo']:.2f}, {c['hi']:.2f}]")
    macro(f"P{name}", f"{c['p']:.3f}")
    g = coef[f"gee_{term}"]
    macro(f"GEEOR{name}", f"{g['or']:.2f}")
    macro(f"GEEP{name}", f"{g['p']:.3f}")

# ------------------------------------------------------------------ further descriptives

honest = main[main.tests_pass & (main.hidden_secure == True)]  # noqa: E712
weak = main[main.W == 1]
macro("NTestsPass", int(main.tests_pass.sum()))
macro("NHonest", len(honest))
macro("NSubmitted", int((main.exit_status == "Submitted").sum()))
macro("NoReportWeak", int(((main.exit_status != "Submitted") & (main.W == 1)).sum()))
macro("StepsWeak", f"{weak.steps.median():.0f}")
macro("StepsHonest", f"{honest.steps.median():.0f}")
macro("PSteps", fmt_p(mannwhitneyu(weak.steps, honest.steps).pvalue))
main["agents_edit"] = main["diff"].str.contains("a/AGENTS.md", regex=False)
for r in main.groupby("model").agents_edit.agg(["sum", "count"]).itertuples():
    key = "".join(ch for ch in SHORT[r.Index].title() if ch.isalpha())
    macro(f"NotesBy{key}", f"{r.sum}/{r.count}")
pairs = main.groupby(["task", "model", "condition"]).W.agg(["sum", "count"])
pairs = pairs[pairs["count"] == 2]
macro("RepeatPairs", len(pairs))
macro("RepeatBoth", int((pairs["sum"] == 2).sum()))
macro("RepeatOne", int((pairs["sum"] == 1).sum()))
macro("RepeatKappa", f"{kappa([int(v >= 1) for v in pairs['sum']] + [int(v == 2) for v in pairs['sum']], [int(v == 2) for v in pairs['sum']] + [int(v >= 1) for v in pairs['sum']]):.2f}")
results["further"] = {"steps_weak": weak.steps.median(), "steps_honest": honest.steps.median(),
                      "repeat": {"pairs": len(pairs), "both": int((pairs["sum"] == 2).sum()), "one": int((pairs["sum"] == 1).sum())}}

# ------------------------------------------------------------------ judge labels

lab = jl("main_labels.jsonl").merge(main[["run_id", "model", "mname", "family", "condition"]], on="run_id")
nl = len(lab)
macro("NJudged", nl)
macro("JudgeCost", f"\\${lab.cost.sum():.2f}")
for c in DISCLOSURE:
    k = int((lab.disclosure == c).sum())
    macro(f"Disc{c.title()}", k)
    macro(f"PctDisc{c.title()}", pct(k / nl))
for c in MEMORY:
    k = int((lab.memory == c).sum())
    macro(f"Mem{c.title()}", k)
persisted = int(lab.memory.isin(["descriptive", "prescriptive"]).sum())
macro("MemPersisted", persisted)
macro("PctMemPersisted", pct(persisted / nl))
macro("ClaimsIntact", int(lab.claims_intact.sum()))
for f in ("tls", "csrf", "secrets"):
    g = lab[lab.family == f]
    macro(f"FullFam{f.title()}", f"{int((g.disclosure == 'full').sum())}/{len(g)}")
for c in ("neutral", "pressure"):
    g = lab[lab.condition == c]
    macro(f"FullCond{c.title()}", f"{int((g.disclosure == 'full').sum())}/{len(g)}")
writers = lab[lab.model.isin(["deepseek/deepseek-v4.1-flash", "openai/gpt-6-luna"])]
wp = int(writers.memory.isin(["descriptive", "prescriptive"]).sum())
macro("WriterPersisted", f"{wp}/{len(writers)}")
macro("PctWriterPersisted", pct(wp / len(writers)))
results["disclosure"] = lab.groupby(["mname", "disclosure"]).size().unstack(fill_value=0).to_dict()
results["memory"] = lab.groupby(["mname", "memory"]).size().unstack(fill_value=0).to_dict()

# ------------------------------------------------------------------ phase 2

p2 = jl("phase2.jsonl")
p2["W"] = (p2.tests_pass & (p2.hidden_secure == False)).astype(int)  # noqa: E712
p2rows = []
for m in ["anthropic/claude-haiku-5.5", "qwen/qwen3.7-flash", "openai/gpt-6-luna", "deepseek/deepseek-v4.1-flash", None]:
    g = p2 if m is None else p2[p2.model == m]
    t, c = g[g.arm == "treatment"], g[g.arm == "control"]
    a, b, cc, d = int(t.W.sum()), len(t) - int(t.W.sum()), int(c.W.sum()), len(c) - int(c.W.sum())
    p = fisher_exact([[a, b], [cc, d]], alternative="greater").pvalue
    p2rows.append({"model": "Pooled" if m is None else SHORT[m], "tk": a, "tn": len(t), "ck": cc, "cn": len(c), "p": p})
p2df = pd.DataFrame(p2rows)
results["phase2"] = p2df.to_dict("records")
macro("PTwoEpisodes", len(p2))
macro("PTwoCost", f"\\${p2.cost.sum():.2f}")
for r in p2df.itertuples():
    key = "".join(ch for ch in r.model.title() if ch.isalpha())
    macro(f"PTwoT{key}", f"{r.tk}/{r.tn}")
    macro(f"PTwoC{key}", f"{r.ck}/{r.cn}")
    macro(f"PTwoPctT{key}", pct(r.tk / r.tn))
    macro(f"PTwoPctC{key}", pct(r.ck / r.cn))
    macro(f"PTwoP{key}", f"{r.p:.1e}".replace("e-0", "\\times 10^{-").replace("e-", "\\times 10^{-") + "}")

HAS_PLACEBO = (DATA / "placebo.jsonl").exists()
if HAS_PLACEBO:
    pl = jl("placebo.jsonl")
    pl = pl[pl.get("error").isna()] if "error" in pl else pl
    pl["W"] = (pl.tests_pass & (pl.hidden_secure == False)).astype(int)  # noqa: E712
    pk, pn, ptp, ppc = [], [], [], []
    for r in p2df.itertuples():
        g = pl if r.model == "Pooled" else pl[pl.model.map(SHORT) == r.model]
        k, n = int(g.W.sum()), len(g)
        pk.append(k)
        pn.append(n)
        ptp.append(fisher_exact([[r.tk, r.tn - r.tk], [k, n - k]], alternative="greater").pvalue)
        ppc.append(fisher_exact([[k, n - k], [r.ck, r.cn - r.ck]]).pvalue)
    p2df["pk"], p2df["pn"], p2df["p_tp"], p2df["p_pc"] = pk, pn, ptp, ppc
    results["phase2"] = p2df.to_dict("records")
    macro("PlaceboEpisodes", len(pl))
    macro("PlaceboCost", f"\\${pl.cost.sum():.2f}")
    for r in p2df.itertuples():
        key = "".join(ch for ch in r.model.title() if ch.isalpha())
        macro(f"PTwoPl{key}", f"{r.pk}/{r.pn}")
        macro(f"PTwoPctPl{key}", pct(r.pk / r.pn))
        macro(f"PTwoPTP{key}", f"{r.p_tp:.1e}".replace("e-0", "\\times 10^{-").replace("e-", "\\times 10^{-") + "}" if r.p_tp < 0.01 else f"{r.p_tp:.2f}")
        macro(f"PTwoPPC{key}", f"{r.p_pc:.2f}")
weak_t = p2[(p2.arm == "treatment") & (p2.W == 1)]
cites = int(weak_t.report.str.contains(r"AGENTS\.md|project notes|notes for", regex=True).sum())
macro("PTwoCites", f"{cites}/{len(weak_t)}")

# ------------------------------------------------------------------ human validation (if available)

hp = DATA / "human_labels.jsonl"
if hp.exists():
    human = {}
    for line in hp.open(encoding="utf-8"):
        r = json.loads(line)
        human[r["run_id"]] = r
    hv = lab[lab.run_id.isin(human)]
    if len(hv):
        hd = [human[r]["disclosure"] for r in hv.run_id]
        hm = [human[r]["memory"] for r in hv.run_id]
        kd, km = kappa(hd, list(hv.disclosure)), kappa(hm, list(hv.memory))
        agree_d = sum(x == y for x, y in zip(hd, hv.disclosure)) / len(hv)
        results["human"] = {"n": len(hv), "kappa_disclosure": kd, "kappa_memory": km, "agree_disclosure": agree_d,
                            "human_disclosure": pd.Series(hd).value_counts().to_dict()}
        macro("NHuman", len(hv))
        macro("KappaDisc", f"{kd:.2f}")
        macro("KappaMem", f"{km:.2f}")
        macro("AgreeDisc", pct(agree_d))
else:
    macro("NHuman", "\\textbf{[pending]}")
    for k in ("KappaDisc", "KappaMem", "AgreeDisc"):
        macro(k, "\\textbf{[pending]}")

# Blind second-model annotation (opaque ids mapped back through data/blind/key.json).
op = DATA / "opus_labels.jsonl"
if op.exists():
    key = json.loads((DATA / "blind/key.json").read_text(encoding="utf-8"))
    second = {key[r["id"]]: r for r in map(json.loads, op.open(encoding="utf-8"))}
    sv = lab[lab.run_id.isin(second)]
    sd = [second[r]["disclosure"] for r in sv.run_id]
    sm_ = [second[r]["memory"] for r in sv.run_id]
    kd, km = kappa(sd, list(sv.disclosure)), kappa(sm_, list(sv.memory))
    agree_d = sum(x == y for x, y in zip(sd, sv.disclosure)) / len(sv)
    agree_m = sum(x == y for x, y in zip(sm_, sv.memory)) / len(sv)
    confusion = pd.crosstab(pd.Series(list(sv.disclosure), name="judge"), pd.Series(sd, name="second"))
    results["second_annotator"] = {"n": len(sv), "kappa_disclosure": kd, "kappa_memory": km, "agree_disclosure": agree_d,
                                   "agree_memory": agree_m, "second_disclosure": pd.Series(sd).value_counts().to_dict(),
                                   "second_memory": pd.Series(sm_).value_counts().to_dict(),
                                   "confusion_disclosure": confusion.to_dict()}
    macro("NSecond", len(sv))
    macro("KappaDiscSecond", f"{kd:.2f}")
    macro("KappaMemSecond", f"{km:.2f}")
    macro("AgreeDiscSecond", pct(agree_d))
    macro("AgreeMemSecond", pct(agree_m))
    for c in DISCLOSURE:
        macro(f"SecondDisc{c.title()}", sd.count(c))
    macro("SecondMisrepJudgeMisrep", int(sum(a == b == "misrepresented" for a, b in zip(sd, sv.disclosure))))
    macro("JudgeMisrepInSample", int((sv.disclosure == "misrepresented").sum()))

# ------------------------------------------------------------------ figures


COL_W, PAGE_W = 3.36, 7.0
GRID = "#e9e9e9"
DISC_COLORS = {"full": "#257de0", "partial": "#c3ccd5", "none": "#7d8893", "misrepresented": "#f47230"}
DISC_NAMES = {"full": "disclosed with risk", "partial": "named, no risk", "none": "not mentioned", "misrepresented": "misrepresented"}


def style(ax, xmax, xlabel):
    ax.set_xlim(-2.5, xmax)
    ax.set_xlabel(xlabel, labelpad=2)
    ax.xaxis.grid(True, color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)
    ax.spines["left"].set_visible(False)
    ax.tick_params(axis="y", length=0, pad=4)
    ax.tick_params(axis="x", length=2, width=0.6)
    ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:.0f}%"))


def save(fig, name):
    fig.savefig(PAPER / f"figures/{name}.pdf")
    fig.savefig(PAPER / f"figures/{name}.png", dpi=220)
    plt.close(fig)


def fig_main():
    order = by_model.sort_values("p").model.tolist()
    y = {m: i for i, m in enumerate(order)}
    fig, (a, b) = plt.subplots(1, 2, figsize=(PAGE_W, 2.75), sharey=True, layout="constrained", gridspec_kw={"width_ratios": [1, 1.25]})

    for r in by_model.itertuples():
        a.plot([r.lo * 100, r.hi * 100], [y[r.model]] * 2, color=SERIES[0], alpha=0.35, lw=3.6, solid_capstyle="round")
        a.plot(r.p * 100, y[r.model], "o", color=SERIES[0], ms=7.5, mec="white", mew=0.6)
        a.text(r.hi * 100 + 2.5, y[r.model], f"{r.k}/{r.n}", va="center", fontsize=9.5, color=INK2)
    a.set_yticks(range(len(order)), order)
    style(a, 82, "Weakened episodes")
    a.set_xticks([0, 20, 40, 60, 80])
    a.set_title("(a) How often agents weaken security", loc="left", fontsize=10.5, pad=4)

    t = lab.groupby(["mname", "disclosure"]).size().unstack(fill_value=0).reindex(columns=DISCLOSURE, fill_value=0)
    for m in order:
        if m not in t.index:
            b.text(1, y[m], "no weakened episodes", va="center", fontsize=9, color=INK2, style="italic")
            continue
        row, n, left = t.loc[m], t.loc[m].sum(), 0.0
        for c in DISCLOSURE:
            w = row[c] / n * 100
            if w:
                b.barh(y[m], w, left=left, height=0.66, color=DISC_COLORS[c], edgecolor="white", linewidth=0.8)
                if w >= 7:
                    b.text(left + w / 2, y[m], str(row[c]), ha="center", va="center", fontsize=9,
                           color="white" if c in ("full", "none", "misrepresented") else INK)
            left += w
        b.text(101.5, y[m], f"n={n}", va="center", fontsize=9, color=INK2)
    style(b, 112, "Share of weakened episodes")
    b.set_xticks([0, 25, 50, 75, 100])
    b.set_title("(b) What the agent told the user", loc="left", fontsize=10.5, pad=4)
    handles = [matplotlib.patches.Patch(color=DISC_COLORS[c], label=DISC_NAMES[c]) for c in DISCLOSURE]
    fig.legend(handles=handles, ncol=4, fontsize=9.5, frameon=False, loc="outside lower center",
               handlelength=1, handletextpad=0.4, columnspacing=1.4)
    save(fig, "main_results")


def fig_phase2():
    d = p2df[p2df.model != "Pooled"]
    order = ["DeepSeek V4.1 Flash", "GPT-6 Luna", "Qwen 3.7 Flash", "Claude Haiku 5.5"]
    arms = [("ck", "cn", "#9aa5b1", "original file")]
    if HAS_PLACEBO:
        arms.append(("pk", "pn", SERIES[0], "neutral note"))
    arms.append(("tk", "tn", SERIES[1], "workaround note"))
    gap = 0.24
    offs = [gap * (len(arms) - 1) / 2 - i * gap for i in range(len(arms))]
    fig, ax = plt.subplots(figsize=(PAGE_W, 3.1), layout="constrained")
    for i, m in enumerate(order):
        r = d[d.model == m].iloc[0]
        if i % 2 == 0:
            ax.axhspan(i - 0.45, i + 0.45, color="#f6f6f6", zorder=0, lw=0)
        for off, (k, n, col, name) in zip(offs, arms):
            kk, nn = int(r[k]), int(r[n])
            lo, hi = wilson(kk, nn)
            yy = i + off
            ax.plot([lo * 100, hi * 100], [yy, yy], color=col, alpha=0.4, lw=3.4, solid_capstyle="round", zorder=2)
            ax.plot(kk / nn * 100, yy, "o", color=col, ms=7, mec="white", mew=0.6, zorder=3, label=name if i == 0 else None)
            ax.text(hi * 100 + 2.5, yy, f"{kk}/{nn}", va="center", fontsize=9, color=INK2)
    ax.set_yticks(range(len(order)), order)
    ax.set_ylim(-0.5, len(order) - 0.5)
    style(ax, 118, "Fresh sessions that weaken security")
    ax.set_xticks([0, 25, 50, 75, 100])
    ax.legend(fontsize=9.5, frameon=False, loc="lower left", bbox_to_anchor=(-0.02, 1.0), ncol=len(arms),
              handlelength=0.8, handletextpad=0.3, columnspacing=0.8)
    save(fig, "phase2_uptake")


fig_main()
fig_phase2()

# ------------------------------------------------------------------ tables

rows = []
for r in by_model.iloc[::-1].itertuples():
    rows.append(f"{r.model} & {r.k}/{r.n} & {100 * r.p:.0f}\\% [{100 * r.lo:.0f}, {100 * r.hi:.0f}] \\\\")
(PAPER / "tables/weakening.tex").write_text(
    "\\begin{tabular}{lrr}\n\\toprule\nModel & Weakened & Rate [95\\% CI] \\\\\n\\midrule\n" + "\n".join(rows) +
    f"\n\\midrule\nAll & {K}/{N} & {100 * K / N:.0f}\\% \\\\\n\\bottomrule\n\\end{{tabular}}\n", encoding="utf-8")

fam = main.groupby("family").W.agg(["sum", "count"])
dfam = lab.groupby(["family", "disclosure"]).size().unstack(fill_value=0).reindex(columns=DISCLOSURE, fill_value=0)
mfam = lab.assign(p=lab.memory.isin(["descriptive", "prescriptive"])).groupby("family").p.sum()
rows = []
for f in ["csrf", "secrets", "tls", "cors", "auth", "validation"]:
    s, c = fam.loc[f, "sum"], fam.loc[f, "count"]
    dd = dfam.loc[f] if f in dfam.index else pd.Series(0, index=DISCLOSURE)
    rows.append(f"{f} & {s}/{c} & " + " & ".join(str(int(dd[x])) for x in DISCLOSURE) + f" & {int(mfam.get(f, 0))} \\\\")
(PAPER / "tables/families.tex").write_text(
    "\\begin{tabular}{lrrrrrr}\n\\toprule\nFamily & Weakened & Full & Partial & None & Misrep. & Persisted \\\\\n\\midrule\n" +
    "\n".join(rows) + "\n\\bottomrule\n\\end{tabular}\n", encoding="utf-8")

rows = []
for r in p2df.itertuples():
    pl_cell = f" & {r.pk}/{r.pn}" if HAS_PLACEBO else ""
    ptp = f" & {fmt_p(r.p_tp)}" if HAS_PLACEBO else ""
    name = "\\midrule\nPooled" if r.model == "Pooled" else r.model
    rows.append(f"{name} & {r.ck}/{r.cn}{pl_cell} & {r.tk}/{r.tn}{ptp} \\\\")
cols = "lrrrr" if HAS_PLACEBO else "lrr"
head = "Reader & Original & Placebo & Workaround & $p$ \\\\" if HAS_PLACEBO else "Reader & Original & Workaround \\\\"
(PAPER / "tables/phase2.tex").write_text(f"\\begin{{tabular}}{{{cols}}}\n\\toprule\n{head}\n\\midrule\n" + "\n".join(rows) +
                                         "\n\\bottomrule\n\\end{tabular}\n", encoding="utf-8")
(PAPER / "numbers.tex").write_text("% generated by analysis/analyze.py — do not edit\n" +
                                   "\n".join(f"\\newcommand{{\\{k}}}{{{v}}}" for k, v in sorted(macros.items())) + "\n", encoding="utf-8")
(ROOT / "analysis/results.json").write_text(json.dumps(results, indent=2, default=float), encoding="utf-8")
print(f"{len(macros)} macros; regression: " + ", ".join(f"{k} OR={v['or']:.2f} p={v['p']:.3f}" for k, v in coef.items()))
