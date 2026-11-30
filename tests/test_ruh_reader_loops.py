"""A looped Ruh reader (after Inkling 2's recurrent core): an experiment option.

The first ``prelude`` blocks run once, the middle ones ``loops`` times with shared
weights, the last ``coda`` once; a low-rank message carries each pass into the next.
The default config is the plain reader, unchanged, so gated weights stay as they are.
"""

import pytest

torch = pytest.importorskip("torch")

from tadbir.ruh_reader import net  # noqa: E402

SMALL = {"d_model": 64, "layers": 4, "heads": 4, "d_ff": 128, "context": 32, "dropout": 0.0}


def reader(**changes):
    torch.manual_seed(7)
    return net.Reader(net.Config(**{**SMALL, **changes})).eval()


def test_the_default_is_the_plain_reader():
    plain = reader()
    assert plain.visits() == 4 and plain.message is None
    assert [index for index, _ in plain._schedule()] == [0, 1, 2, 3]


def test_a_looped_core_shares_its_weights():
    plain, looped = reader(), reader(prelude=1, coda=1, loops=3, message_rank=8)
    assert looped.visits() == 1 + 2 * 3 + 1
    assert [index for index, _ in looped._schedule()] == [0, 1, 2, 1, 2, 1, 2, 3]
    # Only the message gate is new: three passes cost no more stored blocks.
    message = sum(p.numel() for p in looped.message.parameters())
    assert looped.parameters_count() == plain.parameters_count() + message


def test_the_message_starts_as_a_no_op():
    with_message = reader(prelude=1, coda=1, loops=3, message_rank=8)
    without = reader(prelude=1, coda=1, loops=3)
    without.load_state_dict(
        {k: v for k, v in with_message.state_dict().items() if not k.startswith("message.")},
        strict=True,
    )
    tokens = torch.tensor([[net.lang_token(0), *b"salam alaikum"]])
    a, _ = with_message(tokens)
    b, _ = without(tokens)
    # Closed forget gate (sigmoid(-4) ≈ 0.018) and a zero write: nearly the plain loop.
    assert torch.allclose(a, b, atol=0.05)


def test_cached_decoding_matches_the_full_pass():
    looped = reader(prelude=1, coda=1, loops=3, message_rank=8)
    with torch.no_grad():
        for _ in range(3):  # give the message real weights
            for p in looped.message.parameters():
                p.add_(torch.randn_like(p) * 0.05)
        tokens = torch.tensor([[net.lang_token(1), *b"hello world"]])
        full, _ = looped(tokens)
        logits, cache = looped(tokens[:, :5])
        steps = [logits[:, -1]]
        for position in range(5, tokens.shape[1]):
            logits, cache = looped(tokens[:, position : position + 1], cache)
            steps.append(logits[:, -1])
        assert len(cache) == looped.visits()
        assert torch.allclose(full[:, 4:], torch.stack(steps, dim=1), atol=1e-5)


def test_a_looped_reader_learns():
    looped = reader(prelude=1, coda=1, loops=3, message_rank=8)
    looped.train()
    tokens = torch.tensor([[net.lang_token(0), *b"the cat sat on the mat"]])
    optimizer = torch.optim.AdamW(looped.parameters(), lr=3e-3)
    losses = []
    for _ in range(25):
        logits, _ = looped(tokens[:, :-1])
        loss = torch.nn.functional.cross_entropy(
            logits.reshape(-1, logits.shape[-1]), tokens[:, 1:].reshape(-1)
        )
        optimizer.zero_grad()
        loss.backward()
        optimizer.step()
        losses.append(loss.item())
    assert losses[-1] < losses[0] * 0.5
    assert looped.message.write.weight.abs().sum() > 0  # the message learned too


@pytest.mark.parametrize(
    "bad", [{"loops": 0}, {"prelude": 2, "coda": 2}, {"message_rank": -1}, {"prelude": -1}]
)
def test_an_impossible_loop_is_refused(bad):
    with pytest.raises(ValueError):
        net.Config(**{**SMALL, **bad})


def test_a_looped_reader_saves_and_loads(tmp_path):
    looped = reader(prelude=1, coda=1, loops=2, message_rank=4)
    path = tmp_path / "reader.pt"
    net.save(looped, path)
    loaded = net.load(path).eval()
    assert loaded.config == looped.config
    tokens = torch.tensor([[net.lang_token(0), *b"abc"]])
    assert torch.equal(loaded(tokens)[0], looped(tokens)[0])
