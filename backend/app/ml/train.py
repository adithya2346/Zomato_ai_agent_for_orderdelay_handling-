from __future__ import annotations

import copy
import json
import logging
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import torch
from sklearn.dummy import DummyClassifier, DummyRegressor
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    brier_score_loss,
    f1_score,
    mean_absolute_error,
    precision_score,
    r2_score,
    recall_score,
    roc_auc_score,
    root_mean_squared_error,
)
from torch import nn
from torch.utils.data import DataLoader, TensorDataset

from app.ml.data_generator import generate_synthetic_dataset
from app.ml.model import DeliveryRiskNet
from app.ml.preprocessing import PreparedSplits, prepare_datasets

logger = logging.getLogger(__name__)

DEFAULT_ARTIFACTS_DIR = Path(__file__).resolve().parent / "artifacts"
MODEL_VERSION = "v1.0.0-synthetic"


def _set_seed(seed: int) -> None:
    np.random.seed(seed)
    torch.manual_seed(seed)


def _compute_regression_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, float]:
    return {
        "mae": round(float(mean_absolute_error(y_true, y_pred)), 4),
        "rmse": round(float(root_mean_squared_error(y_true, y_pred)), 4),
        "r2": round(float(r2_score(y_true, y_pred)), 4),
    }


def _compute_classification_metrics(y_true: np.ndarray, y_prob: np.ndarray) -> dict[str, float]:
    y_pred = (y_prob >= 0.5).astype(int)
    return {
        "accuracy": round(float(accuracy_score(y_true, y_pred)), 4),
        "precision": round(float(precision_score(y_true, y_pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, y_pred, zero_division=0)), 4),
        "f1_score": round(float(f1_score(y_true, y_pred, zero_division=0)), 4),
        "roc_auc": round(float(roc_auc_score(y_true, y_prob)), 4),
        "pr_auc": round(float(average_precision_score(y_true, y_prob)), 4),
        "brier_score": round(float(brier_score_loss(y_true, y_prob)), 4),
    }


def _evaluate_baselines(splits: PreparedSplits) -> dict[str, Any]:
    dummy_reg = DummyRegressor(strategy="mean")
    dummy_reg.fit(splits.X_train, splits.y_delay_train)
    dummy_reg_pred = np.maximum(0.0, dummy_reg.predict(splits.X_test))

    ridge_reg = Ridge(alpha=1.0)
    ridge_reg.fit(splits.X_train, splits.y_delay_train)
    ridge_reg_pred = np.maximum(0.0, ridge_reg.predict(splits.X_test))

    dummy_clf = DummyClassifier(strategy="most_frequent")
    dummy_clf.fit(splits.X_train, splits.y_breach_train)
    dummy_clf_prob = dummy_clf.predict_proba(splits.X_test)[:, 1]

    logreg_clf = LogisticRegression(max_iter=1000, random_state=42)
    logreg_clf.fit(splits.X_train, splits.y_breach_train)
    logreg_clf_prob = logreg_clf.predict_proba(splits.X_test)[:, 1]

    return {
        "regression": {
            "dummy_mean": _compute_regression_metrics(splits.y_delay_test, dummy_reg_pred),
            "ridge_linear": _compute_regression_metrics(splits.y_delay_test, ridge_reg_pred),
        },
        "classification": {
            "dummy_majority": _compute_classification_metrics(
                splits.y_breach_test, dummy_clf_prob
            ),
            "logistic_regression": _compute_classification_metrics(
                splits.y_breach_test, logreg_clf_prob
            ),
        },
    }


