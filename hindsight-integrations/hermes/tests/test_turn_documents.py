"""``turn_documents``: every turn is its own document named after the turn, so a client can make
the bank forget one turn (an undo, an edit) by deleting that document — the server deletes the
memories extracted from it with it. Writes the agent makes during a turn are held until the turn
completes and filed under it, so they are forgotten with it."""

import json

TURN_DOCS = {"turn_documents": True, "prefetch_waits_for_retain": False}


def _messages(turn_id: str | None = None, uid: str = "uid-1", text: str = "q") -> list[dict]:
    """A transcript as Hermes hands it to ``sync_turn``: the turn's user row carries its uid and,
    when the client named the turn, the submission id in its display metadata."""
    meta = {"submission_id": turn_id} if turn_id else {}
    return [
        {"role": "user", "content": "earlier", "message_uid": "uid-0", "display_metadata": {"submission_id": "old"}},
        {"role": "assistant", "content": "earlier answer", "message_uid": "uid-0a"},
        {"role": "user", "content": text, "message_uid": uid, "display_metadata": meta},
        {"role": "assistant", "content": "a", "message_uid": f"{uid}-a"},
    ]


def _items(fake) -> list[tuple[str | None, dict]]:
    return [(call.get("document_id"), call["items"][0]) for call in fake.retains]


def test_off_by_default_keeps_the_session_document(provider):
    instance, fake = provider({"prefetch_waits_for_retain": False})
    instance.sync_turn("q", "a", messages=_messages("turn-A"))
    instance.shutdown()

    [(document_id, item)] = _items(fake)
    assert document_id == "session-1"
    assert item["update_mode"] == "append"


def test_a_turn_is_its_own_document_named_after_the_turn(provider):
    instance, fake = provider(TURN_DOCS)
    instance.sync_turn("q", "a", messages=_messages("turn-A"))
    instance.sync_turn("q2", "a2", messages=_messages("turn-B", uid="uid-2", text="q2"))
    instance.shutdown()

    (first_id, first), (second_id, second) = _items(fake)
    assert (first_id, second_id) == ("turn:turn-A", "turn:turn-B")
    # Never appended: an append would merge the turn with the ones before it.
    assert "update_mode" not in first and "update_mode" not in second
    assert "turn:turn-A" in first["tags"] and "session:session-1" in first["tags"]
    # Only this turn's messages, not the session so far.
    assert [m["content"] for m in json.loads(second["content"])] == ["User: q2", "Assistant: a2"]
    assert instance._session_turns == []


def test_a_turn_the_client_did_not_name_is_named_by_its_message_uid(provider):
    instance, fake = provider(TURN_DOCS)
    instance.sync_turn("q", "a", messages=_messages(None, uid="uid-9"))
    instance.shutdown()

    [(document_id, _)] = _items(fake)
    assert document_id == "turn:uid-9"


def test_a_turn_the_gateway_started_is_named_by_its_input_owner(provider):
    """A background process completing starts a turn with no submission id; the transcript row
    carries the gateway's input owner, and a client reads it there."""
    messages = _messages(None, uid="uid-7")
    messages[-2]["display_metadata"] = {"gateway_input_owner": "owner-7", "display_text": "Background Process Finished"}
    instance, fake = provider(TURN_DOCS)
    instance.sync_turn("q", "a", messages=messages)
    instance.shutdown()

    [(document_id, _)] = _items(fake)
    assert document_id == "turn:owner-7"


def test_the_submission_id_wins_over_the_input_owner(provider):
    messages = _messages("turn-A")
    messages[-2]["display_metadata"]["gateway_input_owner"] = "owner-1"
    instance, fake = provider(TURN_DOCS)
    instance.sync_turn("q", "a", messages=messages)
    instance.shutdown()

    [(document_id, _)] = _items(fake)
    assert document_id == "turn:turn-A"


