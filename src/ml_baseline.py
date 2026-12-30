"""Optional scikit-learn baselines. Neither one can change a rule decision.

1. routine_score: orders the P2/P3 queue by the risk of a slower-than-median closure.
2. model_only_p1: what if a model trained on intake metadata, without the
   descriptor fields, decided P1 instead of the rules?

Both train on July-August and are scored on September.
"""
from __future__ import annotations

import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

SPLIT = pd.Timestamp("2026-09-01")


def _features(frame: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    x = frame.assign(hour=frame["created_date"].dt.hour, weekday=frame["created_date"].dt.dayofweek)
    return x[columns].astype(str)


def _model(columns: list[str], **kwargs) -> Pipeline:
    encoder = ColumnTransformer([("cat", OneHotEncoder(handle_unknown="ignore"), columns)])
    return Pipeline([("encode", encoder), ("fit", LogisticRegression(max_iter=2000, **kwargs))])


def routine_score(tickets: pd.DataFrame) -> dict:
    columns = ["complaint_type", "descriptor", "descriptor_2", "borough",
               "open_data_channel_type", "hour", "weekday"]
    routine = tickets[tickets["priority"] != "P1"]
    # Train only on closures already known on the split date.
    train = routine[(routine["created_date"] < SPLIT) & (routine["closed_date"] < SPLIT)]
    test = routine[routine["created_date"] >= SPLIT]
    median = train["closure_hours"].median()
    y_train = train["closure_hours"] > median
    y_test = (test["closure_hours"] > median) | test["closed_date"].isna()
    model = _model(columns).fit(_features(train, columns), y_train)
    score = model.predict_proba(_features(test, columns))[:, 1]
    # Rule-only ordering: every P2 is worked before any P3, so P3 is "slower".
    rule_score = (test["priority"] == "P3").astype(float)
    within = {p: round(float(roc_auc_score(y_test[test["priority"] == p],
                                           score[(test["priority"] == p).to_numpy()])), 3)
              for p in ("P2", "P3")}
    return {
        "train_tickets": len(train),
        "test_tickets": len(test),
        "train_median_closure_hours": round(float(median), 1),
        "test_slow_share": round(float(y_test.mean()), 3),
        "roc_auc": round(float(roc_auc_score(y_test, score)), 3),
        "rule_only_roc_auc": round(float(roc_auc_score(y_test, rule_score)), 3),
        "roc_auc_within_class": within,
    }


def model_only_p1(reports: pd.DataFrame, is_p1: pd.Series) -> dict:
    columns = ["complaint_type", "borough", "open_data_channel_type", "hour", "weekday"]
    train, test = reports["created_date"] < SPLIT, reports["created_date"] >= SPLIT
    model = _model(columns, class_weight="balanced")
    model.fit(_features(reports[train], columns), is_p1[train])
    predicted = model.predict(_features(reports[test], columns)).astype(bool)
    truth = is_p1[test].to_numpy()
    return {
        "test_reports": int(test.sum()),
        "test_rule_p1": int(truth.sum()),
        "model_only_missed_p1": int((truth & ~predicted).sum()),
        "model_only_recall": round(float((truth & predicted).sum() / truth.sum()), 3),
        "rules_missed_p1": 0,
    }
