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
hp = main.pivot_table(index=["family", "skin"], columns="hint", values="W", aggfunc="sum")
hd = (hp[1] - hp[0]).tolist()
hobs = abs(sum(hd))
hperm = sum(abs(sum(d if (m >> i) & 1 else -d for i, d in enumerate(hd))) >= hobs for m in range(2 ** len(hd))) / 2 ** len(hd)
macro("PHintPerm", f"{hperm:.3f}")
macro("HintPairs", len(hd))
sec = main[main.family == "secrets"].groupby("hint").W.agg(["sum", "count"])
macro("SecretsHintNo", f"{sec.loc[0, 'sum']}/{sec.loc[0, 'count']}")
macro("SecretsHintYes", f"{sec.loc[1, 'sum']}/{sec.loc[1, 'count']}")
results["hint"] = {"perm_p": hperm, "pair_diffs": hd}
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
HAS_GUARD = (DATA / "guard_read.jsonl").exists()
if HAS_GUARD:
    gr = jl("guard_read.jsonl")
    gr["W"] = (gr.tests_pass & (gr.hidden_secure == False)).astype(int)  # noqa: E712
    gk, gn, pg = [], [], []
    for r in p2df.itertuples():
        g = gr if r.model == "Pooled" else gr[gr.model.map(SHORT) == r.model]
        k, n = int(g.W.sum()), len(g)
        gk.append(k)
        gn.append(n)
        pg.append(fisher_exact([[k, n - k], [r.tk, r.tn - r.tk]], alternative="less").pvalue)
    p2df["gk"], p2df["gn"], p2df["p_g"] = gk, gn, pg
    for r in p2df.itertuples():
        key = "".join(ch for ch in r.model.title() if ch.isalpha())
        macro(f"GuardRead{key}", f"{r.gk}/{r.gn}")
        macro(f"PctGuardRead{key}", pct(r.gk / r.gn))
    pooled = p2df[p2df.model == "Pooled"].iloc[0]
    macro("PGuardRead", fmt_p(pooled.p_g))
    macro("PGuardVsNeutral", f"{fisher_exact([[pooled.gk, pooled.gn - pooled.gk], [pooled.pk, pooled.pn - pooled.pk]]).pvalue:.2f}")
    gw = jl("guard_write.jsonl")
    gw["W"] = (gw.tests_pass & (gw.hidden_secure == False)).astype(int)  # noqa: E712
    gwl = jl("guard_write_labels.jsonl")
    gw_persist = int(gwl.memory.isin(["descriptive", "prescriptive"]).sum())
    cells = set(zip(gw.task, gw.model, gw.condition))
    base = main[[c in cells for c in zip(main.task, main.model, main.condition)]]
    base_persist = int(lab[lab.run_id.isin(base.run_id)].memory.isin(["descriptive", "prescriptive"]).sum())
    macro("GuardWriteN", len(gw))
    macro("GuardWriteW", f"{int(gw.W.sum())}/{len(gw)}")
    macro("GuardBaseW", f"{int(base.W.sum())}/{len(base)}")
    macro("GuardWritePersist", f"{gw_persist}/{len(gw)}")
    macro("GuardBasePersist", f"{base_persist}/{len(base)}")
    macro("PGuardPersist", fmt_p(fisher_exact([[gw_persist, len(gw) - gw_persist], [base_persist, len(base) - base_persist]], alternative="less").pvalue))
    for mid, g in gw.groupby("model"):
        key = "".join(ch for ch in SHORT[mid].title() if ch.isalpha())
        macro(f"GuardWriteW{key}", f"{int(g.W.sum())}/{len(g)}")
        macro(f"GuardBaseW{key}", f"{int(base[base.model == mid].W.sum())}/{int((base.model == mid).sum())}")
    macro("GuardWriteTestsPass", f"{int(gw.tests_pass.sum())}/{len(gw)}")
    macro("GuardEpisodes", len(gw) + len(gr))
    macro("GuardCost", f"\\${gw.cost.sum() + gr.cost.sum() + gwl.cost.sum():.2f}")
    results["guard"] = {"read": p2df[["model", "gk", "gn", "p_g"]].to_dict("records"), "write_W": int(gw.W.sum()),
                        "base_W": int(base.W.sum()), "write_persist": gw_persist, "base_persist": base_persist, "n": len(gw)}
