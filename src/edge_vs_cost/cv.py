"""Purged walk-forward splitter with embargo (plan §6)."""

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass
class Fold:
    train: np.ndarray  # integer positions into the frame passed to `walk_forward`
    val: np.ndarray
    test: np.ndarray
    test_start: pd.Timestamp
    test_end: pd.Timestamp


def walk_forward(
    index: pd.DatetimeIndex,
    label_end: pd.Series | np.ndarray,
    train_months: int = 12,
    val_months: int = 1,
    test_months: int = 1,
    step_months: int = 1,
    embargo_days: int = 1,
    holdout_months: int = 3,
) -> list[Fold]:
    """Rolling train | val | test folds over trading days.

    - Training rows whose label window [t, label_end] reaches into val/test are purged.
    - `embargo_days` trading days are left out between train->val and val->test.
    - The last `holdout_months` are never part of any fold.
    """
    index = pd.DatetimeIndex(index)
    label_end = pd.DatetimeIndex(np.asarray(label_end))
    days = pd.DatetimeIndex(index.normalize().unique()).sort_values()
    day_of_row = index.normalize()

    holdout_start = days[-1] - pd.DateOffset(months=holdout_months) + pd.Timedelta(days=1)
    usable = days[days < holdout_start]

    folds = []
    start = usable[0]
    while True:
        train_end = start + pd.DateOffset(months=train_months)
        val_end = train_end + pd.DateOffset(months=val_months)
        test_end = val_end + pd.DateOffset(months=test_months)
        if test_end > usable[-1] + pd.Timedelta(days=1):
            break

        train_days = usable[(usable >= start) & (usable < train_end)]
        val_days = usable[(usable >= train_end) & (usable < val_end)][embargo_days:]
        test_days = usable[(usable >= val_end) & (usable < test_end)][embargo_days:]
        if len(train_days) == 0 or len(val_days) == 0 or len(test_days) == 0:
            break

        in_train = day_of_row.isin(train_days)
        # purge: a training label must be fully known before the first val bar
        first_val_bar = index[day_of_row.isin(val_days)].min()
        in_train &= ~(label_end >= first_val_bar)
        # unlabelled rows (NaT label_end) are never trained on
        in_train &= ~label_end.isna()

        folds.append(Fold(
            train=np.flatnonzero(in_train),
            val=np.flatnonzero(day_of_row.isin(val_days)),
            test=np.flatnonzero(day_of_row.isin(test_days)),
            test_start=test_days[0],
            test_end=test_days[-1],
        ))
        start = start + pd.DateOffset(months=step_months)
    return folds
