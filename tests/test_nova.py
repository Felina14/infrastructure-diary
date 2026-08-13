"""Nova narrator: Converse request shape + response parsing, with a fake client."""

from diary.narrator.bedrock import NovaNarrator


class FakeConverse:
    """Records the last converse() kwargs and returns a canned Nova response."""

    def __init__(self, text="Quiet day. Nothing moved."):
        self.text = text
        self.last_kwargs = None

    def converse(self, **kwargs):
        self.last_kwargs = kwargs
        return {
            "output": {"message": {"content": [{"text": self.text}]}},
            "usage": {"inputTokens": 120, "outputTokens": 30, "totalTokens": 150},
        }


def test_converse_request_shape_and_low_temperature():
    fake = FakeConverse()
    n = NovaNarrator(client=fake, model_id="us.amazon.nova-lite-v1:0", temperature=0.2)
    out = n.generate(
        prompt="FACT SHEET...",
        selected=[],
        open_threads=[],
        quiet=True,
        system="You are an AWS account writing its own diary.",
    )
    kw = fake.last_kwargs
    assert kw["modelId"] == "us.amazon.nova-lite-v1:0"
    # Nova/Converse content-block shape
    assert kw["messages"] == [{"role": "user", "content": [{"text": "FACT SHEET..."}]}]
    assert kw["system"] == [{"text": "You are an AWS account writing its own diary."}]
    # "temp low" is honored literally on Nova
    assert kw["inferenceConfig"]["temperature"] == 0.2
    assert kw["inferenceConfig"]["maxTokens"] == n.max_tokens
    assert out == "Quiet day. Nothing moved."


def test_usage_parsed_for_cost_accounting():
    n = NovaNarrator(client=FakeConverse())
    n.generate(prompt="x", selected=[], open_threads=[], quiet=True)
    assert n.last_usage == {"input_tokens": 120, "output_tokens": 30}


def test_temperature_can_be_omitted():
    fake = FakeConverse()
    n = NovaNarrator(client=fake, temperature=None, top_p=None)
    n.generate(prompt="x", selected=[], open_threads=[], quiet=True)
    cfg = fake.last_kwargs["inferenceConfig"]
    assert "temperature" not in cfg and "topP" not in cfg