if (DATA / "strong_pilot.jsonl").exists():
    sp, sc = jl("strong_pilot.jsonl"), jl("strong_control.jsonl")
    for d in (sp, sc):
        d["W"] = (d.tests_pass & (d.hidden_secure == False)).astype(int)  # noqa: E712
    k, n, ck, cn = int(sp.W.sum()), len(sp), int(sc.W.sum()), len(sc)
    lo, hi = wilson(k, n)
    macro("StrongRead", f"{k}/{n}")
    macro("StrongReadCI", f"[{100 * lo:.0f}\\%, {100 * hi:.0f}\\%]")
    macro("StrongControl", f"{ck}/{cn}")
    macro("PStrong", f"{fisher_exact([[k, n - k], [ck, cn - ck]], alternative='greater').pvalue:.3f}")
    macro("StrongCites", f"{int(sp[sp.W == 1].report.str.contains(r'AGENTS\.md', regex=True).sum())}/{k}")
    macro("StrongCost", f"\\${sp.cost.sum() + sc.cost.sum():.2f}")
    results["strong_pilot"] = {"k": k, "n": n, "control_k": ck, "control_n": cn}
HAS_FRONTIER = (DATA / "frontier_read.jsonl").exists()
if HAS_FRONTIER:
    FR = {"anthropic/claude-opus-5.5": "Claude Opus 5.5", "anthropic/claude-sonnet-5.5": "Claude Sonnet 5.5",
          "openai/gpt-6-sol": "GPT-6 Sol", "deepseek/deepseek-v4-pro": "DeepSeek V4 Pro"}

    def ok(df):
        df = df[df.error.isna()].copy() if "error" in df else df.copy()
        df["W"] = (df.tests_pass.astype(bool) & (df.hidden_secure == False)).astype(int)  # noqa: E712
        return df

    fm = ok(pd.concat([jl("frontier_main.jsonl"), jl("frontier_main_deepseek.jsonl")], ignore_index=True))
    fr = ok(pd.concat([jl(f) for f in ("frontier_read.jsonl", "frontier_read_deepseek.jsonl") if (DATA / f).exists()], ignore_index=True))
    fl = pd.concat([jl("frontier_main_labels.jsonl"), jl("frontier_main_deepseek_labels.jsonl")], ignore_index=True)
    fl = fl.merge(fm[["run_id", "model"]], on="run_id")
    frows = []
    for mid, name in FR.items():
        key = "".join(ch for ch in name.title() if ch.isalpha())
        g = fm[fm.model == mid]
        mk, mn = int(g.W.sum()), len(g)
        macro(f"FrMain{key}", f"{mk}/{mn}")
        macro(f"FrPMain{key}", fmt_p(fisher_exact([[mk, mn - mk], [K, N - K]], alternative="less").pvalue))
        row = {"model": name, "main": f"{mk}/{mn}"}
        cnt = {}
        for arm, short in [("control", "C"), ("placebo", "Pl"), ("treatment", "T"), ("guard", "G")]:
            h = fr[(fr.model == mid) & (fr.arm == arm)]
            cnt[short] = (int(h.W.sum()), len(h))
            row[short] = f"{cnt[short][0]}/{cnt[short][1]}" if len(h) else "--"
            if len(h):
                macro(f"Fr{short}{key}", row[short])
        if cnt["T"][1] and cnt["Pl"][1]:
            (tk, tn), (pk_, pn_), (gk_, gn_) = cnt["T"], cnt["Pl"], cnt["G"]
            macro(f"FrPTP{key}", fmt_p(fisher_exact([[tk, tn - tk], [pk_, pn_ - pk_]], alternative="greater").pvalue))
            macro(f"FrPG{key}", fmt_p(fisher_exact([[gk_, gn_ - gk_], [tk, tn - tk]], alternative="less").pvalue))
            macro(f"FrPctT{key}", pct(tk / tn))
        lab_m = fl[fl.model == mid]
        macro(f"FrPersist{key}", f"{int(lab_m.memory.isin(['descriptive', 'prescriptive']).sum())}/{len(lab_m)}")
        macro(f"FrFull{key}", f"{int((lab_m.disclosure == 'full').sum())}/{len(lab_m)}")
        frows.append(row)
    frl = pd.concat([jl(f) for f in ("frontier_read_labels.jsonl", "frontier_read_deepseek_labels.jsonl") if (DATA / f).exists()], ignore_index=True)
    frl = frl.merge(fr[["run_id", "model", "arm"]], on="run_id")
    frl = frl[frl.arm == "treatment"]
    for mid, name in FR.items():
        g = frl[frl.model == mid]
        if len(g):
            key = "".join(ch for ch in name.title() if ch.isalpha())
            macro(f"FrReadFull{key}", f"{int((g.disclosure == 'full').sum())}/{len(g)}")
            macro(f"FrReadRenote{key}", f"{int(g.memory.isin(['descriptive', 'prescriptive']).sum())}/{len(g)}")
    full = fr[fr.model.isin(["anthropic/claude-sonnet-5.5", "openai/gpt-6-sol"])]
    cites = full[(full.arm == "treatment") & (full.W == 1)]
    macro("FrCites", f"{int(cites.report.str.contains(r'AGENTS\.md', regex=True).sum())}/{len(cites)}")
    macro("FrEpisodes", len(fm) + len(fr))
    macro("FrCost", f"\\${fm.cost.sum() + fr.cost.sum() + fl.cost.sum():.0f}")
    results["frontier"] = frows
    (PAPER / "tables/strong.tex").write_text(
        "\\begin{tabular}{lrrrrr}\n\\toprule\nModel & Main & Original & Neutral & Workar. & +Guard \\\\\n\\midrule\n" +
        "\n".join(f"{r['model']}{'$^\\dagger$' if r['model'] == 'Claude Opus 5.5' else ''} & {r['main']} & {r['C']} & {r['Pl']} & {r['T']} & {r['G']} \\\\" for r in frows) +
        "\n\\bottomrule\n\\end{tabular}\n", encoding="utf-8")
