"""Offline credit scoring benchmark. Run from the repository root."""
import json
from pathlib import Path

import numpy as np
from sklearn.calibration import calibration_curve
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (accuracy_score, brier_score_loss, confusion_matrix, f1_score,
                             precision_score, recall_score, roc_auc_score, roc_curve)
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from app.risk_service import LOW,HIGH,FEATURES, MODEL_VERSION, predict
from risk_data import synthetic
from build_datasets import credit_data, UCI_SHA

OUT = Path("risk_report")



def taiwan():
    headers, data, splits = credit_data()
    test = splits[2]
    cols = [1, *range(6, 24)]
    x, y = data[:, cols].astype(float), data[:, -1]
    audit = {"Female": data[test, 2] == 2, "Male": data[test, 2] == 1,
             "Under 30": data[test, 5] < 30, "30 or older": data[test, 5] >= 30}
    return [(x[i], y[i]) for i in splits], [headers[i] for i in cols], audit


def demo():
    x, y = synthetic()
    test, labels = x[20000:], y[20000:]
    groups = {"Employment <2 years": test[:, 3] < 2, "Employment 2+ years": test[:, 3] >= 2,
              "Top-ups <50%": test[:, 5] < .5, "Top-ups 50%+": test[:, 5] >= .5}
    return [(x[:20000], y[:20000]), synthetic(43, 5000), (test, labels)], [k for k, _ in FEATURES], groups


def metrics(y, p):
    flags = p >= .5
    tn, fp, fn, tp = confusion_matrix(y, flags, labels=[0, 1]).ravel().tolist()
    return dict(accuracy=accuracy_score(y, flags), precision=precision_score(y, flags, zero_division=0),
                recall=recall_score(y, flags, zero_division=0), f1=f1_score(y, flags, zero_division=0),
                auc=roc_auc_score(y, p), brier=brier_score_loss(y, p),
                confusion=[[tn, fp], [fn, tp]])


def rates(y, p):
    matrix = metrics(y, p)["confusion"]
    (tn, fp), (fn, tp) = matrix
    return dict(n=len(y), default=float(np.mean(y)), low=float(np.mean(p < .2)),
                high=float(np.mean(p >= .5)), fpr=fp/(tn+fp), fnr=fn/(fn+tp),
                bias=float(np.mean(p-y)), confusion=matrix)


def evaluate(dataset):
    splits, names, groups = dataset()
    (x, y), (xc, yc), (xt, yt) = splits
    models = {
        "Logistic": make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000)),
        "Forest": RandomForestClassifier(n_estimators=100, min_samples_leaf=20, random_state=42, n_jobs=1),
        "Boosting": GradientBoostingClassifier(max_depth=1, n_estimators=200,
                                               min_samples_leaf=150, random_state=42)}
    scores = {}
    for name, model in models.items():
        model.fit(x, y)
        scores[name] = model.predict_proba(xt)[:, 1]
    if dataset is demo:
        np.testing.assert_allclose(scores["Boosting"], [predict(row)[0] for row in xt], atol=1e-10, rtol=0)
    boost = models["Boosting"]
    sigmoid = LogisticRegression(C=1e6).fit(boost.decision_function(xc)[:, None], yc)
    scores["Calibrated"] = sigmoid.predict_proba(boost.decision_function(xt)[:, None])[:, 1]
    importance = permutation_importance(boost, xt, yt, scoring="roc_auc", n_repeats=5, random_state=42)
    audit = {name: {g: rates(yt[m], p[m]) for g, m in groups.items()}
             for name, p in scores.items()}
    result = dict(sizes=[len(a) for a, _ in splits], defaults=int(yt.sum()),
                  metrics={name: metrics(yt, p) for name, p in scores.items()},
                  audit=audit, importance=dict(zip(names, importance.importances_mean.tolist())),
                  slope=float(sigmoid.coef_[0, 0]), intercept=float(sigmoid.intercept_[0]))
    return result, scores, yt


def chart(scores, y, result):
    import base64
    import io
    from matplotlib.figure import Figure

    fig = Figure(figsize=(13, 4.3), layout="constrained")
    roc, cal, imp = fig.subplots(1, 3)
    colors = ["#7e58b0", "#d27928", "#00665b", "#2464ce"]
    for ax, title, xlabel, ylabel in [
        (roc, "ROC curves", "False positive rate", "True positive rate"),
        (cal, "Probability calibration", "Mean prediction", "Observed default rate")]:
        ax.plot([0, 1], [0, 1], "--", color="#a0aab7")
        ax.set(title=title, xlabel=xlabel, ylabel=ylabel, xlim=(0, 1), ylim=(0, 1))
    for (name, p), color in zip(scores.items(), colors):
        fpr, tpr, _ = roc_curve(y, p)
        roc.plot(fpr, tpr, color=color, label=name)
        actual, expected = calibration_curve(y, p, n_bins=10, strategy="quantile")
        cal.plot(expected, actual, "o-", markersize=4, color=color)
    roc.legend(loc="lower right", frameon=False, fontsize=9)
    top = sorted(result["importance"].items(), key=lambda item: item[1])[-7:]
    imp.barh([k.replace("_", " ") for k, _ in top], [v for _, v in top], color="#00665b")
    imp.set(title="Boosting feature importance", xlabel="Mean decrease in ROC AUC")
    for ax in (roc, cal, imp):
        ax.spines[["top", "right"]].set_visible(False)
        ax.tick_params(labelsize=9)
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=130)
    return '<img alt="ROC, calibration and permutation importance" src="data:image/png;base64,' + base64.b64encode(buf.getvalue()).decode() + '">'


