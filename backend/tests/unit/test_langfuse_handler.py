from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from backend.infra import langfuseClient as module
from backend.infra.langfuseClient import TextOnlyCallbackHandler, without_inline_images

DATA_URI = "data:image/png;base64," + "A" * 5000


def test_message_images_are_replaced_by_a_note_in_a_copy():
    message = HumanMessage(
        content=[
            {"type": "text", "text": "Automatic context"},
            {"type": "image_url", "image_url": {"url": DATA_URI}},
        ]
    )

    cleaned = without_inline_images(message)

    assert cleaned.content == [
        {"type": "text", "text": "Automatic context"},
        {"type": "text", "text": "[image left out of the trace]"},
    ]
    # The model still receives the original message.
    assert message.content[1]["image_url"]["url"] == DATA_URI


def test_other_content_is_left_as_it_is():
    link = HumanMessage(
        content=[{"type": "image_url", "image_url": {"url": "https://example.com/a.png"}}]
    )
    plain = SystemMessage(content="hello")

    assert without_inline_images(link) is link
    assert without_inline_images(plain) is plain


def test_base64_image_blocks_of_the_standard_form_are_replaced_too():
    message = AIMessage(content=[{"type": "image", "source_type": "base64", "data": "AAAA"}])

    assert without_inline_images(message).content[0]["type"] == "text"


def test_handler_gives_langfuse_the_messages_without_images(monkeypatch):
    seen = {}

    def fake_start(self, serialized, messages, *args, **kwargs):
        seen["messages"] = messages

    monkeypatch.setattr(module.CallbackHandler, "on_chat_model_start", fake_start)
    handler = object.__new__(TextOnlyCallbackHandler)
    message = HumanMessage(content=[{"type": "image_url", "image_url": {"url": DATA_URI}}])

    handler.on_chat_model_start({}, [[message]], run_id="r")

    assert seen["messages"][0][0].content == [
        {"type": "text", "text": "[image left out of the trace]"}
    ]