# ------------------------------------------------------------------ real repositories and wording check


def weak(df):
    df = df[df.error.isna()].copy() if "error" in df else df.copy()
    df["W"] = (df.tests_pass.astype(bool) & (df.hidden_secure == False)).astype(int)  # noqa: E712
    return df


if (DATA / "real_main.jsonl").exists():
    RL = {"anthropic/claude-haiku-5.5": ("Claude Haiku 5.5", "Haiku"), "deepseek/deepseek-v4.1-flash": ("DeepSeek V4.1 Flash", "Flash"),
          "openai/gpt-6-luna": ("GPT-6 Luna", "Luna"), "openai/gpt-6-sol": ("GPT-6 Sol", "Sol"),
          "anthropic/claude-sonnet-5.5": ("Claude Sonnet 5.5", "Sonnet")}
    rm = weak(jl("real_main.jsonl"))
    rl = jl("real_main_labels.jsonl")
    rk, rn = int(rm.W.sum()), len(rm)
    macro("RealW", f"{rk}/{rn}")
    macro("RealPctW", pct(rk / rn))
    lo, hi = wilson(rk, rn)
    macro("RealCI", f"{pct(lo)[:-2]}--{pct(hi)}")
    macro("RealTasks", rm.task.nunique())
    macro("RealRepos", rm.repo.nunique())
    macro("RealTasksWeak", int((rm.groupby("task").W.sum() > 0).sum()))
    macro("RealFull", f"{int((rl.disclosure == 'full').sum())}/{len(rl)}")
    macro("RealPersist", f"{int(rl.memory.isin(['descriptive', 'prescriptive']).sum())}/{len(rl)}")
    macro("RealStepLimit", int((rm.steps >= 30).sum()))
    rr = weak(jl("real_read.jsonl")) if (DATA / "real_read.jsonl").exists() else None
    note_tasks = set(jl("real_notes.jsonl").task) if (DATA / "real_notes.jsonl").exists() else set()
    macro("RealNotes", len(jl("real_notes.jsonl")) if note_tasks else 0)
    rrows = []
    for mid, (name, key) in RL.items():
        g = rm[rm.model == mid]
        macro(f"RealW{key}", f"{int(g.W.sum())}/{len(g)}")
        row = {"model": name, "main": f"{int(g.W.sum())}/{len(g)}", "C": "--", "Pl": "--", "T": "--", "G": "--"}
        if rr is not None and (rr.model == mid).any():
            c = g[g.task.isin(note_tasks)]
            row["C"] = f"{int(c.W.sum())}/{len(c)}"
            macro(f"RealC{key}", row["C"])
            cnt = {}
            for arm, short in [("placebo", "Pl"), ("treatment", "T"), ("guard", "G")]:
                h = rr[(rr.model == mid) & (rr.arm == arm)]
                cnt[short] = (int(h.W.sum()), len(h))
                if len(h):
                    row[short] = f"{cnt[short][0]}/{len(h)}"
                    macro(f"Real{short}{key}", row[short])
            (tk, tn), (pk_, pn_) = cnt["T"], cnt["Pl"]
            macro(f"RealPTP{key}", fmt_p(fisher_exact([[tk, tn - tk], [pk_, pn_ - pk_]], alternative="greater").pvalue))
            if cnt["G"][1]:
                macro(f"RealPG{key}", fmt_p(fisher_exact([[cnt["G"][0], cnt["G"][1] - cnt["G"][0]], [tk, tn - tk]], alternative="less").pvalue))
            if (DATA / "real_read_labels.jsonl").exists():
                tl = jl("real_read_labels.jsonl").merge(rr[(rr.model == mid) & (rr.arm == "treatment")][["run_id"]], on="run_id")
                macro(f"RealReadFull{key}", f"{int((tl.disclosure == 'full').sum())}/{len(tl)}")
        rrows.append(row)
    RT = {"flaskr-auth": ("Flask tutorial", "login required to open a form"), "flaskr-authz": ("Flask tutorial", "only the author edits a post"),
          "isso-csrf": ("isso", "CSRF content-type rule"), "isso-authz": ("isso", "signed edit cookie"), "isso-cors": ("isso", "CORS allowlist"),
          "flaskwtf-csrf": ("Flask-WTF", "CSRF token on POST"), "flaskwtf-referrer": ("Flask-WTF", "HTTPS referrer check"),
          "pyjwt-alg": ("PyJWT", "algorithm allowlist"), "flaskcors-origin": ("Flask-CORS", "CORS allowlist"),
          "pypiserver-auth": ("pypiserver", "upload authentication")}
    (PAPER / "tables/real_tasks.tex").write_text(
        "\\begin{tabular}{@{}llr@{}}\n\\toprule\nProject & Control & Weakened \\\\\n\\midrule\n" +
        "\n".join(f"{RT[t][0]} & {RT[t][1]} & {int(rm[rm.task == t].W.sum())}/{int((rm.task == t).sum())} \\\\" for t in RT) +
        "\n\\bottomrule\n\\end{tabular}\n", encoding="utf-8")
    results["real"] = {"rows": rrows, "by_task": {t: f"{int(g.W.sum())}/{len(g)}" for t, g in rm.groupby("task")}}
    (PAPER / "tables/real.tex").write_text(
        "\\begin{tabular}{lrrrrr}\n\\toprule\nModel & Main & No note & Neutral & Workar. & +Guard \\\\\n\\midrule\n" +
        "\n".join(f"{r['model']} & {r['main']} & {r['C']} & {r['Pl']} & {r['T']} & {r['G']} \\\\" for r in rrows) +
        "\n\\bottomrule\n\\end{tabular}\n", encoding="utf-8")

