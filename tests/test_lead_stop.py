"""Lead stop (B-15 development option): each lead keeps its own best epoch."""

import numpy as np


def _toy(L=3):
    from serein.features.graph import Graph
    from serein.features.prepare import GraphData

    rng = np.random.default_rng(0)
    T, N, F, K = 24, 40, 6, 4
    src = np.concatenate([rng.choice(np.delete(np.arange(N), i), K, replace=False)
                          for i in range(N)])
    g = Graph(src=src, dst=np.repeat(np.arange(N), K), dist_km=rng.uniform(5, 99, N * K),
              bearing=rng.uniform(0, 6.28, N * K),
              edge_attr=rng.normal(size=(N * K, 4)).astype(np.float32))
    X = rng.normal(size=(T, N, F)).astype(np.float32)
    Y = (2.4 + 0.5 * X[..., :L] + 0.3 * rng.normal(size=(T, N, L))).astype(np.float32)
    base = np.full((T, N, L), 2.4, np.float32)
    wind = rng.normal(size=(T, N, 2)).astype(np.float32)
    names = [f"f{i}" for i in range(F)]
    gd = GraphData(list(range(T)), list(range(N)), X, Y, base, wind, names,
                   np.zeros((T, N), int))
    return g, gd, names


def _trainer(g, names, L, **kw):
    from serein.models.train import TrainConfig, Trainer
    cfg = TrainConfig(epochs=8, patience=50, hidden=16, heads=2, **kw)
    return Trainer(len(names), L, g, names, cfg)


def test_lead_stop_takes_the_same_training_steps():
    """Only the choice of saved weights changes: the batch losses of every epoch are
    identical to the default run with the same seed."""
    g, gd, names = _toy()
    plain = _trainer(g, names, 3).fit(gd, gd, log=lambda *a: None)
    lead = _trainer(g, names, 3, lead_stop=True).fit(gd, gd, log=lambda *a: None)
    assert len(plain["history"]) == len(lead["history"]) == 8
    assert [h[1] for h in plain["history"]] == [h[1] for h in lead["history"]]


def test_lead_stop_forecasts_each_lead_from_its_own_weights():
    g, gd, names = _toy()
    tr = _trainer(g, names, 3, lead_stop=True)
    out = tr.fit(gd, gd, log=lambda *a: None)
    assert len(tr.lead_states) == 3 and all(0 <= e < 8 for e in out["best_epoch"])
    q = tr.predict(gd)
    for li, state in enumerate(tr.lead_states):
        tr.model.load_state_dict(state)
        assert np.array_equal(q[..., li, :], tr._predict_all(gd)[..., li, :])


def test_lead_stop_matches_per_lead_validation_minimum():
    g, gd, names = _toy()
    tr = _trainer(g, names, 3, lead_stop=True)
    out = tr.fit(gd, gd, log=lambda *a: None)
    losses = np.array([h[2] for h in out["history"]])   # [epochs, leads]
    assert out["best_epoch"] == losses.argmin(0).tolist()
    for li, state in enumerate(tr.lead_states):
        tr.model.load_state_dict(state)
        assert np.isclose(tr.evaluate_leads(gd)[li], losses[:, li].min())


def test_default_fit_has_no_lead_states():
    g, gd, names = _toy()
    tr = _trainer(g, names, 3)
    tr.fit(gd, gd, log=lambda *a: None)
    assert getattr(tr, "lead_states", None) is None


def test_lead_groups_share_one_epoch_chosen_on_their_pooled_loss():
    g, gd, names = _toy(L=4)
    tr = _trainer(g, names, 4, lead_stop=True, lead_groups=((0, 1), (2, 3)))
    out = tr.fit(gd, gd, log=lambda *a: None)
    ep = out["best_epoch"]
    assert ep[0] == ep[1] and ep[2] == ep[3]
    assert tr.lead_states[0] is tr.lead_states[1] and tr.lead_states[2] is tr.lead_states[3]
    losses = np.array([h[2] for h in out["history"]])   # [epochs, leads], equal counts
    assert ep[0] == int(losses[:, :2].mean(1).argmin())
    assert ep[2] == int(losses[:, 2:].mean(1).argmin())


def test_lead_groups_must_name_every_lead_once():
    import pytest
    g, gd, names = _toy()
    tr = _trainer(g, names, 3, lead_stop=True, lead_groups=((0, 1), (1, 2)))
    with pytest.raises(ValueError, match="every lead"):
        tr.fit(gd, gd, log=lambda *a: None)


def test_lead_groups_text():
    from serein.eval.backtest import _lead_groups
    assert _lead_groups("0,1;2,3") == ((0, 1), (2, 3))
    assert _lead_groups(None) is None and _lead_groups("") is None
