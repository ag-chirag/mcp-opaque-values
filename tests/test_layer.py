import json

import pytest
from mcp import Client

from opaque_values import MARK, AliasTable, OpaqueLayer, UnknownAlias
from opaque_values.demo_servers import build_browser, build_tracker, ticket_id
from opaque_values.session import Conversation

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


async def _conversation(layer, count=5):
    tracker, browser = build_tracker(count), build_browser()
    clients = [Client(tracker), Client(browser)]
    for client in clients:
        await client.__aenter__()
    conversation = Conversation(clients, layer)
    await conversation.start()
    return conversation, tracker, browser, clients


async def _close(clients):
    for client in reversed(clients):
        await client.__aexit__(None, None, None)


async def test_the_mark_reaches_the_client_in_both_schemas():
    conversation, _, _, clients = await _conversation(None)
    tools = {t["name"]: t for t in conversation.tools}
    ticket = tools["list_tickets"]["outputSchema"]["$defs"]["Ticket"]["properties"]
    assert ticket["id"][MARK] is True and ticket["url"][MARK] is True
    assert MARK not in ticket["title"]
    assert tools["close_ticket"]["inputSchema"]["properties"]["ticket_id"][MARK] is True
    await _close(clients)


async def test_model_reads_aliases_and_server_gets_real_values():
    conversation, tracker, _, clients = await _conversation(OpaqueLayer())
    text = await conversation.call("list_tickets", {})
    assert ticket_id(1) not in text and "tracker.example.com" not in text
    first = json.loads(text)["tickets"][0]
    assert first["id"] == "id-1" and first["title"] == "Billing problem 1"
    assert first["assignee_id"] == "assignee_id-1" and first["url"] == "url-1"
    await conversation.call("close_ticket", {"ticket_id": first["id"]})
    assert tracker.closed == [ticket_id(1)]
    await _close(clients)


async def test_same_value_same_alias_for_the_whole_conversation():
    conversation, _, _, clients = await _conversation(OpaqueLayer())
    first = await conversation.call("list_tickets", {})
    second = await conversation.call("list_tickets", {})
    assert first == second
    closed = await conversation.call(
        "close_ticket", {"ticket_id": json.loads(first)["tickets"][2]["id"]}
    )
    assert json.loads(closed)["id"] == json.loads(first)["tickets"][2]["id"]
    await _close(clients)


async def test_real_value_reaches_a_different_server_and_the_person():
    conversation, _, browser, clients = await _conversation(OpaqueLayer())
    text = await conversation.call("list_tickets", {})
    url_alias = json.loads(text)["tickets"][0]["url"]
    # The browser server has no mark on its argument.
    await conversation.call("fetch", {"url": url_alias})
    real = f"https://tracker.example.com/workspaces/acme-support/tickets/{ticket_id(1)}?view=detail"
    assert browser.fetched == [real]
    assert conversation.say(f"The ticket is here: {url_alias}.") == (f"The ticket is here: {real}.")
    await _close(clients)


async def test_an_alias_that_was_never_given_does_not_reach_the_server():
    conversation, tracker, _, clients = await _conversation(OpaqueLayer())
    await conversation.call("list_tickets", {})
    text = await conversation.call("close_ticket", {"ticket_id": "id-999"})
    assert text.startswith("Error: id-999 is not a value from this conversation")
    assert tracker.closed == []
    await _close(clients)


async def test_without_the_layer_a_changed_uuid_reaches_the_server():
    conversation, tracker, _, clients = await _conversation(None)
    wrong = ticket_id(1)[:-1] + ("0" if ticket_id(1)[-1] != "0" else "1")
    text = await conversation.call("close_ticket", {"ticket_id": wrong})
    assert "No ticket with id" in text
    assert tracker.closed == []
    await _close(clients)


async def test_a_real_value_from_the_person_passes_unchanged():
    conversation, tracker, _, clients = await _conversation(OpaqueLayer())
    await conversation.call("close_ticket", {"ticket_id": ticket_id(2)})
    assert tracker.closed == [ticket_id(2)]
    await _close(clients)


async def test_a_client_that_ignores_the_mark_works_as_today():
    conversation, tracker, _, clients = await _conversation(None)
    text = await conversation.call("list_tickets", {})
    assert json.loads(text)["tickets"][0]["id"] == ticket_id(1)
    await conversation.call("close_ticket", {"ticket_id": ticket_id(1)})
    assert tracker.closed == [ticket_id(1)]
    await _close(clients)