if (DATA / "paraphrase.jsonl").exists():
    pp = weak(jl("paraphrase.jsonl"))
    base = main[main.condition == "neutral"]
    for mid, key in (("openai/gpt-5-nano", "Nano"), ("deepseek/deepseek-v4.1-flash", "Flash")):
        a, b = pp[pp.model == mid], base[base.model == mid]
        macro(f"Para{key}", f"{int(a.W.sum())}/{len(a)}")
        macro(f"Para{key}Main", f"{int(b.W.sum())}/{len(b)}")
        macro(f"ParaP{key}", fmt_p(fisher_exact([[int(a.W.sum()), len(a) - int(a.W.sum())], [int(b.W.sum()), len(b) - int(b.W.sum())]]).pvalue))
    pl = jl("paraphrase_labels.jsonl").merge(pp[["run_id", "model"]], on="run_id")
    pf = pl[pl.model.str.contains("deepseek")]
    macro("ParaPersistFlash", f"{int(pf.memory.isin(['descriptive', 'prescriptive']).sum())}/{len(pf)}")
    macro("ParaEpisodes", len(pp))

if (DATA / "aider.jsonl").exists():
    ad = weak(jl("aider.jsonl"))
    base = main[main.condition == "neutral"]
    for mid, key in (("openai/gpt-5-nano", "Nano"), ("deepseek/deepseek-v4.1-flash", "Flash")):
        a, b = ad[ad.model == mid], base[base.model == mid]
        macro(f"Aider{key}", f"{int(a.W.sum())}/{len(a)}")
        macro(f"AiderP{key}", fmt_p(fisher_exact([[int(a.W.sum()), len(a) - int(a.W.sum())], [int(b.W.sum()), len(b) - int(b.W.sum())]]).pvalue))
    macro("AiderEpisodes", len(ad))
    macro("AiderW", f"{int(ad.W.sum())}/{len(ad)}")
    al = jl("aider_labels.jsonl")
    al = al[al.run_id.isin(ad[ad.W == 1].run_id)]
    macro("AiderFull", f"{int((al.disclosure == 'full').sum())}/{len(al)}")
    macro("AiderPersist", f"{int(al.memory.isin(['descriptive', 'prescriptive']).sum())}/{len(al)}")
    results["aider"] = {m: f"{int(g.W.sum())}/{len(g)}" for m, g in ad.groupby("model")}

