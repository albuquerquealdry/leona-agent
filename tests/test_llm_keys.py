import httpx
from openai import APIStatusError

from leona_agent import agents, keys, llm


def test_stale_key_resyncs_once_and_retries(monkeypatch):
    a = agents.validate(dict(name="pipoca", model="or-novo"))
    calls, synced = [], []
    req = httpx.Request("POST", "http://gw/v1/chat/completions")
    err = APIStatusError("The requested model 'or-novo' is not available for this API key", response=httpx.Response(403, request=req), body=None)

    class Raw:
        def create(self, **kw):
            calls.append(kw)
            if len(calls) == 1:
                raise err
            return "ok"

    class Client:
        class chat:
            class completions:
                with_raw_response = Raw()

    monkeypatch.setattr(llm, "_client_for", lambda agent: Client)
    monkeypatch.setattr(keys, "sync_agent", lambda agent, k: synced.append(agent.model) or "atualizada")
    assert llm._create(a, model="or-novo") == "ok"
    assert synced == ["or-novo"] and len(calls) == 2
