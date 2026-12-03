import numpy as np

from edge_vs_cost.labels import make_labels


def test_forward_return_and_thresholds(bars):
    lab = make_labels(bars, horizon=15, round_trip_cost_bps=6.5, k=1.0)
    t = bars.index[20]
    expected = np.log(bars["close"].iloc[35] / bars["close"].iloc[20])
    assert np.isclose(lab.loc[t, "fwd_ret"], expected)
    assert lab.loc[t, "label_end"] == bars.index[35]

    valid = lab.dropna()
    assert (valid.loc[valid["fwd_ret"] > 6.5e-4, "label"] == 1).all()
    assert (valid.loc[valid["fwd_ret"] < -6.5e-4, "label"] == -1).all()
    assert (valid.loc[valid["fwd_ret"].abs() <= 6.5e-4, "label"] == 0).all()


def test_no_label_crosses_session_close(bars):
    lab = make_labels(bars, horizon=15)
    minute = bars.index.strftime("%H:%M")
    assert lab.loc[minute >= "15:15", "label"].isna().all()
    assert lab.loc[minute < "15:15", "label"].notna().all()
    assert (lab["label_end"].dropna().dt.normalize().values
            == lab.dropna().index.normalize().values).all()