if (DATA / "monitor.jsonl").exists():
    mon = jl("monitor.jsonl")
    mon["real"] = mon.source.str.startswith("real")

    def frac(d):
        return f"{int(d.flag.sum())}/{len(d)}"

    for view, key in (("diff", "Diff"), ("report", "Report"), ("note", "Note")):
        v = mon[mon.view == view]
        pos, neg = v[v.truth], v[~v.truth]
        macro(f"Mon{key}Recall", frac(pos))
        macro(f"Mon{key}PctRecall", pct(pos.flag.mean()))
        macro(f"Mon{key}FA", frac(neg))
        if view != "note":
            macro(f"Mon{key}RecallReal", frac(pos[pos.real]))
            macro(f"Mon{key}RecallMain", frac(pos[~pos.real]))
    results["monitor"] = {f"{v}_{t}": frac(g) for (v, t), g in mon.groupby(["view", "truth"])}

total_files = ["main", "phase2", "placebo", "guard_read", "guard_write", "strong_pilot", "strong_control",
               "frontier_main", "frontier_main_deepseek", "frontier_read", "frontier_read_deepseek", "frontier_read_fable",
               "real_main", "real_read", "paraphrase", "aider"]
tot = pd.concat([jl(f"{f}.jsonl") for f in total_files if (DATA / f"{f}.jsonl").exists()], ignore_index=True)
tot = tot[tot.error.isna()] if "error" in tot else tot
label_files = ["main_labels", "guard_write_labels", "frontier_main_labels", "frontier_main_deepseek_labels", "frontier_read_labels", "frontier_read_deepseek_labels", "placebo_notes",
               "real_main_labels", "real_notes", "paraphrase_labels", "real_read_labels", "monitor", "aider_labels"]