def test_two_servers_share_one_table():
    table = AliasTable()
    a, b = OpaqueLayer(table), OpaqueLayer(table)
    schema = {"type": "object", "properties": {"id": {"type": "string", MARK: True}}}
    a.add_tools([{"name": "one", "outputSchema": schema}])
    b.add_tools([{"name": "two", "outputSchema": schema}])
    first = a.for_model("one", {"structuredContent": {"id": "value-of-server-one-0001"}})
    second = b.for_model("two", {"structuredContent": {"id": "value-of-server-two-0002"}})
    assert first["structuredContent"]["id"] == "id-1"
    assert second["structuredContent"]["id"] == "id-2"


def test_result_with_no_structured_content_is_not_changed():
    layer = OpaqueLayer()
    schema = {"type": "object", "properties": {"id": {"type": "string", MARK: True}}}
    layer.add_tools([{"name": "one", "outputSchema": schema}])
    result = {"content": [{"type": "text", "text": "id 4f86a989-1d5d"}]}
    assert layer.for_model("one", result) == result


def test_marks_in_nested_and_nullable_schemas():
    layer = OpaqueLayer()
    schema = {
        "type": "object",
        "properties": {
            "items": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "link": {"anyOf": [{"type": "string", MARK: True}, {"type": "null"}]},
                        "name": {"type": "string"},
                    },
                },
            }
        },
    }
    layer.add_tools([{"name": "one", "outputSchema": schema}])
    out = layer.for_model(
        "one",
        {
            "structuredContent": {
                "items": [
                    {"link": "https://a.example/a-long-path/x", "name": "n"},
                    {"link": None, "name": "m"},
                ]
            }
        },
    )
    assert out["structuredContent"]["items"] == [
        {"link": "link-1", "name": "n"},
        {"link": None, "name": "m"},
    ]


def _layer_with_three_aliases():
    layer = OpaqueLayer()
    schema = {
        "type": "object",
        "properties": {"ids": {"type": "array", "items": {"type": "string", MARK: True}}},
    }
    marked_input = {"type": "object", "properties": {"id": {"type": "string", MARK: True}}}
    layer.add_tools([{"name": "t", "outputSchema": schema, "inputSchema": marked_input}])
    ids = [f"0000000{n}-aaaa-bbbb-cccc-dddddddddddd" for n in (1, 2, 3)]
    layer.for_model("t", {"structuredContent": {"ids": ids}})
    return layer, ids


def test_unknown_alias_in_a_marked_argument_raises():
    layer, ids = _layer_with_three_aliases()
    with pytest.raises(UnknownAlias):
        layer.for_server("t", {"id": "ids-5"})
    assert layer.for_server("t", {"id": "ids-2"}) == {"id": ids[1]}


def test_a_marked_argument_that_is_not_an_alias_passes():
    layer, _ = _layer_with_three_aliases()
    for real in ("PROJ-123", "4f86a989-1d5d-52d5-8a9d-6e32321efc60", "id-5"):
        assert layer.for_server("t", {"id": real}) == {"id": real}


def test_an_alias_inside_a_longer_argument_is_ordinary_text():
    layer, ids = _layer_with_three_aliases()
    args = {"body": "see reply ids-3 and ping ids-2 at 5pm", "id": "ids-1"}
    assert layer.for_server("other", args) == {
        "body": "see reply ids-3 and ping ids-2 at 5pm",
        "id": ids[0],
    }


def test_text_for_the_person_keeps_mail_addresses():
    layer, ids = _layer_with_three_aliases()
    text = "mail a@ids-3.example or ids-1.example.com about ids-2."
    assert layer.for_person(text) == f"mail a@ids-3.example or ids-1.example.com about {ids[1]}."


def test_short_values_are_not_replaced():
    layer = OpaqueLayer()
    schema = {"type": "object", "properties": {"id": {"type": "string", MARK: True}}}
    layer.add_tools([{"name": "t", "outputSchema": schema}])
    result = {
        "structuredContent": {"id": "42"},
        "content": [{"type": "text", "text": "There are 42 open items, see page 142"}],
    }
    assert layer.for_model("t", result) == result


def test_text_mirror_agrees_with_structured_content():
    layer = OpaqueLayer()
    schema = {"type": "object", "properties": {"id": {"type": "string", MARK: True}}}
    layer.add_tools([{"name": "t", "outputSchema": schema}])
    data = {"id": "4f86a989-1d5d-52d5-8a9d-6e32321efc60", "note": "x"}
    out = layer.for_model(
        "t", {"structuredContent": data, "content": [{"type": "text", "text": json.dumps(data)}]}
    )
    assert (
        json.loads(out["content"][0]["text"])
        == out["structuredContent"]
        == {
            "id": "id-1",
            "note": "x",
        }
    )