def train_and_evaluate(
    n_samples: int = 25000,
    seed: int = 42,
    max_epochs: int = 45,
    batch_size: int = 256,
    patience: int = 6,
    artifacts_dir: Path | None = None,
) -> dict[str, Any]:
    """Generate synthetic data, train dual-head PyTorch model, evaluate, and save artifacts."""
    _set_seed(seed)
    device = torch.device("cpu")
    target_dir = artifacts_dir or DEFAULT_ARTIFACTS_DIR
    target_dir.mkdir(parents=True, exist_ok=True)

    df = generate_synthetic_dataset(n_samples=n_samples, seed=seed)
    splits = prepare_datasets(df, seed=seed)

    train_ds = TensorDataset(
        torch.from_numpy(splits.X_train),
        torch.from_numpy(splits.y_delay_train),
        torch.from_numpy(splits.y_breach_train),
    )
    train_loader = DataLoader(train_ds, batch_size=batch_size, shuffle=True)

    X_val_t = torch.from_numpy(splits.X_val).to(device)
    y_delay_val_t = torch.from_numpy(splits.y_delay_val).to(device)
    y_breach_val_t = torch.from_numpy(splits.y_breach_val).to(device)

    hidden_dims = (128, 64, 32)
    dropout = 0.15
    model = DeliveryRiskNet(
        input_dim=splits.X_train.shape[1],
        hidden_dims=hidden_dims,
        dropout=dropout,
    ).to(device)

    reg_criterion = nn.SmoothL1Loss(beta=2.0)
    clf_criterion = nn.BCEWithLogitsLoss()
    optimizer = torch.optim.AdamW(model.parameters(), lr=1e-3, weight_decay=1e-4)
    scheduler = torch.optim.lr_scheduler.ReduceLROnPlateau(
        optimizer, mode="min", factor=0.5, patience=2
    )

    best_val_loss = float("inf")
    best_state = copy.deepcopy(model.state_dict())
    epochs_without_improvement = 0
    best_epoch = 0

    for epoch in range(1, max_epochs + 1):
        model.train()
        for xb, yb_delay, yb_breach in train_loader:
            xb = xb.to(device)
            yb_delay = yb_delay.to(device)
            yb_breach = yb_breach.to(device)

            optimizer.zero_grad()
            pred_delay, pred_logit = model(xb)
            loss_reg = reg_criterion(pred_delay, yb_delay)
            loss_clf = clf_criterion(pred_logit, yb_breach)
            loss = 0.5 * loss_reg + 2.0 * loss_clf
            loss.backward()
            optimizer.step()

        model.eval()
        with torch.no_grad():
            val_delay, val_logit = model(X_val_t)
            val_loss_reg = reg_criterion(val_delay, y_delay_val_t)
            val_loss_clf = clf_criterion(val_logit, y_breach_val_t)
            val_loss = float((0.5 * val_loss_reg + 2.0 * val_loss_clf).item())

        scheduler.step(val_loss)

        if val_loss < best_val_loss - 1e-4:
            best_val_loss = val_loss
            best_state = copy.deepcopy(model.state_dict())
            best_epoch = epoch
            epochs_without_improvement = 0
        else:
            epochs_without_improvement += 1
            if epochs_without_improvement >= patience:
                logger.info("Early stopping triggered at epoch %d (best=%d)", epoch, best_epoch)
                break

    model.load_state_dict(best_state)
    model.eval()

    with torch.no_grad():
        test_delay_t, test_logit_t = model(torch.from_numpy(splits.X_test).to(device))
        test_delay_pred = np.maximum(0.0, test_delay_t.cpu().numpy())
        test_breach_prob = torch.sigmoid(test_logit_t).cpu().numpy()

    pytorch_reg_metrics = _compute_regression_metrics(splits.y_delay_test, test_delay_pred)
    pytorch_clf_metrics = _compute_classification_metrics(splits.y_breach_test, test_breach_prob)
    baselines = _evaluate_baselines(splits)

    checkpoint = {
        "model_state_dict": model.state_dict(),
        "input_dim": splits.X_train.shape[1],
        "hidden_dims": hidden_dims,
        "dropout": dropout,
        "feature_names": splits.feature_names,
        "model_version": MODEL_VERSION,
    }
    torch.save(checkpoint, target_dir / "delivery_risk_model.pt")
    joblib.dump(splits.preprocessor, target_dir / "preprocessor.joblib")

    report: dict[str, Any] = {
        "model_version": MODEL_VERSION,
        "prototype_disclaimer": (
            "Metrics are evaluated on a synthetic-data test split and do not "
            "represent production Zomato accuracy."
        ),
        "dataset": {
            "total_samples": len(df),
            "train_samples": len(splits.X_train),
            "val_samples": len(splits.X_val),
            "test_samples": len(splits.X_test),
            "sla_breach_rate": round(float(df["is_sla_breached"].mean()), 4),
            "mean_delay_minutes": round(float(df["actual_delay_minutes"].mean()), 4),
            "random_seed": seed,
        },
        "training": {
            "device": str(device),
            "best_epoch": best_epoch,
            "best_val_loss": round(best_val_loss, 4),
        },
        "pytorch_model": {
            "regression": pytorch_reg_metrics,
            "classification": pytorch_clf_metrics,
        },
        "baselines": baselines,
    }

    with (target_dir / "metrics_report.json").open("w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    return report


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    result = train_and_evaluate()
    print(json.dumps(result, indent=2))
