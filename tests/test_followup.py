"""Responder ao gatinho (ajustar plano, pedir mudança, continuar), retry, sugestões, erros amigáveis e o desvio de modelo."""
import json

import httpx
import pytest
from openai import APIStatusError

from leona_agent import actions, keys, llm, suggest, worker
from leona_agent.agents import load_agent
from leona_agent.flow import parse_flow
from leona_agent.queue import Queue
from leona_agent.runner import apply_resume_mode

FLOW = parse_flow("""start: p
steps:
  p: {type: plan, agent: planner, next: c}
  c: {type: code, agent: dev-coder, next: t}
  t: {type: tests, on_pass: end, on_fail: c}
""")


@pytest.fixture
def q(tmp_path):
    return Queue(tmp_path / "q.db")


def _job(q, status, gate=None, summary=None, **kw):
    jid = q.add("Crie a loja\n\ndetalhes", ".", project=kw.get("project"), flow=kw.get("flow", "dev"))
    q.update(jid, status=status, gate=gate or "", summary=summary or {"run_id": "r1", "branch": "leona/r1", "worktree": "/x", "files_changed": ["main.py"]},
             run_id="r1")
    return jid


# ---- responder ----
def test_resposta_no_plano_vira_replan(q):
    jid = _job(q, "awaiting_gate", gate="plan")
    r = actions.reply(q, jid, "  adicione um filtro por preço  ")
    s = json.loads(q.get(jid)["summary"])
    assert q.get(jid)["status"] == "queued" and s["resume_mode"] == "replan" and s["feedback"] == "adicione um filtro por preço" and "plano" in r["msg"]


def test_resposta_antes_de_entregar_vira_revise(q):
    jid = _job(q, "awaiting_approval")
    actions.reply(q, jid, "troque as cores")
    assert json.loads(q.get(jid)["summary"])["resume_mode"] == "revise" and q.get(jid)["status"] == "queued"


def test_resposta_no_gate_do_sandbox_tambem_pede_ajuste_no_codigo(q):
    jid = _job(q, "awaiting_gate", gate="sandbox")
    actions.reply(q, jid, "x")
    assert json.loads(q.get(jid)["summary"])["resume_mode"] == "revise"


def test_depois_de_entregue_a_resposta_vira_novo_pedido_do_mesmo_projeto(q):
    jid = _job(q, "delivered", project="loja")
    r = actions.reply(q, jid, "agora um chatbot")
    novo = q.get(r["id"])
    assert novo["project"] == "loja" and novo["status"] == "queued" and "agora um chatbot" in novo["task"]
    assert "Crie a loja" in novo["task"] and "main.py" in novo["task"] and novo["source"].startswith("continuação")


def test_resposta_vazia_e_job_em_andamento_sao_recusados(q):
    with pytest.raises(ValueError):
        actions.reply(q, _job(q, "awaiting_approval"), "   ")
    with pytest.raises(ValueError):
        actions.reply(q, _job(q, "running"), "oi")


# ---- estado ao retomar ----
def _state():
    return {"task": "T", "plan": "PLANO-ANTIGO", "cost_usd": 0.1, "max_cost_usd": 0.3, "iteration": 4, "steps": 9, "approved": True, "tests_ok": True,
            "review": "ok", "paused_at": "", "gates_passed": ["c"], "sandbox_ok": False, "sandbox_log": "x"}


def test_replan_volta_ao_planner_com_o_ajuste_no_texto():
    st, start = apply_resume_mode(_state(), {"resume_mode": "replan", "feedback": "quero filtro"}, FLOW, None)
    assert start == "p" and st["plan"] == "" and "quero filtro" in st["task"] and "PLANO-ANTIGO" in st["task"]
    assert st["gates_passed"] == ["c"], "o portão do plano continua fechado: vai pausar de novo no plano novo"


def test_revise_volta_ao_coder_zera_voltas_e_da_mais_orcamento():
    st, start = apply_resume_mode(_state(), {"resume_mode": "revise", "feedback": "troque as cores"}, FLOW, None)
    assert start == "c" and not st["approved"] and not st["tests_ok"] and st["iteration"] == 0 and st["steps"] == 0
    assert "troque as cores" in st["review"] and abs(st["max_cost_usd"] - 0.4) < 1e-9 and st["sandbox_ok"] and st["sandbox_log"] == ""


def test_aprovar_pausa_continua_funcionando_como_antes():
    st, start = apply_resume_mode(_state(), {"paused_at": "t"}, FLOW, None)
    assert start == "t" and st["gates_passed"] == ["c", "t"]


# ---- tentar de novo ----
def test_retry_de_job_com_pausa_retoma_dali(q):
    jid = _job(q, "failed", summary={"paused_at": "c", "run_id": "r1"})
    q.update(jid, error="503")
    assert actions.retry(q, jid)["ok"] and q.get(jid)["status"] == "queued" and q.get(jid)["error"] is None


def test_retry_sem_pausa_recomeca_do_zero_e_so_aceita_job_falho(q):
    jid = _job(q, "failed", summary={"run_id": "r1"})
    actions.retry(q, jid)
    assert q.get(jid)["status"] == "queued" and q.get(jid)["run_id"] is None
    with pytest.raises(ValueError):
        actions.retry(q, _job(q, "delivered"))


# ---- sugestões do concierge ----
def test_parse_aceita_json_com_ruido_limita_e_deduplica():
    d = suggest.parse('claro!\n{"message": "Pronto. Quer ajustar?", "options": ["Testar o carrinho", "testar o carrinho", "A", "B", "C", "D", "E"]}\nfim')
    assert d["message"].startswith("Pronto") and len(d["options"]) == 4 and d["options"][0] == "Testar o carrinho"


