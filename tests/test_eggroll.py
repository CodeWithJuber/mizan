"""EGGROLL (low-rank evolution strategies, arXiv:2511.16652) for MIZAN's own models:
rank-r perturbations rebuilt from seeds, applied as hooks, antithetic pairs with
sign-shaped fitness; it improves a non-differentiable score with no backpropagation."""

import pytest

torch = pytest.importorskip("torch")

from torch import nn  # noqa: E402

from tadbir.ruh_reader import eggroll, net  # noqa: E402


def test_settings_refuse_what_cannot_work():
    for bad in ({"population": 3}, {"rank": 0}, {"sigma": 0}, {"shaping": "rank"}):
        with pytest.raises(ValueError):
            eggroll.Settings(**bad)


def test_perturbations_are_rebuilt_from_their_seed():
    a1, b1 = eggroll.factors(7, 0, 3, 1, (5, 4), 2)
    a2, b2 = eggroll.factors(7, 0, 3, 1, (5, 4), 2)
    assert torch.equal(a1, a2) and torch.equal(b1, b2)
    other, _ = eggroll.factors(7, 0, 4, 1, (5, 4), 2)
    assert not torch.equal(a1, other)
    assert a1.shape == (5, 2) and b1.shape == (4, 2)


def test_the_hook_equals_the_perturbed_matrix():
    torch.manual_seed(0)
    layer = nn.Linear(6, 5, bias=True)
    x = torch.randn(3, 6)
    settings = eggroll.Settings(population=2, sigma=0.3, rank=3)
    a, b = eggroll.factors(1, 2, 0, 0, (5, 6), 3)
    full = layer.weight + settings.sigma * (a @ b.T) / 3**0.5
    expected = x @ full.T + layer.bias
    with eggroll.perturbed([("l", layer)], 1, 2, 0, +1, settings):
        got = layer(x)
    assert torch.allclose(got, expected, atol=1e-5)
    assert torch.allclose(layer(x), x @ layer.weight.T + layer.bias)  # hook removed


def classify_data(seed=0, n=200):
    generator = torch.Generator().manual_seed(seed)
    x = torch.randn(n, 8, generator=generator)
    truth = (x[:, 0] + x[:, 1] > 0).long() + (x[:, 2] > 0.5).long()  # three classes
    return x, truth


def test_it_learns_a_score_no_gradient_reaches():
    x, truth = classify_data()
    torch.manual_seed(1)
    model = nn.Sequential(nn.Linear(8, 16), nn.Tanh(), nn.Linear(16, 3))

    def accuracy(m):  # argmax: not differentiable
        return float((m(x).argmax(-1) == truth).float().mean())

    before = accuracy(model)
    settings = eggroll.Settings(population=40, sigma=0.05, rank=2, lr=0.05)
    history = eggroll.tune(model, accuracy, settings, steps=40, seed=3)
    assert history[-1]["fitness"] > before + 0.15
    assert all(p.grad is None for p in model.parameters())  # no backpropagation at all


def test_the_same_seed_gives_the_same_weights_bit_for_bit():
    x, truth = classify_data()

    def run():
        torch.manual_seed(1)
        model = nn.Sequential(nn.Linear(8, 4), nn.Tanh(), nn.Linear(4, 3))
        accuracy = lambda m: float((m(x).argmax(-1) == truth).float().mean())  # noqa: E731
        eggroll.tune(model, accuracy, eggroll.Settings(population=8), steps=3, seed=9)
        return [p.detach().clone() for p in model.parameters()]

    assert all(torch.equal(a, b) for a, b in zip(run(), run(), strict=True))


def test_on_the_reader_only_its_linear_layers_move():
    torch.manual_seed(7)
    small = {"d_model": 32, "layers": 2, "heads": 2, "d_ff": 64, "context": 32, "dropout": 0.0}
    reader = net.Reader(net.Config(**small)).eval()
    embedding = reader.embed.weight.detach().clone() if hasattr(reader, "embed") else None
    linears = {n: m.weight.detach().clone() for n, m in eggroll.targets(reader)}
    text = torch.tensor([[net.lang_token(0), *b"salam alaikum"]])

    def fitness(model):  # the text's log-likelihood: fine-grained, still no gradient
        logits, _ = model(text[:, :-1])
        return float(logits.log_softmax(-1).gather(-1, text[:, 1:, None]).mean())

    eggroll.tune(reader, fitness, eggroll.Settings(population=4, sigma=0.02), steps=2)
    moved = [n for n, m in eggroll.targets(reader) if not torch.equal(m.weight, linears[n])]
    assert moved  # its linear layers changed
    if embedding is not None:
        assert torch.equal(reader.embed.weight, embedding)  # the (tied) embedding did not