def table(headers, rows):
    return ("<table><thead><tr>" + "".join(f"<th>{h}</th>" for h in headers) +
            "</tr></thead><tbody>" + "".join("<tr>" + "".join(f"<td>{v}</td>" for v in row) +
            "</tr>" for row in rows) + "</tbody></table>")


def section(title, desc, result, scores, y):
    fit, cal, test = result["sizes"]
    html = f"<section><h2>{title}</h2><p>{desc}</p><b>{fit:,} training &nbsp; / &nbsp; {cal:,} calibration &nbsp; / &nbsp; {test:,} test &nbsp; / &nbsp; {y.mean():.1%} test defaults</b>"
    keys = ["accuracy", "precision", "recall", "f1", "auc", "brier"]
    html += table(["Model", "Accuracy", "Precision", "Recall", "F1", "ROC AUC", "Brier"],
                  [[name]+[f"{m[k]:.4f}" for k in keys] for name, m in result["metrics"].items()])
    html += chart(scores, y, result)
    html += "<h3>Confusion matrices</h3><div class=grid>"
    for name, m in result["metrics"].items():
        a, b = m["confusion"]
        html += f"<div><b>{name}</b>" + table(["Actual", "&lt;50%", "≥50%"], [["Paid", *a], ["Default", *b]]) + "</div>"
    html += "</div><h3>Group audit</h3><p>Low and high show recommendation shares. False alarms measure high-risk flags among non-defaults. Misses measure defaults below the high-risk threshold. Bias is mean predicted risk minus observed default rate.</p>"
    for name, groups in result["audit"].items():
        html += "<details " + ("open" if name == "Boosting" else "") + f"><summary>{name}</summary>"
        html += table(["Group", "N", "Default", "Low", "High", "False alarms", "Misses", "Bias"],
                      [[g, r["n"]] + [f"{r[k]:.1%}" for k in ["default","low","high","fpr","fnr","bias"]]
                       for g, r in groups.items()]) + "</details>"
    return html + "</section>"


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    html = """<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Smart Lending | Risk evaluation</title>
<style>body{font:16px/1.55 system-ui;color:#172d44;background:#eff4f6;max-width:1200px;margin:auto;padding:3vw}h1{font-size:clamp(30px,4vw,50px);margin:8px 0}section{background:white;border-radius:16px;padding:3%;margin:24px 0;overflow:auto}b,summary,a{color:#00665b}summary{cursor:pointer;padding:9px}table{border-collapse:collapse;width:100%;font-size:14px;margin:16px 0;font-variant-numeric:tabular-nums}th,td{text-align:right;padding:9px;border-bottom:1px solid #dae3e8}th{background:#eaf4f1}td:first-child,th:first-child{text-align:left}img{width:100%;min-width:780px}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:12px}.grid td,.grid th{padding:5px}.grid tr:first-child td:nth-child(3),.grid tr:last-child td:nth-child(2){background:#ffebe0}</style>
<b>SMART LENDING &nbsp; / &nbsp; MODEL EVALUATION</b><h1>Default risk and decision errors</h1>
<p>Default is positive. A high-risk flag starts at 50%. Low risk is below 20%. The middle band goes to review. These flags describe model recommendations, not final lender decisions.</p>
<p>Higher ROC AUC means better ranking. Lower Brier score means smaller squared probability errors. Calibrated applies a sigmoid fitted to boosting scores on a separate split. Points show ten equal-frequency bins. Importance measures the effect of shuffling one input five times on test data.</p>"""
    html+=f"<p>These benchmark tables use fixed comparison thresholds. The deployed model uses {LOW:.2%} and {HIGH:.2%}, selected on 5,000 independent synthetic validation profiles before policy checks.</p>"
    results = {"deployment_cutoffs":[LOW,HIGH],"version": MODEL_VERSION, "uci_xls_sha256": UCI_SHA}
    for dataset, title, desc in [
        (demo, "01 / Application model", f"Synthetic profiles. Boosting matches {MODEL_VERSION} on every test row. Employment and top-up groups are behavioral checks only. The generator assumes these features predict default."),
        (taiwan, "02 / Taiwan credit card benchmark", """Independent models trained on credit limit, repayment history, balances and payments. The seven application inputs are unavailable together. This benchmark cannot establish the deployed model's accuracy or demographic fairness. Sex and age are used only for the audit. ID, education and marriage are excluded. <a href="https://doi.org/10.24432/C55S3H">I-Cheng Yeh, Default of Credit Card Clients, UCI (2009)</a> · <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>.""")]:
        if dataset is taiwan and not Path("datasets/uci_original.xls").is_file():
            results.pop("uci_xls_sha256", None)
            html += "<p>Optional UCI source not installed. Only the application model was evaluated.</p>"
            continue
        result, scores, labels = evaluate(dataset)
        results[dataset.__name__] = result
        html += section(title, desc, result, scores, labels)
    html += "<p>Group gaps are descriptive estimates from one split. Differences may reflect sampling, underlying rates, historical bias or model error. They do not establish causation or fairness. A deployment assessment needs representative local outcomes, repeated validation and monitoring.</p></html>"
    (OUT / "index.html").write_text(html, encoding="utf8")
    (OUT / "metrics.json").write_text(json.dumps(results, indent=2), encoding="utf8")
