"""Track 5 - Model training, evaluation, MLflow tracking and SHAP explainability.

Problem: binary classification - will a just-approved order be delivered after its promised date?
Validation: time-ordered.  Test = orders purchased Apr-Aug 2018, used only for the final report.  Inside the
development period (purchases before 2018-04-01) hyper-parameters are chosen by rolling-origin cross-validation on three
quarterly windows (2017Q3, 2017Q4, 2018Q1), each predicted by a model fitted only on earlier orders; models are compared
on the mean window PR-AUC (the classes are imbalanced, so accuracy is not used).  The chosen configuration is refitted
on the whole development period.  The decision threshold is the F1-optimal threshold on the pooled out-of-fold
predictions and is applied unchanged to the test set.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (accuracy_score, average_precision_score, confusion_matrix, f1_score,
                             precision_recall_curve, precision_score, recall_score, roc_auc_score, roc_curve)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.tree import DecisionTreeClassifier

from .config import ARTIFACTS_DIR, MLRUNS_DIR, RANDOM_SEED, REPORTS_DIR
from .features import (CATEGORICAL_FEATURES, FEATURES, FORBIDDEN_FEATURES, LEAKAGE_AUDIT, NUMERIC_FEATURES,
                       TARGET, temporal_split)
from .utils import df_to_markdown, get_logger, write_json
from .viz import INK_2, SERIES, STATUS, plt, save

log = get_logger("ml")
MODELS_DIR = ARTIFACTS_DIR / "models"
PLOTS = ARTIFACTS_DIR / "plots" / "ml"
METRICS_DIR = ARTIFACTS_DIR / "metrics"
EXPERIMENT = "olist-late-delivery-prediction"


# ------------------------------------------------------------------------------ helpers
def set_seeds(seed: int = RANDOM_SEED) -> None:
    import random
    random.seed(seed)
    np.random.seed(seed)
    try:
        import torch
        torch.manual_seed(seed)
    except ImportError:
        pass


def preprocessor(scale: bool = True) -> ColumnTransformer:
    num_steps = [("impute", SimpleImputer(strategy="median"))]
    if scale:
        num_steps.append(("scale", StandardScaler()))
    return ColumnTransformer([
        ("num", Pipeline(num_steps), NUMERIC_FEATURES),
        ("cat", OneHotEncoder(handle_unknown="infrequent_if_exist", min_frequency=30, sparse_output=False),
         CATEGORICAL_FEATURES),
    ], verbose_feature_names_out=False)


def best_f1_threshold(y, p) -> float:
    prec, rec, thr = precision_recall_curve(y, p)
    f1 = 2 * prec * rec / np.clip(prec + rec, 1e-12, None)
    return float(thr[np.nanargmax(f1[:-1])])


def evaluate(y, p, threshold: float) -> dict:
    yhat = (p >= threshold).astype(int)
    tn, fp, fn, tp = confusion_matrix(y, yhat, labels=[0, 1]).ravel()
    k = max(1, int(round(0.10 * len(p))))
    top = np.argsort(-p)[:k]
    return {"roc_auc": roc_auc_score(y, p), "pr_auc": average_precision_score(y, p),
            "accuracy": accuracy_score(y, yhat), "precision": precision_score(y, yhat, zero_division=0),
            "recall": recall_score(y, yhat), "f1": f1_score(y, yhat), "threshold": threshold,
            "tp": int(tp), "fp": int(fp), "tn": int(tn), "fn": int(fn),
            "recall_at_top10pct": float(y[top].sum() / max(1, y.sum())),
            "precision_at_top10pct": float(y[top].mean()), "prevalence": float(y.mean())}


# ---------------------------------------------------------------------- neural network
class TorchMLPClassifier:
    """Feed-forward network (PyTorch) on the same preprocessed features as the linear model."""

    def __init__(self, hidden=(128, 64), dropout=0.2, lr=1e-3, weight_decay=1e-4, batch_size=512,
                 max_epochs=60, patience=8, seed=RANDOM_SEED):
        self.hidden, self.dropout, self.lr, self.wd = hidden, dropout, lr, weight_decay
        self.batch_size, self.max_epochs, self.patience, self.seed = batch_size, max_epochs, patience, seed
        self.history: list[dict] = []

    def _net(self, n_in):
        import torch.nn as nn
        layers, d = [], n_in
        for h in self.hidden:
            layers += [nn.Linear(d, h), nn.BatchNorm1d(h), nn.ReLU(), nn.Dropout(self.dropout)]
            d = h
        layers.append(nn.Linear(d, 1))
        return nn.Sequential(*layers)

    def fit(self, X, y, X_val=None, y_val=None):
        """With a validation set: early stopping on validation PR-AUC.  Without one: train exactly `max_epochs`."""
        import torch
        torch.manual_seed(self.seed)
        torch.set_num_threads(max(1, (os.cpu_count() or 2) - 1))
        self.history, self.val_preds = [], {}
        Xt = torch.tensor(X, dtype=torch.float32)
        yt = torch.tensor(y, dtype=torch.float32).unsqueeze(1)
        Xv = torch.tensor(X_val, dtype=torch.float32) if X_val is not None else None
        self.model = self._net(X.shape[1])
        pos_weight = torch.tensor([(1 - y.mean()) / y.mean()], dtype=torch.float32)
        loss_fn = torch.nn.BCEWithLogitsLoss(pos_weight=pos_weight)
        opt = torch.optim.AdamW(self.model.parameters(), lr=self.lr, weight_decay=self.wd)
        gen = torch.Generator().manual_seed(self.seed)
        best, best_state, wait = -1.0, None, 0
        for epoch in range(1, self.max_epochs + 1):
            self.model.train()
            perm = torch.randperm(len(Xt), generator=gen)
            total = 0.0
            for i in range(0, len(Xt), self.batch_size):
                idx = perm[i:i + self.batch_size]
                if len(idx) < 2:
                    continue
                opt.zero_grad()
                loss = loss_fn(self.model(Xt[idx]), yt[idx])
                loss.backward()
                opt.step()
                total += loss.item() * len(idx)
            if Xv is None:
                self.history.append({"epoch": epoch, "train_loss": total / len(Xt), "val_pr_auc": np.nan})
                best_state = {k: v.clone() for k, v in self.model.state_dict().items()}
                self.best_epoch = epoch
                continue
            pv = self._predict(Xv)
            self.val_preds[epoch] = pv
            val_ap = average_precision_score(y_val, pv)
            self.history.append({"epoch": epoch, "train_loss": total / len(Xt), "val_pr_auc": val_ap})
            if val_ap > best + 1e-4:
                best, wait = val_ap, 0
                best_state = {k: v.clone() for k, v in self.model.state_dict().items()}
                self.best_epoch = epoch
            else:
                wait += 1
                if wait >= self.patience:
                    break
        self.model.load_state_dict(best_state)
        return self

    def _predict(self, Xt):
        import torch
        self.model.eval()
        with torch.no_grad():
            return torch.sigmoid(self.model(Xt)).squeeze(1).numpy()

    def predict_proba(self, X):
        import torch
        p = self._predict(torch.tensor(np.asarray(X), dtype=torch.float32))
        return np.column_stack([1 - p, p])


# --------------------------------------------------------------------------- training
def leakage_checks(ds: pd.DataFrame, train, valid, test) -> dict:
    """Programmatic leakage assertions (the narrative audit is in LEAKAGE_AUDIT)."""
    from sklearn.metrics import roc_auc_score as auc
    forbidden_used = sorted(set(FEATURES) & FORBIDDEN_FEATURES)
    single = []
    for c in NUMERIC_FEATURES:
        x = train[c].fillna(train[c].median())
        a = auc(train[TARGET], x)
        single.append({"feature": c, "single_feature_auc": round(float(max(a, 1 - a)), 4)})
    single = sorted(single, key=lambda d: -d["single_feature_auc"])
    return {"forbidden_features_used": forbidden_used,
            "train_max_purchase": str(train["purchase_ts"].max()), "valid_min_purchase": str(valid["purchase_ts"].min()),
            "valid_max_purchase": str(valid["purchase_ts"].max()), "test_min_purchase": str(test["purchase_ts"].min()),
            "chronological_ok": bool(train["purchase_ts"].max() < valid["purchase_ts"].min() <= valid["purchase_ts"].max() < test["purchase_ts"].min()),
            "order_overlap_train_test": int(len(set(train["order_id"]) & set(test["order_id"]))),
            "max_single_feature_auc": single[0], "single_feature_auc_top10": single[:10],
            "suspicious_features_auc_gt_0.9": [d for d in single if d["single_feature_auc"] > 0.9]}


def leaky_model_demo(train, test) -> dict:
    """Shows what happens if post-approval information is (wrongly) used: inflated, useless scores."""
    import lightgbm as lgb
    from .cleaning import load_silver
    o = load_silver("orders").set_index("order_id")
    def add(d):
        d = d.copy()
        oo = o.loc[d["order_id"]]
        d["LEAK_carrier_handover_days"] = ((oo["order_delivered_carrier_date"] - oo["order_purchase_timestamp"])
                                           .dt.total_seconds().values / 86400)
        d["LEAK_delivery_days"] = ((oo["order_delivered_customer_date"] - oo["order_purchase_timestamp"])
                                   .dt.total_seconds().values / 86400)
        return d
    tr, te = add(train), add(test)
    cols = NUMERIC_FEATURES + ["LEAK_carrier_handover_days", "LEAK_delivery_days"]
    m = lgb.LGBMClassifier(n_estimators=300, learning_rate=0.05, num_leaves=31, verbose=-1, random_state=RANDOM_SEED)
    m.fit(tr[cols], tr[TARGET])
    p = m.predict_proba(te[cols])[:, 1]
    return {"leaky_test_roc_auc": round(float(roc_auc_score(te[TARGET], p)), 4),
            "leaky_test_pr_auc": round(float(average_precision_score(te[TARGET], p)), 4),
            "note": "Uses actual delivery/carrier dates - unavailable at prediction time. Shown only to justify their removal."}


def configure_mlflow(tracking_uri: str | None = "local") -> None:
    """'local' -> file store under artifacts/experiment_tracking; None -> keep the environment default
    (inside a Microsoft Fabric notebook MLflow is pre-configured to the workspace)."""
    import mlflow
    if tracking_uri == "local":
        MLRUNS_DIR.mkdir(parents=True, exist_ok=True)
        mlflow.set_tracking_uri((MLRUNS_DIR / "mlruns").resolve().as_uri())
    elif tracking_uri:
        mlflow.set_tracking_uri(tracking_uri)
    mlflow.set_experiment(EXPERIMENT)


# ------------------------------------------------------------------------- staged training
#: Rolling-origin validation windows inside the development period (purchases before 2018-04-01).  Each window is
#: predicted by a model fitted only on orders purchased before the window starts.
CV_WINDOWS = [("2017-07-01", "2017-10-01"), ("2017-10-01", "2018-01-01"), ("2018-01-01", "2018-04-01")]


class Ctx:
    """Data + split shared by all training stages (rebuilt deterministically in each notebook).

    development = every order purchased before 2018-04-01 (train + valid of `temporal_split`);
    test        = Apr-Aug 2018, used only for the final report.
    Hyper-parameters are chosen on the mean PR-AUC over the three rolling windows in `CV_WINDOWS`; the chosen
    configuration is then refitted on the whole development period.  "valid" metrics are computed on the pooled
    out-of-fold predictions of those windows (Jul 2017 - Mar 2018), which is also where the decision threshold is set.
    """

    def __init__(self, ds: pd.DataFrame):
        self.ds = ds
        self.train, self.valid, self.test = temporal_split(ds)
        self.dev = pd.concat([self.train, self.valid], ignore_index=True)
        self.Xdev, self.ydev = self.dev[FEATURES], self.dev[TARGET].to_numpy()
        self.Xte, self.yte = self.test[FEATURES], self.test[TARGET].to_numpy()
        ts = self.dev["purchase_ts"]
        self.folds = [((ts < pd.Timestamp(a)).to_numpy(), ((ts >= pd.Timestamp(a)) & (ts < pd.Timestamp(b))).to_numpy())
                      for a, b in CV_WINDOWS]
        self.oof_mask = np.any([v for _, v in self.folds], axis=0)
        self.yoof = self.ydev[self.oof_mask]
        parts = [("development_fit_data", self.dev), ("test", self.test)]
        parts += [(f"cv_window_{a[:7]}_to_{b[:7]}", self.dev[v]) for (a, b), (_, v) in zip(CV_WINDOWS, self.folds)]
        self.split_info = {s: {"rows": int(len(d)), "late_rate": round(float(d[TARGET].mean()), 4),
                               "from": str(d["purchase_ts"].min()), "to": str(d["purchase_ts"].max())} for s, d in parts}
        self.split_info["protocol"] = ("rolling-origin CV on 3 quarterly windows (fit on all earlier orders) for "
                                       "hyper-parameters and threshold; refit on all orders before 2018-04-01; "
                                       "test = Apr-Aug 2018")

    def lgb_frame(self, X: pd.DataFrame) -> pd.DataFrame:
        X = X.copy()
        for c in CATEGORICAL_FEATURES:
            X[c] = pd.Categorical(X[c], categories=sorted(self.ds[c].unique()))
        return X


def load_dataset() -> pd.DataFrame:
    from .config import ML_DIR
    path = ML_DIR / "late_delivery_dataset.parquet"
    if not path.exists():
        from .features import build_ml_dataset
        return build_ml_dataset()
    return pd.read_parquet(path)


def prepare(ds: pd.DataFrame | None = None) -> Ctx:
    set_seeds()
    for d in (PLOTS, MODELS_DIR, METRICS_DIR, REPORTS_DIR / "model_evaluation"):
        d.mkdir(parents=True, exist_ok=True)
    ctx = Ctx(ds if ds is not None else load_dataset())
    checks = leakage_checks(ctx.ds, ctx.train, ctx.valid, ctx.test)
    checks["cv_windows"] = [list(w) for w in CV_WINDOWS]
    checks["cv_folds_chronological"] = bool(all(
        ctx.dev.loc[f, "purchase_ts"].max() < ctx.dev.loc[v, "purchase_ts"].min() for f, v in ctx.folds))
    checks["dev_max_purchase_before_test"] = bool(ctx.dev["purchase_ts"].max() < ctx.test["purchase_ts"].min())
    assert not checks["forbidden_features_used"], checks["forbidden_features_used"]
    assert checks["chronological_ok"] and checks["cv_folds_chronological"] and checks["dev_max_purchase_before_test"], \
        "split is not chronological"
    ctx.checks = checks
    log.info("Split: %s", ctx.split_info)
    return ctx


def _cv_search(ctx: Ctx, name: str, configs: list[dict], fit_predict) -> dict:
    """Rolling-origin cross-validation over `CV_WINDOWS`.

    fit_predict(cfg, X_fit, y_fit, X_window, y_window) -> (p_window, info|None).  The configuration with the best
    *mean* window PR-AUC wins; its out-of-fold predictions (pooled over the three windows) are returned for the
    threshold choice and the "valid" metrics.  Every configuration's window scores are written to cv_search_<name>.csv.
    """
    rows, best = [], None
    for cfg in configs:
        oof = np.full(len(ctx.ydev), np.nan)
        scores, infos = [], []
        for fit_m, val_m in ctx.folds:
            p, info = fit_predict(cfg, ctx.Xdev[fit_m], ctx.ydev[fit_m], ctx.Xdev[val_m], ctx.ydev[val_m])
            oof[val_m] = p
            scores.append(float(average_precision_score(ctx.ydev[val_m], p)))
            infos.append(info or {})
        mean = float(np.mean(scores))
        rows.append({**{k: str(v) for k, v in cfg.items()},
                     **{f"window{i + 1}_pr_auc": round(s, 4) for i, s in enumerate(scores)},
                     "mean_cv_pr_auc": round(mean, 4)})
        if best is None or mean > best["mean_cv_pr_auc"]:
            best = {"cfg": cfg, "oof": oof[ctx.oof_mask], "window_pr_auc": [round(s, 4) for s in scores],
                    "mean_cv_pr_auc": mean, "infos": infos}
    path = METRICS_DIR / f"cv_search_{name}.csv"
    pd.DataFrame(rows).to_csv(path, index=False)
    best["search_csv"] = path
    best["n_configs"] = len(configs)
    log.info("%s: best mean CV PR-AUC %.4f with %s (windows %s)", name, best["mean_cv_pr_auc"], best["cfg"],
             best["window_pr_auc"])
    return best


def _record(ctx: Ctx, name: str, params: dict, p_oof, p_te, model_obj=None, flavor: str | None = None,
            extra_artifacts=(), cv: dict | None = None, use_mlflow: bool = True,
            tracking_uri: str | None = "local") -> dict:
    """Evaluate pooled out-of-fold ("valid") and test predictions, persist them + metrics, and log one MLflow run.
    The threshold is the F1-optimal threshold on the out-of-fold predictions; test never influences it."""
    thr = best_f1_threshold(ctx.yoof, p_oof)
    res = {"model": name, "params": params, "threshold": thr,
           "valid": evaluate(ctx.yoof, p_oof, thr), "test": evaluate(ctx.yte, p_te, thr)}
    if cv is not None:
        res["cv"] = {"windows": [list(w) for w in CV_WINDOWS], "window_pr_auc": cv["window_pr_auc"],
                     "mean_cv_pr_auc": round(cv["mean_cv_pr_auc"], 4), "configs_searched": cv["n_configs"]}
    preds = pd.concat([pd.DataFrame({"order_id": ctx.dev.loc[ctx.oof_mask, "order_id"].values, "split": "valid",
                                     "y": ctx.yoof, "p": p_oof}),
                       pd.DataFrame({"order_id": ctx.test["order_id"].values, "split": "test", "y": ctx.yte, "p": p_te})])
    preds.to_parquet(METRICS_DIR / f"preds_{name}.parquet", index=False)
    if use_mlflow:
        import mlflow
        configure_mlflow(tracking_uri)
        with mlflow.start_run(run_name=name) as run:
            mlflow.set_tags({"track": "ML/DL", "problem": "late-delivery classification",
                             "split": "rolling-origin CV (windows 2017Q3, 2017Q4, 2018Q1) + refit on all orders "
                                      "before 2018-04; test 2018-04..08",
                             "model_family": name})
            mlflow.log_params({k: str(v)[:250] for k, v in params.items()})
            mlflow.log_params({"n_features": len(FEATURES), "dev_rows": len(ctx.dev),
                               "oof_rows": int(ctx.oof_mask.sum()), "test_rows": len(ctx.test)})
            mlflow.log_metrics({f"valid_{k}": float(v) for k, v in res["valid"].items()})
            mlflow.log_metrics({f"test_{k}": float(v) for k, v in res["test"].items()})
            if cv is not None:
                mlflow.log_metrics({"cv_mean_pr_auc": float(cv["mean_cv_pr_auc"]),
                                    **{f"cv_window{i + 1}_pr_auc": float(s) for i, s in enumerate(cv["window_pr_auc"])}})
            mlflow.log_dict({"features": FEATURES, "leakage_audit": LEAKAGE_AUDIT}, "feature_spec.json")
            if model_obj is not None and flavor == "sklearn":
                mlflow.sklearn.log_model(model_obj, artifact_path="model")
            elif model_obj is not None and flavor == "pytorch":
                mlflow.pytorch.log_model(model_obj, artifact_path="model")
            for a in extra_artifacts:
                mlflow.log_artifact(str(a))
            res["mlflow_run_id"] = run.info.run_id
    write_json(res, METRICS_DIR / f"metrics_{name}.json")
    log.info("%s: CV PR-AUC %s | test PR-AUC %.4f ROC-AUC %.4f", name,
             f"{cv['mean_cv_pr_auc']:.4f}" if cv else "-", res["test"]["pr_auc"], res["test"]["roc_auc"])
    return res


def train_baselines(ctx: Ctx, **kw) -> dict:
    out = {}
    # No-skill reference: random scores.  (A constant prior score cannot rank, so ROC-AUC = 0.5, PR-AUC = prevalence.)
    rng = np.random.default_rng(RANDOM_SEED)
    cv = _cv_search(ctx, "baseline_random", [{"strategy": "uniform random"}],
                    lambda cfg, Xf, yf, Xv, yv: (rng.random(len(yv)), None))
    out["baseline_random"] = _record(ctx, "baseline_random", {"strategy": "uniform random scores (no-skill reference)"},
                                     cv["oof"], rng.random(len(ctx.yte)), cv=cv, **kw)

    def logreg(cfg):
        return Pipeline([("prep", preprocessor()),
                         ("clf", LogisticRegression(C=cfg["C"], class_weight="balanced", max_iter=3000,
                                                    random_state=RANDOM_SEED))])
    t = time.perf_counter()
    cv = _cv_search(ctx, "logistic_regression", [{"C": c} for c in (0.05, 0.5, 5.0)],
                    lambda cfg, Xf, yf, Xv, yv: (logreg(cfg).fit(Xf, yf).predict_proba(Xv)[:, 1], None))
    m = logreg(cv["cfg"]).fit(ctx.Xdev, ctx.ydev)
    joblib.dump(m, MODELS_DIR / "logistic_regression.joblib")
    out["logistic_regression"] = _record(
        ctx, "logistic_regression",
        {**cv["cfg"], "class_weight": "balanced", "scaling": "StandardScaler", "encoding": "OneHot(min_frequency=30)",
         "search": "C{0.05,0.5,5} on mean rolling-window PR-AUC", "fit_seconds": round(time.perf_counter() - t, 2)},
        cv["oof"], m.predict_proba(ctx.Xte)[:, 1], m, "sklearn", extra_artifacts=[cv["search_csv"]], cv=cv, **kw)

    def tree(cfg):
        return Pipeline([("prep", preprocessor(scale=False)),
                         ("clf", DecisionTreeClassifier(**cfg, class_weight="balanced", random_state=RANDOM_SEED))])
    t = time.perf_counter()
    grid = [{"max_depth": d, "min_samples_leaf": leaf} for d in (4, 6, 8, 10) for leaf in (50, 200)]
    cv = _cv_search(ctx, "decision_tree", grid,
                    lambda cfg, Xf, yf, Xv, yv: (tree(cfg).fit(Xf, yf).predict_proba(Xv)[:, 1], None))
    m = tree(cv["cfg"]).fit(ctx.Xdev, ctx.ydev)
    joblib.dump(m, MODELS_DIR / "decision_tree.joblib")
    out["decision_tree"] = _record(
        ctx, "decision_tree",
        {**cv["cfg"], "class_weight": "balanced",
         "search": "max_depth{4,6,8,10} x min_samples_leaf{50,200} on mean rolling-window PR-AUC",
         "fit_seconds": round(time.perf_counter() - t, 2)},
        cv["oof"], m.predict_proba(ctx.Xte)[:, 1], m, "sklearn", extra_artifacts=[cv["search_csv"]], cv=cv, **kw)
    return out


GBM_TREES = (100, 200, 400)


def train_gbm(ctx: Ctx, **kw) -> dict:
    """LightGBM.  The number of trees is a searched hyper-parameter (one value shared by all windows), not an
    early-stopping point picked per window, so the CV score is not tuned on the windows it is reported for."""
    import lightgbm as lgb
    t = time.perf_counter()
    base_grid = [{"num_leaves": nl, "learning_rate": 0.03, "min_child_samples": mcs, "colsample_bytree": 0.8,
                  "subsample": 0.8, "subsample_freq": 1, "reg_lambda": 1.0} for nl in (15, 31, 63) for mcs in (50, 200)]
    grid = [{**g, "n_estimators": n} for g in base_grid for n in GBM_TREES]
    cache = {}

    def fit_predict(cfg, Xf, yf, Xv, yv):
        base = {k: v for k, v in cfg.items() if k != "n_estimators"}
        key = (tuple(sorted(base.items())), len(yf))
        if key not in cache:  # one fit per (params, window); predictions read at 100 / 200 / 400 trees
            m = lgb.LGBMClassifier(n_estimators=max(GBM_TREES), objective="binary", random_state=RANDOM_SEED,
                                   verbose=-1, **base)
            m.fit(ctx.lgb_frame(Xf), yf)
            cache[key] = (m, ctx.lgb_frame(Xv))
        m, Lv = cache[key]
        return m.predict_proba(Lv, num_iteration=cfg["n_estimators"])[:, 1], None

    cv = _cv_search(ctx, "gradient_boosting_lightgbm", grid, fit_predict)
    cache.clear()
    best = lgb.LGBMClassifier(objective="binary", random_state=RANDOM_SEED, verbose=-1, **cv["cfg"])
    best.fit(ctx.lgb_frame(ctx.Xdev), ctx.ydev)
    best.booster_.save_model(str(MODELS_DIR / "lightgbm_late_delivery.txt"))
    joblib.dump(best, MODELS_DIR / "lightgbm_late_delivery.joblib")
    return {"gradient_boosting_lightgbm": _record(
        ctx, "gradient_boosting_lightgbm",
        {**cv["cfg"], "search": "num_leaves{15,31,63} x min_child_samples{50,200} x n_estimators{100,200,400} "
                                "on mean rolling-window PR-AUC",
         "categoricals": "LightGBM native", "fit_seconds": round(time.perf_counter() - t, 2)},
        cv["oof"], best.predict_proba(ctx.lgb_frame(ctx.Xte))[:, 1], best, "sklearn",
        extra_artifacts=[cv["search_csv"]], cv=cv, **kw)}


NN_ARCHS = ({"hidden": (128, 64), "dropout": 0.2}, {"hidden": (64, 32), "dropout": 0.3})
NN_EPOCHS = (3, 5, 8, 12, 20, 30)


def train_nn(ctx: Ctx, **kw) -> dict:
    """Feed-forward network.  Architecture and number of epochs are searched with the same rolling-origin windows
    (each window's network is trained for max(NN_EPOCHS) epochs and scored at every candidate epoch); the chosen
    network is then retrained on the whole development period for exactly that many epochs."""
    t = time.perf_counter()
    try:
        import torch  # noqa: F401
        framework = "pytorch"
    except ImportError:
        framework = "sklearn"

    if framework == "pytorch":
        cache = {}

        def fit_predict(cfg, Xf, yf, Xv, yv):
            arch = (cfg["hidden"], cfg["dropout"])
            key = (arch, len(yf))
            if key not in cache:
                prep = preprocessor().fit(Xf)
                net = TorchMLPClassifier(hidden=cfg["hidden"], dropout=cfg["dropout"], max_epochs=max(NN_EPOCHS),
                                         patience=max(NN_EPOCHS) + 1)
                net.fit(prep.transform(Xf), yf.astype(np.float32), prep.transform(Xv), yv)
                cache[key] = (net.val_preds, [h["val_pr_auc"] for h in net.history])
            return cache[key][0][cfg["epochs"]], None

        grid = [{**a, "epochs": e} for a in NN_ARCHS for e in NN_EPOCHS]
        cv = _cv_search(ctx, "neural_network_mlp", grid, fit_predict)
        arch = (cv["cfg"]["hidden"], cv["cfg"]["dropout"])
        curves = np.array([cache[k][1] for k in cache if k[0] == arch])  # windows x epochs
        prep = preprocessor().fit(ctx.Xdev)
        Ndev, Nte = prep.transform(ctx.Xdev), prep.transform(ctx.Xte)
        nn_model = TorchMLPClassifier(hidden=cv["cfg"]["hidden"], dropout=cv["cfg"]["dropout"],
                                      max_epochs=cv["cfg"]["epochs"]).fit(Ndev, ctx.ydev.astype(np.float32))
        import torch
        torch.save(nn_model.model.state_dict(), MODELS_DIR / "mlp_late_delivery.pt")
        params = {"framework": "PyTorch", "hidden": nn_model.hidden, "dropout": nn_model.dropout, "lr": nn_model.lr,
                  "weight_decay": nn_model.wd, "batch_size": nn_model.batch_size, "epochs": cv["cfg"]["epochs"],
                  "search": "hidden{(128,64),(64,32)} with dropout{0.2,0.3} x epochs{3,5,8,12,20,30} on mean "
                            "rolling-window PR-AUC",
                  "loss": "BCEWithLogits(pos_weight=neg/pos)", "optimizer": "AdamW", "batchnorm": True,
                  "input_dim": Ndev.shape[1]}
        hist = pd.DataFrame({"epoch": range(1, curves.shape[1] + 1),
                             **{f"window{i + 1}_pr_auc": curves[i] for i in range(len(curves))},
                             "mean_window_pr_auc": curves.mean(0)})
        log_obj, flavor = nn_model.model, "pytorch"
        p_te = nn_model.predict_proba(Nte)[:, 1]
    else:  # documented fallback when PyTorch is not installable
        from sklearn.neural_network import MLPClassifier

        def mlp():
            return MLPClassifier(hidden_layer_sizes=(128, 64), alpha=1e-4, batch_size=512, learning_rate_init=1e-3,
                                 max_iter=60, early_stopping=True, validation_fraction=0.1, n_iter_no_change=8,
                                 random_state=RANDOM_SEED)

        def fit_predict(cfg, Xf, yf, Xv, yv):
            prep_ = preprocessor().fit(Xf)
            return mlp().fit(prep_.transform(Xf), yf).predict_proba(prep_.transform(Xv))[:, 1], None

        cv = _cv_search(ctx, "neural_network_mlp", [{"hidden": (128, 64)}], fit_predict)
        prep = preprocessor().fit(ctx.Xdev)
        Ndev, Nte = prep.transform(ctx.Xdev), prep.transform(ctx.Xte)
        nn_model = mlp().fit(Ndev, ctx.ydev)
        joblib.dump(nn_model, MODELS_DIR / "mlp_late_delivery_sklearn.joblib")
        params = {"framework": "scikit-learn MLPClassifier", "hidden": (128, 64), "alpha": 1e-4,
                  "epochs": len(nn_model.loss_curve_)}
        hist = pd.DataFrame({"epoch": range(1, len(nn_model.loss_curve_) + 1), "mean_window_pr_auc": np.nan,
                             "train_loss": nn_model.loss_curve_})
        log_obj, flavor = nn_model, "sklearn"
        p_te = nn_model.predict_proba(Nte)[:, 1]
    joblib.dump(prep, MODELS_DIR / "mlp_preprocessor.joblib")
    hist.to_csv(METRICS_DIR / "nn_training_history.csv", index=False)
    fig, ax = plt.subplots(figsize=(6.5, 3.2))
    if hist["mean_window_pr_auc"].notna().any():
        for i, c in enumerate([c for c in hist.columns if c.startswith("window")]):
            ax.plot(hist["epoch"], hist[c], color=SERIES[i + 1], linewidth=1, alpha=0.8,
                    label=f"window {CV_WINDOWS[i][0][:7]}")
        ax.plot(hist["epoch"], hist["mean_window_pr_auc"], color=SERIES[0], linewidth=2, marker="o", markersize=3,
                label="mean of windows")
        ax.set_ylabel("PR-AUC on rolling window")
        ax.legend(fontsize=8, loc="best")
    else:
        ax.plot(hist["epoch"], hist["train_loss"], color=SERIES[0], marker="o", markersize=3)
        ax.set_ylabel("training loss")
    ax.axvline(params["epochs"], color=INK_2, linestyle="--", linewidth=1)
    ax.set_xlabel("epoch")
    ax.set_title(f"Neural network - rolling-window PR-AUC by epoch (chosen: {params['epochs']})")
    curve = save(fig, PLOTS / "nn_training_curve.png")
    params["fit_seconds"] = round(time.perf_counter() - t, 2)
    res = _record(ctx, "neural_network_mlp", params, cv["oof"], p_te, log_obj, flavor,
                  extra_artifacts=[curve, METRICS_DIR / "nn_training_history.csv", cv["search_csv"]], cv=cv, **kw)
    ctx.nn = (prep, nn_model, Nte, framework)
    return {"neural_network_mlp": res}


MODEL_ORDER = ["baseline_random", "logistic_regression", "decision_tree", "gradient_boosting_lightgbm", "neural_network_mlp"]


def bootstrap_test_ci(preds: dict[str, pd.DataFrame], ref: str = "logistic_regression", n_boot: int = 500,
                      seed: int = RANDOM_SEED) -> dict:
    """Paired bootstrap over test orders: 95% CIs for each model's PR-AUC / ROC-AUC and for its difference to `ref`.
    The same resampled orders are used for every model, so differences are paired."""
    tests = {n: d[d["split"] == "test"].reset_index(drop=True) for n, d in preds.items()}
    order = tests[ref]["order_id"]
    for n, d in tests.items():
        assert d["order_id"].equals(order), f"{n}: test rows not aligned"
    y = tests[ref]["y"].to_numpy()
    ps = {n: d["p"].to_numpy() for n, d in tests.items()}
    rng = np.random.default_rng(seed)
    vals = {n: {"pr": [], "roc": []} for n in ps}
    for _ in range(n_boot):
        idx = rng.integers(0, len(y), len(y))
        yb = y[idx]
        for n, p in ps.items():
            vals[n]["pr"].append(average_precision_score(yb, p[idx]))
            vals[n]["roc"].append(roc_auc_score(yb, p[idx]))
    ci = lambda a: [round(float(np.percentile(a, 2.5)), 4), round(float(np.percentile(a, 97.5)), 4)]
    out = {}
    for n in ps:
        dpr = np.array(vals[n]["pr"]) - np.array(vals[ref]["pr"])
        droc = np.array(vals[n]["roc"]) - np.array(vals[ref]["roc"])
        out[n] = {"test_pr_auc_95ci": ci(vals[n]["pr"]), "test_roc_auc_95ci": ci(vals[n]["roc"]),
                  f"pr_auc_minus_{ref}_95ci": ci(dpr), f"roc_auc_minus_{ref}_95ci": ci(droc),
                  f"p_pr_auc_better_than_{ref}": round(float((dpr > 0).mean()), 4)}
    return {"n_boot": n_boot, "reference": ref, "models": out}


def compare_models(ctx: Ctx, use_mlflow: bool = True, tracking_uri: str | None = "local") -> dict:
    import json as _json
    results = {n: _json.loads((METRICS_DIR / f"metrics_{n}.json").read_text()) for n in MODEL_ORDER
               if (METRICS_DIR / f"metrics_{n}.json").exists()}
    preds = {n: pd.read_parquet(METRICS_DIR / f"preds_{n}.parquet") for n in results}
    rows = []
    for name, r in results.items():
        rows.append({"model": name, "mean_cv_pr_auc": r["cv"]["mean_cv_pr_auc"],
                     "cv_window_pr_auc": str(r["cv"]["window_pr_auc"]),
                     "valid_pr_auc": r["valid"]["pr_auc"], "valid_roc_auc": r["valid"]["roc_auc"],
                     **{f"test_{k}": r["test"][k] for k in ["pr_auc", "roc_auc", "precision", "recall", "f1", "accuracy",
                                                            "recall_at_top10pct", "precision_at_top10pct"]},
                     "threshold": r["threshold"]})
    comp = pd.DataFrame(rows)
    best_name = comp.loc[comp["mean_cv_pr_auc"].idxmax(), "model"]
    comp["selected"] = comp["model"] == best_name
    boot = bootstrap_test_ci(preds) if "logistic_regression" in preds else None
    if boot:
        comp["test_pr_auc_ci"] = comp["model"].map(lambda n: str(boot["models"][n]["test_pr_auc_95ci"]))
        comp["test_roc_auc_ci"] = comp["model"].map(lambda n: str(boot["models"][n]["test_roc_auc_95ci"]))
        comp["pr_auc_diff_vs_logreg_ci"] = comp["model"].map(
            lambda n: str(boot["models"][n]["pr_auc_minus_logistic_regression_95ci"]))
    comp["test_pr_auc_lift"] = comp["test_pr_auc"] / comp["model"].map(lambda n: results[n]["test"]["prevalence"])
    comp.to_csv(METRICS_DIR / "model_comparison.csv", index=False)

    yte = ctx.yte
    fig, axes = plt.subplots(1, 2, figsize=(11, 4))
    for i, name in enumerate(results):
        pt = preds[name][preds[name]["split"] == "test"]
        fpr, tpr, _ = roc_curve(pt["y"], pt["p"])
        prec, rec, _ = precision_recall_curve(pt["y"], pt["p"])
        axes[0].plot(fpr, tpr, color=SERIES[i], linewidth=1.6, label=f"{name} ({roc_auc_score(pt['y'], pt['p']):.3f})")
        axes[1].plot(rec, prec, color=SERIES[i], linewidth=1.6, label=f"{name} ({average_precision_score(pt['y'], pt['p']):.3f})")
    axes[0].plot([0, 1], [0, 1], color="#c2c2c2", linewidth=1)
    axes[0].set(title="ROC curve - test set", xlabel="false positive rate", ylabel="true positive rate")
    axes[1].axhline(yte.mean(), color="#c2c2c2", linewidth=1)
    axes[1].set(title="Precision-recall curve - test set", xlabel="recall", ylabel="precision")
    axes[0].legend(fontsize=8, loc="lower right")
    axes[1].legend(fontsize=8, loc="upper right")
    save(fig, PLOTS / "roc_pr_curves_test.png")

    bt = results[best_name]["test"]
    cm = np.array([[bt["tn"], bt["fp"]], [bt["fn"], bt["tp"]]])
    fig, ax = plt.subplots(figsize=(4.4, 3.8))
    from matplotlib.colors import LinearSegmentedColormap
    ax.imshow(cm, cmap=LinearSegmentedColormap.from_list("b", ["#ffffff", "#6aabf1", "#1757ac"]))
    for (i, j), v in np.ndenumerate(cm):
        ax.text(j, i, f"{v:,}", ha="center", va="center", color="#191919" if v < cm.max() * 0.6 else "white", fontsize=12)
    ax.set_xticks([0, 1], ["pred on time", "pred late"])
    ax.set_yticks([0, 1], ["actual on time", "actual late"])
    ax.grid(False)
    ax.set_title(f"Confusion matrix - {best_name}\n(test, threshold {bt['threshold']:.2f})", fontsize=10)
    save(fig, PLOTS / "confusion_matrix_best.png")

    pt = preds[best_name][preds[best_name]["split"] == "test"]
    dec = pt.assign(rank=pt["p"].rank(method="first", ascending=False))
    dec["decile"] = pd.qcut(dec["rank"], 10, labels=[f"D{i}" for i in range(1, 11)])
    dt = dec.groupby("decile", observed=True)["y"].agg(["mean", "sum", "size"])
    dt.to_csv(METRICS_DIR / "risk_deciles_best.csv")
    fig, ax = plt.subplots(figsize=(7.5, 3.4))
    ax.bar(dt.index.astype(str), dt["mean"], color=[STATUS["critical"]] + [SERIES[0]] * 9, width=0.65)
    ax.axhline(yte.mean(), color=INK_2, linestyle="--", linewidth=1)
    ax.text(9.4, yte.mean(), f" avg {yte.mean():.1%}", color=INK_2, fontsize=9, va="bottom", ha="right")
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda x, _: f"{x:.0%}"))
    ax.set_xlabel("predicted-risk decile (D1 = highest predicted risk)")
    ax.set_ylabel("actual late rate")
    ax.set_title(f"Actual late rate by predicted-risk decile - {best_name} (test)")
    save(fig, PLOTS / "risk_deciles_best.png")

    leaky = leaky_model_demo(ctx.dev, ctx.test)
    out = {"split": ctx.split_info, "leakage_checks": ctx.checks, "leaky_model_demo": leaky,
           "results": results, "selected_model": best_name, "features": FEATURES, "test_bootstrap": boot}
    write_json(out, METRICS_DIR / "ml_results.json")
    write_json({"audit": [{"column": c, "reason": r, "action": a} for c, r, a in LEAKAGE_AUDIT],
                "programmatic_checks": ctx.checks, "leaky_model_demo": leaky},
               REPORTS_DIR / "model_evaluation" / "leakage_audit.json")
    (REPORTS_DIR / "model_evaluation" / "model_comparison.md").write_text(
        "# Model comparison\n\nTest = orders purchased Apr-Aug 2018 (never used for training, tuning or threshold choice). "
        "Selection metric: mean PR-AUC over three rolling-origin windows (2017Q3, 2017Q4, 2018Q1), each predicted by a "
        "model fitted only on earlier orders. `valid_*` = pooled out-of-fold predictions of those windows (where the "
        "threshold is set). CIs: paired bootstrap over test orders (500 resamples).\n\n" + df_to_markdown(comp, floatfmt=".4f") + "\n", encoding="utf-8")
    if use_mlflow:
        import mlflow
        configure_mlflow(tracking_uri)
        with mlflow.start_run(run_name="model_comparison_summary"):
            mlflow.set_tag("summary", "true")
            for f in [METRICS_DIR / "model_comparison.csv", PLOTS / "roc_pr_curves_test.png",
                      PLOTS / "confusion_matrix_best.png", PLOTS / "risk_deciles_best.png",
                      REPORTS_DIR / "model_evaluation" / "leakage_audit.json"]:
                mlflow.log_artifact(str(f))
            mlflow.log_param("selected_model", best_name)
            mlflow.log_metrics({"leaky_demo_test_roc_auc": leaky["leaky_test_roc_auc"],
                                **{f"{n}_test_pr_auc": r["test"]["pr_auc"] for n, r in results.items()}})
    return {"comparison": comp, "results": results, "selected": best_name, "leaky": leaky}


def train_all(ds: pd.DataFrame | None = None, use_mlflow: bool = True, tracking_uri: str | None = "local") -> dict:
    ctx = prepare(ds)
    kw = {"use_mlflow": use_mlflow, "tracking_uri": tracking_uri}
    train_baselines(ctx, **kw)
    train_gbm(ctx, **kw)
    train_nn(ctx, **kw)
    out = compare_models(ctx, **kw)
    out["ctx"] = ctx
    return out


# ------------------------------------------------------------------------------ SHAP
def _load_nn(ctx: Ctx):
    """Reload the persisted network + preprocessor (PyTorch state dict, or sklearn fallback)."""
    prep = joblib.load(MODELS_DIR / "mlp_preprocessor.joblib")
    Nte = prep.transform(ctx.Xte)
    pt_path = MODELS_DIR / "mlp_late_delivery.pt"
    if pt_path.exists():
        import torch
        p = json.loads((METRICS_DIR / "metrics_neural_network_mlp.json").read_text())["params"]
        net = TorchMLPClassifier(hidden=tuple(p["hidden"]), dropout=float(p["dropout"]))  # architecture actually selected
        net.model = net._net(Nte.shape[1])
        net.model.load_state_dict(torch.load(pt_path, weights_only=True))
        net.model.eval()
        return prep, net, Nte, "pytorch"
    return prep, joblib.load(MODELS_DIR / "mlp_late_delivery_sklearn.joblib"), Nte, "sklearn"


def run_shap(ctx: Ctx, n_sample: int = 3000, use_mlflow: bool = True, tracking_uri: str | None = "local") -> dict:
    import shap
    PLOTS.mkdir(parents=True, exist_ok=True)
    gbm = joblib.load(MODELS_DIR / "lightgbm_late_delivery.joblib")
    Lte = ctx.lgb_frame(ctx.Xte)
    sample = Lte.sample(min(n_sample, len(Lte)), random_state=RANDOM_SEED)
    explainer = shap.TreeExplainer(gbm)
    sv = explainer(sample)
    if sv.values.ndim == 3:
        sv = sv[:, :, 1]
    # consistency check: SHAP values + base value reproduce the model's raw (log-odds) output
    raw = gbm.booster_.predict(sample, raw_score=True)
    additivity_max_err = float(np.max(np.abs(sv.values.sum(1) + sv.base_values - raw)))
    imp = pd.DataFrame({"feature": sample.columns, "mean_abs_shap": np.abs(sv.values).mean(0)}).sort_values(
        "mean_abs_shap", ascending=False)
    imp.to_csv(METRICS_DIR / "shap_importance_lightgbm.csv", index=False)

    plt.figure()
    shap.plots.bar(sv, max_display=15, show=False)
    plt.title("LightGBM - global importance (mean |SHAP|, log-odds)", loc="left")
    save(plt.gcf(), PLOTS / "shap_bar_lightgbm.png")
    plt.figure()
    shap.plots.beeswarm(sv, max_display=15, show=False)
    plt.title("LightGBM - SHAP summary (direction and spread)", loc="left")
    save(plt.gcf(), PLOTS / "shap_beeswarm_lightgbm.png")
    top_num = [f for f in imp["feature"] if f in NUMERIC_FEATURES][:4]
    for f in top_num:
        plt.figure()
        shap.plots.scatter(sv[:, f], show=False, color=SERIES[0])
        plt.title(f"SHAP dependence - {f}", loc="left")
        save(plt.gcf(), PLOTS / f"shap_dependence_{f}.png")
    p = gbm.predict_proba(sample)[:, 1]
    hi, lo = int(np.argmax(p)), int(np.argmin(p))
    explained = {}
    for tag_, idx in [("high_risk", hi), ("low_risk", lo)]:
        plt.figure()
        shap.plots.waterfall(sv[idx], max_display=12, show=False)
        plt.title(f"Individual explanation - {tag_.replace('_', ' ')} order (p={p[idx]:.2f})", loc="left")
        save(plt.gcf(), PLOTS / f"shap_waterfall_{tag_}.png")
        order = sample.index[idx]
        explained[tag_] = {"probability": round(float(p[idx]), 4), "order_id": str(ctx.test.loc[order, "order_id"]),
                           "actual_late": int(ctx.test.loc[order, TARGET]),
                           "top_contributions": [{"feature": f, "shap": round(float(v), 4), "value": str(x)}
                                                 for f, v, x in sorted(zip(sample.columns, sv.values[idx], sample.iloc[idx]),
                                                                       key=lambda t: -abs(t[1]))[:8]]}

    nn_imp, nn_framework = None, None
    try:
        prep, net, Nte, nn_framework = _load_nn(ctx)
        rng = np.random.default_rng(RANDOM_SEED)
        names = prep.get_feature_names_out()
        if nn_framework == "pytorch":
            import torch
            bg = torch.tensor(Nte[rng.choice(len(Nte), 300, replace=False)], dtype=torch.float32)
            xs = torch.tensor(Nte[rng.choice(len(Nte), 600, replace=False)], dtype=torch.float32)
            vals = shap.GradientExplainer(net.model, bg).shap_values(xs)
            vals = np.asarray(vals).reshape(len(xs), -1)
            method = "GradientExplainer (expected gradients) on the logit output"
        else:
            bg = shap.sample(Nte, 100, random_state=RANDOM_SEED)
            xs = Nte[rng.choice(len(Nte), 200, replace=False)]
            vals = shap.KernelExplainer(lambda X: net.predict_proba(X)[:, 1], bg).shap_values(xs, nsamples=200)
            method = "KernelExplainer on predicted probability"
        enc = pd.DataFrame({"encoded_feature": names, "mean_abs_shap": np.abs(vals).mean(0)})
        enc["feature"] = enc["encoded_feature"].map(lambda n: next((c for c in CATEGORICAL_FEATURES if n.startswith(c + "_")), n))
        nn_imp = enc.groupby("feature")["mean_abs_shap"].sum().sort_values(ascending=False).reset_index()
        nn_imp.to_csv(METRICS_DIR / "shap_importance_mlp.csv", index=False)
        top = nn_imp.head(15).iloc[::-1]
        fig, ax = plt.subplots(figsize=(7, 4.8))
        ax.barh(top["feature"], top["mean_abs_shap"], color=SERIES[0], height=0.7)
        ax.set_xlabel("mean |SHAP| (one-hot groups summed)")
        ax.set_title("Neural network - global importance")
        save(fig, PLOTS / "shap_bar_mlp.png")
    except Exception as exc:  # recorded, not hidden
        log.warning("NN SHAP failed: %r", exc)
        method = f"failed: {exc!r}"

    lgb_rank = imp["feature"].tolist()
    agreement = None
    if nn_imp is not None:
        top10_l, top10_n = set(lgb_rank[:10]), set(nn_imp["feature"].head(10))
        agreement = {"top10_overlap": len(top10_l & top10_n), "shared": sorted(top10_l & top10_n)}
    res = {"lightgbm_top15": imp.head(15).round(5).to_dict(orient="records"), "individual": explained,
           "additivity_max_abs_error": additivity_max_err, "mlp_method": method if nn_imp is not None else method,
           "mlp_framework": nn_framework,
           "mlp_top15": nn_imp.head(15).round(5).to_dict(orient="records") if nn_imp is not None else None,
           "top10_agreement_lgbm_vs_mlp": agreement, "sample_size": len(sample)}
    write_json(res, METRICS_DIR / "shap_results.json")
    if use_mlflow:
        try:
            import json as _json
            import mlflow
            configure_mlflow(tracking_uri)
            run_id = _json.loads((METRICS_DIR / "metrics_gradient_boosting_lightgbm.json").read_text()).get("mlflow_run_id")
            if run_id:
                with mlflow.start_run(run_id=run_id):
                    for f in ["shap_bar_lightgbm.png", "shap_beeswarm_lightgbm.png", "shap_waterfall_high_risk.png",
                              "shap_waterfall_low_risk.png"]:
                        mlflow.log_artifact(str(PLOTS / f), artifact_path="shap")
                    mlflow.log_artifact(str(METRICS_DIR / "shap_importance_lightgbm.csv"), artifact_path="shap")
        except Exception as exc:
            log.warning("Could not attach SHAP artifacts to MLflow: %r", exc)
    return res
