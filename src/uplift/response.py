import numpy as np
import optuna
import pandas as pd
from sklearn.metrics import log_loss

from uplift.lgbm import classifier, search_space
from uplift.methods import LgbmParams
from uplift.oof import oof_predict
from uplift.policy import MAILS


def arm_models_oof(
    x: np.ndarray,
    treatment: np.ndarray,
    outcome: np.ndarray,
    folds: np.ndarray,
    params: LgbmParams,
    seed: int,
    arms: tuple[int, ...] = MAILS,
) -> np.ndarray:
    treatment = np.asarray(treatment)
    outcome = np.asarray(outcome)

    def fit_predict(train: np.ndarray, test: np.ndarray) -> np.ndarray:
        pred = np.empty((int(test.sum()), len(arms)))
        for j, arm in enumerate(arms):
            rows = train & (treatment == arm)
            model = classifier(params, seed)
            model.fit(x[rows], outcome[rows])
            pred[:, j] = np.asarray(model.predict_proba(x[test]))[:, 1]
        return pred

    return oof_predict(fit_predict, folds)


def arm_log_loss(
    pred: np.ndarray,
    treatment: np.ndarray,
    outcome: np.ndarray,
    arms: tuple[int, ...] = MAILS,
) -> float:
    treatment = np.asarray(treatment)
    outcome = np.asarray(outcome)
    return float(
        sum(
            log_loss(outcome[treatment == arm], pred[treatment == arm, j], labels=[0, 1])
            for j, arm in enumerate(arms)
        )
    )


def tune(
    x: np.ndarray,
    treatment: np.ndarray,
    outcome: np.ndarray,
    folds: np.ndarray,
    n_trials: int,
    seed: int,
) -> tuple[LgbmParams, pd.DataFrame]:
    def objective(trial: optuna.Trial) -> float:
        pred = arm_models_oof(x, treatment, outcome, folds, search_space(trial), seed)
        return arm_log_loss(pred, treatment, outcome)

    study = optuna.create_study(direction="minimize", sampler=optuna.samplers.TPESampler(seed=seed))
    study.optimize(objective, n_trials=n_trials)
    return search_space(optuna.trial.FixedTrial(study.best_params)), study.trials_dataframe()