def test_without_a_transcript_the_turn_is_retained_as_before(provider):
    instance, fake = provider(TURN_DOCS)
    instance.sync_turn("q", "a")
    instance.shutdown()

    [(document_id, item)] = _items(fake)
    assert document_id == "session-1"
    assert item["update_mode"] == "append"


def test_a_builtin_memory_write_is_filed_under_its_turn(provider):
    instance, fake = provider(TURN_DOCS)
    instance.on_turn_start(1, "q")
    instance.on_memory_write("add", "memory", "Deploys go through Fly.io")
    instance._retain_queue.join()
    assert fake.retains == []  # held until the turn completes

    instance.sync_turn("q", "a", messages=_messages("turn-A"))
    instance.shutdown()

    (turn_id, _), (write_id, write) = _items(fake)
    assert (turn_id, write_id) == ("turn:turn-A", "turn:turn-A:1")
    assert write["content"] == "Deploys go through Fly.io"
    assert "turn:turn-A" in write["tags"] and "builtin-memory" in write["tags"]


def test_a_retain_tool_call_is_filed_under_its_turn(provider):
    instance, fake = provider(TURN_DOCS)
    instance.on_turn_start(1, "q")
    result = json.loads(instance.handle_tool_call("hindsight_retain", {"content": "Ada likes tea", "tags": ["drink"]}))
    assert result["result"] == "Memory queued for storage."
    instance.sync_turn("q", "a", messages=_messages("turn-A"))
    instance.shutdown()

    (_, _), (write_id, write) = _items(fake)
    assert write_id == "turn:turn-A:1"
    assert write["tags"] == ["drink", "turn:turn-A"]


def test_writes_of_an_interrupted_turn_are_dropped_with_it(provider):
    """Hermes skips the sync of an interrupted turn; its writes are as partial as its answer."""
    instance, fake = provider(TURN_DOCS)
    instance.on_turn_start(1, "first")
    instance.on_memory_write("add", "memory", "half a thought")
    instance.on_turn_start(2, "second")
    instance.sync_turn("second", "a", messages=_messages("turn-B", text="second"))
    instance.shutdown()

    assert [document_id for document_id, _ in _items(fake)] == ["turn:turn-B"]


def test_a_sync_that_runs_after_the_next_turn_opened_keeps_its_own_writes(provider):
    """The sync runs on Hermes' background worker: the next turn may already be open."""
    instance, fake = provider(TURN_DOCS)
    instance.on_turn_start(1, "first")
    instance.on_memory_write("add", "memory", "from the first turn")
    instance.on_turn_start(2, "second")
    instance.on_memory_write("add", "memory", "from the second turn")
    instance.sync_turn("first", "a", messages=_messages("turn-A", text="first"))
    instance.sync_turn("second", "b", messages=_messages("turn-B", uid="uid-2", text="second"))
    instance.shutdown()

    filed = {document_id: item["content"] for document_id, item in _items(fake) if document_id.count(":") == 2}
    assert filed == {"turn:turn-A:1": "from the first turn", "turn:turn-B:1": "from the second turn"}


def test_a_write_outside_any_turn_is_written_at_once(provider):
    instance, fake = provider(TURN_DOCS)
    instance.on_memory_write("add", "memory", "set up by hand")
    instance.shutdown()

    [(document_id, item)] = _items(fake)
    assert document_id is None
    assert item["content"] == "set up by hand"


def test_held_writes_survive_auto_retain_off(provider):
    """Turning automatic turn retains off must not lose writes the agent asked for explicitly."""
    instance, fake = provider({**TURN_DOCS, "auto_retain": False})
    instance.on_turn_start(1, "q")
    instance.on_memory_write("add", "memory", "keep me")
    instance.sync_turn("q", "a", messages=_messages("turn-A"))
    instance.shutdown()

    [(document_id, item)] = _items(fake)
    assert document_id == "turn:turn-A:1"
    assert item["content"] == "keep me"
