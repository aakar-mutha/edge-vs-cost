import pandas as pd
import pytest

from edge_vs_cost.cv import walk_forward
from edge_vs_cost.labels import make_labels
from conftest import make_bars


@pytest.fixture(scope="module")
def data():
    bars = make_bars("2023-01-02", n_days=520)  # ~2 years of trading days
    lab = make_labels(bars, horizon=15)
    folds = walk_forward(bars.index, lab["label_end"], train_months=12, val_months=1,
                         test_months=1, embargo_days=1, holdout_months=3)
    return bars, lab, folds


def test_produces_rolling_folds(data):
    _, _, folds = data
    assert len(folds) >= 5
    starts = [f.test_start for f in folds]
    assert starts == sorted(starts)


def test_no_training_label_reaches_validation_or_test(data):
    bars, lab, folds = data
    for f in folds:
        first_val = bars.index[f.val].min()
        assert (lab["label_end"].iloc[f.train] < first_val).all()
        assert lab["label"].iloc[f.train].notna().all()


def test_splits_are_ordered_disjoint_and_embargoed(data):
    bars, _, folds = data
    day = bars.index.normalize()
    all_days = day.unique()
    for f in folds:
        tr, va, te = (set(day[x].unique()) for x in (f.train, f.val, f.test))
        assert not (tr & va) and not (va & te) and not (tr & te)
        assert max(tr) < min(va) < min(te)
        # at least one whole trading day left out between each pair of splits
        assert all_days.get_loc(min(va)) - all_days.get_loc(max(tr)) >= 2
        assert all_days.get_loc(min(te)) - all_days.get_loc(max(va)) >= 2


def test_holdout_never_used(data):
    bars, _, folds = data
    last_day = bars.index.normalize().max()
    holdout_start = last_day - pd.DateOffset(months=3) + pd.Timedelta(days=1)
    for f in folds:
        used = bars.index[list(f.train) + list(f.val) + list(f.test)]
        assert used.max() < holdout_start