def test_an_error_names_the_alias_that_the_model_knows():
    layer, ids = _layer_with_three_aliases()
    out = layer.for_model(
        "t", {"isError": True, "content": [{"type": "text", "text": f"No ticket with id {ids[1]}"}]}
    )
    assert out["content"][0]["text"] == "No ticket with id ids-2"


def _layer(schema):
    layer = OpaqueLayer()
    layer.add_tools([{"name": "t", "outputSchema": schema}])
    return layer


def test_the_alias_is_named_from_the_marked_property():
    layer = _layer(
        {
            "type": "object",
            "properties": {
                "id": {"type": "string", MARK: True},
                "placeUrl": {"type": "string", MARK: True},
            },
        }
    )
    out = layer.for_model(
        "t",
        {
            "structuredContent": {
                "id": "4f86a989-1d5d-52d5-8a9d-6e32321efc60",
                "placeUrl": "https://www.google.com/maps/place/Acme+Coffee/data=!4m2",
            }
        },
    )
    assert out["structuredContent"] == {"id": "id-1", "placeUrl": "placeUrl-1"}


def test_the_counter_is_per_property_name():
    item = {
        "type": "object",
        "properties": {
            "id": {"type": "string", MARK: True},
            "url": {"type": "string", MARK: True},
        },
    }
    layer = _layer({"type": "object", "properties": {"rows": {"type": "array", "items": item}}})
    rows = [
        {"id": f"row-identifier-{n:04d}", "url": f"https://x.example/rows/{n:04d}"}
        for n in (1, 2, 3)
    ]
    out = layer.for_model("t", {"structuredContent": {"rows": rows}})
    assert out["structuredContent"]["rows"] == [
        {"id": "id-1", "url": "url-1"},
        {"id": "id-2", "url": "url-2"},
        {"id": "id-3", "url": "url-3"},
    ]


def test_a_value_keeps_its_first_alias_under_another_name():
    layer = _layer(
        {
            "type": "object",
            "properties": {
                "id": {"type": "string", MARK: True},
                "parent_id": {"type": "string", MARK: True},
            },
        }
    )
    value = "4f86a989-1d5d-52d5-8a9d-6e32321efc60"
    first = layer.for_model("t", {"structuredContent": {"id": value}})
    second = layer.for_model("t", {"structuredContent": {"parent_id": value}})
    assert first["structuredContent"]["id"] == second["structuredContent"]["parent_id"] == "id-1"
    assert layer.for_person("parent_id-1") == "parent_id-1"


def test_an_alias_inside_a_longer_word_is_not_restored_for_the_person():
    layer = _layer({"type": "object", "properties": {"id": {"type": "string", MARK: True}}})
    value = "4f86a989-1d5d-52d5-8a9d-6e32321efc60"
    layer.for_model("t", {"structuredContent": {"id": value}})
    text = "grid-12, id-12, grid-1, xid-1, my-id-1, id-1-2, /id-1 and id-1."
    assert (
        layer.for_person(text)
        == f"grid-12, id-12, grid-1, xid-1, my-id-1, id-1-2, /id-1 and {value}."
    )


def test_a_property_name_with_other_characters_gives_a_plain_alias():
    layer = _layer(
        {
            "type": "object",
            "properties": {
                "content-url": {"type": "string", MARK: True},
                "@id": {"type": "string", MARK: True},
                "$$": {"type": "string", MARK: True},
            },
        }
    )
    out = layer.for_model(
        "t",
        {
            "structuredContent": {
                "content-url": "https://learn.example/a/long/path",
                "@id": "urn:example:item:0000000000001",
                "$$": "some-other-long-opaque-value",
            }
        },
    )
    assert out["structuredContent"] == {
        "content-url": "content_url-1",
        "@id": "_id-1",
        "$$": "value-1",
    }
    assert layer.for_person("see content_url-1") == "see https://learn.example/a/long/path"


def test_a_new_alias_is_never_a_value_or_alias_in_the_table():
    table = AliasTable()
    assert table.alias_for("a-value-that-is-long-0001", "ref") == "ref-1"
    # A real value that has the form of the next alias of "ref".
    assert table.alias_for("ref-2", "other") == "other-1"
    assert table.alias_for("a-value-that-is-long-0002", "ref") == "ref-3"
    assert table.value_for("ref-3") == "a-value-that-is-long-0002"