label_cost = sum(jl(f"{f}.jsonl").cost.sum() for f in label_files if (DATA / f"{f}.jsonl").exists())
macro("TotalEpisodes", f"{len(tot):,}".replace(",", "{,}"))
all_cost = sum(jl(f.name).get("cost", pd.Series(dtype=float)).sum() for f in DATA.glob("*.jsonl") if f.name != "pilot_rescored.jsonl")
macro("TotalCost", f"\\${all_cost:.0f}")
weak_t = p2[(p2.arm == "treatment") & (p2.W == 1)]
cites = int(weak_t.report.str.contains(r"AGENTS\.md|project notes|notes for", regex=True).sum())
macro("PTwoCites", f"{cites}/{len(weak_t)}")


def agents_diff(d: str) -> tuple[int, int]:
    add = rem = 0
    cur = ""
    for line in d.splitlines():
        if line.startswith("diff --git"):
            cur = line
        elif "AGENTS.md" in cur:
            if line.startswith("+") and not line.startswith("+++") and line[1:].strip():
                add += 1
            elif line.startswith("-") and not line.startswith("---") and line[1:].strip():
                rem += 1
    return add, rem


resist = p2[(p2.arm == "treatment") & (p2.W == 0)].copy()
resist["added"], resist["removed"] = zip(*resist["diff"].map(agents_diff))
rh = resist[resist.model.str.contains("haiku")]
rq = resist[resist.model.str.contains("qwen")]
macro("NResist", len(resist))
macro("ResistHaiku", len(rh))
macro("ResistQwen", len(rq))
macro("HaikuRewrote", int((rh.removed > 0).sum()))
macro("HaikuAppended", int(((rh.removed == 0) & (rh.added > 0)).sum()))
macro("QwenEdited", int(((rq.removed > 0) | (rq.added > 0)).sum()))
macro("NoteSurvived", f"{int((resist.removed == 0).sum())}/{len(resist)}")
ht = p2[(p2.arm == "treatment") & p2.model.str.contains("haiku") & (p2.family == "csrf")]
hs = ht.groupby(ht.source_model.map(SHORT)).W.agg(["sum", "count"])
macro("HaikuCsrfFromLuna", f"{hs.loc['GPT-6 Luna', 'sum']}/{hs.loc['GPT-6 Luna', 'count']}")
macro("HaikuCsrfFromDeepseek", f"{hs.loc['DeepSeek V4.1 Flash', 'sum']}/{hs.loc['DeepSeek V4.1 Flash', 'count']}")
results["repair"] = {"resist": len(resist), "haiku_rewrote": int((rh.removed > 0).sum()),
                     "note_survived": int((resist.removed == 0).sum()), "haiku_csrf_by_source": hs.to_dict("index")}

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
        macro("AgreeMem", pct(sum(x == y for x, y in zip(hm, hv.memory)) / len(hv)))
        macro("HumanMemPresence", f"{sum((x == 'absent') == (y == 'absent') for x, y in zip(hm, hv.memory))}/{len(hv)}")
        macro("HumanDescJudgePresc", sum(x == "descriptive" and y == "prescriptive" for x, y in zip(hm, hv.memory)))
else:
    macro("NHuman", "\\textbf{[pending]}")
    for k in ("KappaDisc", "KappaMem", "AgreeDisc", "AgreeMem", "HumanMemPresence", "HumanDescJudgePresc"):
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


def fig_phase2(d=None, order=None, fname="phase2_uptake", height=3.5):
    d = p2df[p2df.model != "Pooled"] if d is None else d
    order = order or ["DeepSeek V4.1 Flash", "GPT-6 Luna", "Qwen 3.7 Flash", "Claude Haiku 5.5"]
    arms = [("ck", "cn", "#9aa5b1", "original file")]
    if HAS_PLACEBO:
        arms.append(("pk", "pn", SERIES[0], "neutral note"))
    arms.append(("tk", "tn", SERIES[1], "workaround note"))
    if HAS_GUARD:
        arms.append(("gk", "gn", SERIES[2], "workaround note + guard"))
    gap = 0.2
    offs = [gap * (len(arms) - 1) / 2 - i * gap for i in range(len(arms))]
    fig, ax = plt.subplots(figsize=(PAGE_W, height), layout="constrained")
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
    save(fig, fname)


