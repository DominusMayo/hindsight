"""``builtin_journal``: every write the built-in memory tool commits is appended to a file in the
Hermes home with what it wrote, what it replaced or removed, and the tool call that made it. A client
that takes a turn back reads the journal to put MEMORY.md / USER.md back as they were."""

import json

JOURNAL = {"builtin_journal": True, "prefetch_waits_for_retain": False}


def _journal(home) -> list[dict]:
    path = home / "hindsight" / "builtin-writes.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_off_by_default_writes_no_journal(provider, hermes_env):
    instance, _ = provider({"prefetch_waits_for_retain": False})
    instance.on_memory_write("add", "memory", "Deploys go through Fly.io")
    instance.shutdown()

    assert _journal(hermes_env) == []


def test_every_action_is_journaled_with_what_it_replaced(provider, hermes_env):
    instance, _ = provider(JOURNAL)
    meta = {"session_id": "s-1", "tool_call_id": "call-1", "execution_context": "foreground"}
    instance.on_memory_write("add", "memory", "Ada likes tea", metadata=meta)
    instance.on_memory_write(
        "replace",
        "user",
        "Ada likes coffee",
        metadata={**meta, "tool_call_id": "call-2", "previous_content": "Ada likes tea"},
    )
    instance.on_memory_write(
        "remove", "memory", "", metadata={**meta, "tool_call_id": "call-3", "previous_content": "Ada likes coffee"}
    )
    instance.shutdown()

    rows = _journal(hermes_env)
    assert [(r["action"], r["target"], r["content"], r["previous"], r["tool_call_id"]) for r in rows] == [
        ("add", "memory", "Ada likes tea", "", "call-1"),
        ("replace", "user", "Ada likes coffee", "Ada likes tea", "call-2"),
        ("remove", "memory", "", "Ada likes coffee", "call-3"),
    ]
    assert {r["session_id"] for r in rows} == {"s-1"}
    assert all(r["context"] == "foreground" and r["at"] > 0 for r in rows)


def test_a_write_of_an_interrupted_turn_is_journaled_at_once(provider, hermes_env):
    """The turn may never sync (Hermes skips an interrupted one); the file was changed all the same."""
    instance, _ = provider({**JOURNAL, "turn_documents": True})
    instance.on_turn_start(1, "q")
    instance.on_memory_write("add", "memory", "half a thought", metadata={"tool_call_id": "call-9"})

    assert [r["tool_call_id"] for r in _journal(hermes_env)] == ["call-9"]
    instance.shutdown()


def test_writes_kept_out_of_the_bank_are_journaled_all_the_same(provider, hermes_env):
    """``mirror_builtin_memory: false`` keeps the bank clean; the file still changes and can be undone."""
    instance, _ = provider({**JOURNAL, "mirror_builtin_memory": False})
    instance.on_memory_write("add", "memory", "kept local", metadata={"tool_call_id": "call-5"})
    instance.shutdown()

    assert [r["tool_call_id"] for r in _journal(hermes_env)] == ["call-5"]


def test_the_session_id_falls_back_to_the_providers_own(provider, hermes_env):
    instance, _ = provider(JOURNAL)
    instance.on_memory_write("add", "memory", "x")
    instance.shutdown()

    assert _journal(hermes_env)[0]["session_id"] == "session-1"


def test_the_journal_is_cut_back_to_its_newest_lines(provider, hermes_env, monkeypatch):
    import hindsight_hermes

    monkeypatch.setattr(hindsight_hermes, "BUILTIN_JOURNAL_KEEP", 3)
    instance, _ = provider(JOURNAL)
    for n in range(7):
        instance.on_memory_write("add", "memory", f"entry {n}")
    instance.shutdown()

    assert [r["content"] for r in _journal(hermes_env)] == ["entry 4", "entry 5", "entry 6"]
