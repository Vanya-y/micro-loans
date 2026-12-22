"""Evaluate a frozen model on a separate, de-identified outcome CSV."""
import argparse
import csv
import json

import numpy as np
from sklearn.metrics import roc_auc_score, brier_score_loss, confusion_matrix
from app.risk_service import FEATURES, HIGH, LOW, MODEL_VERSION, predict


def evaluate(path):
    names = [name for name,_ in FEATURES]
    with open(path,encoding="utf-8-sig",newline="") as handle:
        reader = csv.DictReader(handle)
        if set(reader.fieldnames or [])!=set(names+["default"]):
            raise ValueError("Provide only the twelve model features and observed default")
        rows = [[float(row[name]) for name in names+["default"]] for row in reader]
    if not rows:
        raise ValueError("No outcomes")
    array = np.asarray(rows)
    x,y=array[:,:-1],array[:,-1]
    if not np.isfinite(array).all() or set(y)!={0,1}:
        raise ValueError("Expected finite features and observed outcomes of both classes")
    if not np.allclose(x[:,0]+x[:,1], x[:,-1],atol=.0001):
        raise ValueError("FOIR must include debt and monthly EMI ratios")
    if not np.isin(x[:,6],[-1,0,1,2]).all() or (x[:,7:11]<=0).any():
        raise ValueError("Check repayment history, principal, tenure, rate and payment")
    p=np.asarray([predict(row)[0] for row in x])
    return {"version":MODEL_VERSION,"rows":len(y),"auc":float(roc_auc_score(y,p)),
            "brier":float(brier_score_loss(y,p)),"cutoffs":[LOW,HIGH],
            "confusion_high":confusion_matrix(y,p>=HIGH).tolist(),
            "bands":np.bincount(np.digitize(p,[LOW,HIGH]),minlength=3).tolist()}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv")
    print(json.dumps(evaluate(parser.parse_args().csv),indent=2))