def test_parse_rejeita_lixo():
    assert suggest.parse("sem json") is None and suggest.parse('{"options": ["x"]}') is None and suggest.parse("{quebrado") is None


def test_falha_do_modelo_cai_na_sugestao_fixa_sem_derrubar(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("gateway fora")
    monkeypatch.setattr(suggest, "ask", boom)
    d = suggest.suggest("t", "awaiting_approval", {"sandbox_url": "http://localhost:8100"}, run_id="r")
    assert "localhost:8100" in d["message"] and d["options"] == []


# ---- worker: erro amigável, run_id gravado antes, sugestão guardada ----
def test_erros_comuns_ganham_explicacao_humana():
    assert "sobrecarregado" in worker.explain(RuntimeError("litellm.ServiceUnavailableError 503 high demand"))
    assert "keys sync" in worker.explain(RuntimeError("Fallback skipped because the caller is not authorized to call it"))
    assert "ração diária" in worker.explain(RuntimeError("Budget has been exceeded"))
    assert "Docker" in worker.explain(ConnectionError("Connection refused"))


def test_job_que_quebra_guarda_run_id_e_mensagem_amigavel(q, monkeypatch):
    monkeypatch.setattr(worker, "notify", lambda *a: None)
    q.add("x")
    worker.process_one(q, runner=lambda *a, **k: (_ for _ in ()).throw(RuntimeError("503 high demand")))
    j = q.get(1)
    assert j["status"] == "failed" and j["run_id"] and "Tentar de novo" in j["error"]


def test_resultado_leva_a_sugestao_do_concierge(q, monkeypatch):
    monkeypatch.setattr(worker, "notify", lambda *a: None)
    monkeypatch.setattr(worker.suggest, "suggest", lambda *a, **k: {"message": "ok?", "options": ["Testar de novo"]})
    q.add("x")
    res = {"run_id": "r9", "branch": "b", "worktree": "/w", "ok": True, "tests_ok": True, "reviewer_approved": True, "iterations": 1,
           "cost_usd": 0.01, "cost_by_agent": {}, "plan": "p", "review": "", "files_changed": [], "paused_at": ""}
    worker.process_one(q, runner=lambda *a, **k: dict(res))
    assert json.loads(q.get(1)["summary"])["suggestions"]["options"] == ["Testar de novo"]


# ---- o erro que você viu: o fallback precisa estar autorizado na chave ----
def test_chave_do_agente_permite_o_modelo_e_os_fallbacks(tmp_path):
    cfg = tmp_path / "c.yaml"
    cfg.write_text("router_settings:\n  fallbacks:\n    - gemini-flash: [gemini-next]\n")
    assert keys.fallbacks_of("gemini-flash", cfg) == ["gemini-next"] and keys.fallbacks_of("outro", cfg) == []


def test_chaves_reais_incluem_os_fallbacks_do_config_do_gateway():
    assert keys.allowed_models(load_agent("planner")) == ["gemini-flash", "gemini-next"]


# ---- 503 passageiro: espera e tenta de novo ----
def _erro(code, msg="x"):
    return APIStatusError(msg, response=httpx.Response(code, request=httpx.Request("POST", "http://gw")), body=None)


class _Cliente:
    def __init__(self, seq):
        self.seq, self.chamadas = list(seq), 0
        outer = self

        class C:
            class completions:
                class with_raw_response:
                    @staticmethod
                    def create(**k):
                        outer.chamadas += 1
                        r = outer.seq.pop(0)
                        if isinstance(r, Exception):
                            raise r
                        return r
        self.chat = C


@pytest.fixture
def sem_espera(monkeypatch):
    monkeypatch.setattr(llm, "RETRY_WAITS", (0, 0, 0))


def test_503_passageiro_e_tentado_de_novo_ate_dar_certo(monkeypatch, sem_espera):
    c = _Cliente([_erro(503), _erro(503), "ok"])
    monkeypatch.setattr(llm, "_client_for", lambda a: c)
    assert llm._create(load_agent("planner")) == "ok" and c.chamadas == 3


def test_503_persistente_desiste_depois_das_tentativas(monkeypatch, sem_espera):
    c = _Cliente([_erro(503)] * 9)
    monkeypatch.setattr(llm, "_client_for", lambda a: c)
    with pytest.raises(APIStatusError):
        llm._create(load_agent("planner"))
    assert c.chamadas == 4


def test_orcamento_esgotado_e_erro_de_cliente_nao_sao_repetidos(monkeypatch, sem_espera):
    c = _Cliente([_erro(422, "Budget has been exceeded")])
    monkeypatch.setattr(llm, "_client_for", lambda a: c)
    with pytest.raises(llm.BudgetExceeded):
        llm._create(load_agent("planner"))
    assert c.chamadas == 1
    c2 = _Cliente([_erro(400, "pedido inválido")])
    monkeypatch.setattr(llm, "_client_for", lambda a: c2)
    with pytest.raises(APIStatusError):
        llm._create(load_agent("planner"))
    assert c2.chamadas == 1


def test_concierge_nao_fala_de_revisor_quando_o_fluxo_nao_tem():
    ctx = suggest.build_context("x", "awaiting_approval", {"tests_ok": True, "reviewer_approved": False, "has_review": False, "paused_at": ""})
    assert "não aprovou" not in ctx and "não tem revisor" in ctx
    ctx2 = suggest.build_context("x", "awaiting_approval", {"tests_ok": True, "reviewer_approved": False, "paused_at": ""})
    assert "reviewer não aprovou" in ctx2
