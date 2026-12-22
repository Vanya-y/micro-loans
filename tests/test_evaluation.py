import numpy as np
from evaluate_risk import demo, metrics, rates


def test_flag_threshold_and_confusion_orientation():
    y = np.array([0, 0, 1, 1, 1])
    p = np.array([.1, .5, .2, .49, .9])
    assert metrics(y, p)["confusion"] == [[1, 1], [2, 1]]
    group = rates(y, p)
    assert group["low"] == .2 and group["high"] == .4
    assert group["fpr"] == .5 and group["fnr"] == 2/3


def test_independent_synthetic_splits():
    splits, names, groups = demo()
    assert len(names) == 12
    assert len(np.unique(np.vstack([x for x, y in splits]), axis=0)) == 30000
    assert all(len(mask) == 5000 for mask in groups.values())