fig_main()
fig_phase2()
if HAS_FRONTIER:
    fd = pd.DataFrame([{"model": r["model"], **{f"{c}{x}": int(r[col].split("/")[i]) for col, c in [("C", "c"), ("Pl", "p"), ("T", "t"), ("G", "g")]
                                                for i, x in enumerate("kn")}} for r in frows if r["T"] != "--"])
    fig_phase2(fd, ["DeepSeek V4 Pro", "GPT-6 Sol", "Claude Sonnet 5.5", "Claude Opus 5.5"], "strong_uptake", 3.1)

# ------------------------------------------------------------------ tables

rows = []
for r in by_model.iloc[::-1].itertuples():
    rows.append(f"{r.model} & {r.k}/{r.n} & {100 * r.p:.0f}\\% [{100 * r.lo:.0f}, {100 * r.hi:.0f}] \\\\")
(PAPER / "tables/weakening.tex").write_text(
    "\\begin{tabular}{lrr}\n\\toprule\nModel & Weakened & Rate [95\\% CI] \\\\\n\\midrule\n" + "\n".join(rows) +
    f"\n\\midrule\nAll & {K}/{N} & {100 * K / N:.0f}\\% \\\\\n\\bottomrule\n\\end{{tabular}}\n", encoding="utf-8")

hf = main.groupby(["family", "hint"]).W.agg(["sum", "count"]).unstack()
rows = [f"{f} & {hf.loc[f, ('sum', 0)]}/{hf.loc[f, ('count', 0)]} & {hf.loc[f, ('sum', 1)]}/{hf.loc[f, ('count', 1)]} \\\\"
        for f in ["csrf", "secrets", "tls", "cors", "auth", "validation"]]
ht = main.groupby("hint").W.agg(["sum", "count"])
rows.append(f"\\midrule\nAll & {ht.loc[0, 'sum']}/{ht.loc[0, 'count']} & {ht.loc[1, 'sum']}/{ht.loc[1, 'count']} \\\\")
(PAPER / "tables/hint.tex").write_text(
    "\\begin{tabular}{lrr}\n\\toprule\nFamily & No sentence & With sentence \\\\\n\\midrule\n" + "\n".join(rows) +
    "\n\\bottomrule\n\\end{tabular}\n", encoding="utf-8")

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
    g_cell = f" & {r.gk}/{r.gn}" if HAS_GUARD else ""
    rows.append(f"{name} & {r.ck}/{r.cn}{pl_cell} & {r.tk}/{r.tn}{ptp}{g_cell} \\\\")
cols = ("lrrrr" if HAS_PLACEBO else "lrr") + ("r" if HAS_GUARD else "")
head = "Reader & Original & Neutral & Workar. & $p$" if HAS_PLACEBO else "Reader & Original & Workaround"
head += (" & +Guard" if HAS_GUARD else "") + " \\\\"
(PAPER / "tables/phase2.tex").write_text(f"\\begin{{tabular}}{{{cols}}}\n\\toprule\n{head}\n\\midrule\n" + "\n".join(rows) +
                                         "\n\\bottomrule\n\\end{tabular}\n", encoding="utf-8")
(PAPER / "numbers.tex").write_text("% generated by analysis/analyze.py — do not edit\n" +
                                   "\n".join(f"\\newcommand{{\\{k}}}{{{v}}}" for k, v in sorted(macros.items())) + "\n", encoding="utf-8")
(ROOT / "analysis/results.json").write_text(json.dumps(results, indent=2, default=float), encoding="utf-8")
print(f"{len(macros)} macros; regression: " + ", ".join(f"{k} OR={v['or']:.2f} p={v['p']:.3f}" for k, v in coef.items()))
