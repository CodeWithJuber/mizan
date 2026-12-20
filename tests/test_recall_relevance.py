"""Each line recalled from another chat says which of the request's words it
was recalled for, so the person can see why it was used (#126)."""

import pytest

from memory.dhikr import DhikrMemorySystem


@pytest.mark.asyncio
async def test_a_recalled_line_names_the_words_it_was_recalled_for(tmp_path):
    memory = DhikrMemorySystem(db_path=str(tmp_path / "memory.db"))
    await memory.authorize_session("old", "alice", create=True)
    await memory.save_message("old", "user", "I work at a bakery in Dubai.")
    [found] = await memory.recall_conversations(
        "alice", "which bakery do I work at", exclude_session="new"
    )
    assert found["content"] == "I work at a bakery in Dubai."
    assert "bakery" in found["because"]
