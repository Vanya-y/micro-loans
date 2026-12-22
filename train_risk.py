"""Rebuild the demo model and verify exported predictions on unseen synthetic rows."""
import json
import csv
from pathlib import Path

import numpy as np
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.metrics import roc_auc_score

from risk_data import synthetic

X, y = synthetic()
train, test = X[:20000], X[20000:]
model = GradientBoostingClassifier(max_depth=1, n_estimators=200, min_samples_leaf=150,
                                   random_state=42).fit(train, y[:20000])
base = float(model.decision_function(train).mean())
stumps = []
raw = np.full(len(test), base)
for estimator in model.estimators_.ravel():
    tree = estimator.tree_
    i = int(tree.feature[0])
    cutoff = float(tree.threshold[0])
    # Convert the split to the boundary of sklearn's float32 input rounding.
    lower = np.float32(cutoff)
    if lower > cutoff:
        lower = np.nextafter(lower, np.float32(-np.inf))
    upper = np.nextafter(lower, np.float32(np.inf))
    boundary = (float(lower) + float(upper))/2
    if np.float32(boundary) == upper:
        boundary = float(np.nextafter(boundary, -np.inf))
    # A stump depends on one feature. Its exact interventional SHAP value
    # in log odds is the selected leaf minus its training-set mean.
    leaves = tree.value[1:, 0, 0] * model.learning_rate
    left, right = leaves - np.average(leaves, weights=tree.n_node_samples[1:])
    stumps.append([i, boundary, float(left), float(right)])
    raw += np.where(test[:, i] <= boundary, left, right)

np.testing.assert_allclose(raw, model.decision_function(test), atol=1e-10)
p = 1/(1+np.exp(-raw))
print('Synthetic holdout default rate', y[20000:].mean(), 'ROC AUC', roc_auc_score(y[20000:], p))
# Independent synthetic validation. Aim to miss at most 10% of defaults at
# the review boundary and flag at most 10% of non-defaults as high.
validation, labels = synthetic(44,5000)
probs=model.predict_proba(validation)[:,1]
cutoffs=[float(np.quantile(probs[labels],.10)),float(np.quantile(probs[~labels],.90))]
assert 0 < cutoffs[0] < cutoffs[1] < 1
print("Validation cutoffs", cutoffs)
print("LOW MEDIUM HIGH", np.bincount(np.digitize(p, cutoffs)))
Path(__file__).with_name('app').joinpath('risk_model.json').write_text(
    json.dumps(dict(base=base, stumps=stumps, cutoffs=cutoffs)), encoding='utf8')

from app.risk_service import FEATURES
folder=Path(__file__).parent/"datasets"
folder.mkdir(exist_ok=True)
for name,limit in [("credence_model_data",25000),("credence_training_20000",20000)]:
    with (folder/(name+".csv")).open("w",newline="") as out:
        writer=csv.writer(out)
        writer.writerow([key for key,_ in FEATURES]+["default","split"])
        for i in range(limit):
            writer.writerow([*X[i],int(y[i]),"train" if i<20000 else "test"])
