from backend.api.sse import sse


def test_sse_frames_json_as_a_data_event_and_keeps_unicode():
    assert sse({"type": "token", "delta": "é"}) == 'data: {"type": "token", "delta": "é"}\n\n'
