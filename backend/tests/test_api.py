import os
import sys
from pathlib import Path

# Ensure backend/ is importable and use an isolated test database
BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

TEST_DB = BACKEND_DIR / "test_deal_intelligence.db"
if TEST_DB.exists():
    TEST_DB.unlink()

os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB.as_posix()}"
os.environ["AI_PROVIDER"] = "demo"

from fastapi.testclient import TestClient
from app.main import app


def test_full_deal_memory_and_shared_ai_brain():
    created_deal_id = None
    created_conv_id = None

    with TestClient(app) as client:
        # 1. Health, Static HTML/CSS/JS Frontend & Dashboard seed
        home = client.get("/")
        assert home.status_code == 200
        assert "Deal Intelligence Agent" in home.text
        assert client.get("/css/styles.css").status_code == 200
        assert client.get("/js/app.js").status_code == 200
        assert client.get("/js/voice.js").status_code == 200

        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"

        dash = client.get("/api/dashboard")
        assert dash.status_code == 200
        assert dash.json()["kpis"]["total_active_deals"] >= 4
        assert dash.json()["kpis"]["won_deals"] >= 1
        assert dash.json()["kpis"]["lost_deals"] >= 1

        # 2. Customer & Deal CRUD
        cust_resp = client.post(
            "/api/customers",
            json={
                "name": "Kiran Rao",
                "company_name": "Zenith Quantum Corp",
                "email": "kiran@zenith.example.com",
                "industry": "Cloud Security",
                "preferences": "Prefers quarterly pilot terms",
            },
        )
        assert cust_resp.status_code == 201
        customer_id = cust_resp.json()["id"]

        deal_resp = client.post(
            "/api/deals",
            json={
                "name": "Zenith Enterprise Copilot",
                "customer_id": customer_id,
                "customer_name": "Kiran Rao",
                "company_name": "Zenith Quantum Corp",
                "customer_email": "kiran@zenith.example.com",
                "value": 125000,
                "stage": "Proposal",
                "expected_closing_date": "2026-12-30",
                "sales_rep": "Alex Rivera",
                "competitors": "CompetitorX",
            },
        )
        assert deal_resp.status_code == 201
        created_deal_id = deal_resp.json()["id"]

        # Update Deal
        upd_deal = client.put(f"/api/deals/{created_deal_id}", json={"stage": "Negotiation"})
        assert upd_deal.status_code == 200
        assert upd_deal.json()["stage"] == "Negotiation"

        # 3. Mandatory Hackathon Demo Scenario: Two interactions -> persistent memory
        i1 = client.post(
            "/api/interactions",
            json={
                "deal_id": created_deal_id,
                "interaction_type": "Meeting",
                "interaction_date": "2026-12-10",
                "summary": "The customer thinks our product is too expensive compared with a competitor.",
                "raw_notes": "Evaluated against CompetitorX pricing tier.",
            },
        )
        assert i1.status_code == 201
        assert i1.json()["memory_sync"]["synced"] is False  # Honest reporting when Hindsight key isn't set

        i2 = client.post(
            "/api/interactions",
            json={
                "deal_id": created_deal_id,
                "interaction_type": "Phone Call",
                "interaction_date": "2026-12-15",
                "summary": "The customer is interested but wants a flexible pricing model.",
                "raw_notes": "Asked for phased quarterly rollout.",
            },
        )
        assert i2.status_code == 201

    # Simulate Backend Restart with a brand new TestClient(app) lifespan!
    with TestClient(app) as client_after_restart:
        # 4. Chatbot asks about customer's main concerns AFTER restart
        chat_resp = client_after_restart.post(
            "/api/chat",
            json={
                "message": "What are this customer's main concerns?",
                "deal_id": created_deal_id,
                "channel": "chat",
            },
        )
        assert chat_resp.status_code == 200
        chat_data = chat_resp.json()
        assert "pricing" in chat_data["reply"].lower()
        assert "flexible pricing model" in chat_data["reply"].lower()
        created_conv_id = chat_data["conversation_id"]

        # 5. Voice assistant shares same conversation/memory and answers follow-up
        voice_resp = client_after_restart.post(
            "/api/voice/query",
            json={
                "transcript": "What should I do next?",
                "deal_id": created_deal_id,
                "conversation_id": created_conv_id,
                "language": "en-US",
            },
        )
        assert voice_resp.status_code == 200
        voice_data = voice_resp.json()
        assert "flexible pricing proposal" in voice_data["reply"].lower()
        assert voice_data["spoken_summary"]

        # 6. Pre-call intelligence & Deal intelligence & Objection analytics & Memory Recall
        pre_call = client_after_restart.post(f"/api/deals/{created_deal_id}/pre-call-briefing")
        assert pre_call.status_code == 200
        assert "PREPARE FOR MY CALL" in pre_call.json()["formatted_markdown"]

        analysis = client_after_restart.post(f"/api/deals/{created_deal_id}/analyze")
        assert analysis.status_code == 200
        assert analysis.json()["risk_score"] >= 35

        obj_analytics = client_after_restart.get("/api/objections/analytics")
        assert obj_analytics.status_code == 200
        assert obj_analytics.json()["total_objections"] >= 1

        mem_status = client_after_restart.get("/api/memory/status")
        assert mem_status.status_code == 200
        assert mem_status.json()["total_sqlite_memories"] >= 5

        mem_recall = client_after_restart.get(f"/api/memory/recall?query=pricing&deal_id={created_deal_id}")
        assert mem_recall.status_code == 200
        assert len(mem_recall.json()["sqlite_memories"]) >= 1

        # 7. Settings never leak raw API keys
        settings_resp = client_after_restart.get("/api/settings")
        assert settings_resp.status_code == 200
        assert "gemini_api_key" not in settings_resp.json()
        assert "hindsight_api_key" not in settings_resp.json()

        # 8. Delete conversation & deal cleanup
        del_conv = client_after_restart.delete(f"/api/conversations/{created_conv_id}")
        assert del_conv.status_code == 200
        del_deal = client_after_restart.delete(f"/api/deals/{created_deal_id}")
        assert del_deal.status_code == 200


def test_gemini_429_falls_back_to_groq_with_same_system_prompt_and_12_msg_limit(monkeypatch):
    from app.config import settings
    from app.database.session import SessionLocal
    from app.models.entities import AIConversation, AIMessage, Deal
    from app.services import ai_service

    captured: dict = {}

    class FakeGeminiModels:
        def generate_content(self, **kwargs):
            captured["gemini_system"] = kwargs["config"].system_instruction
            raise RuntimeError("429 RESOURCE_EXHAUSTED: Quota exceeded")

    class FakeGeminiClient:
        models = FakeGeminiModels()

    class FakeGroqCompletions:
        def create(self, **kwargs):
            captured["groq_model"] = kwargs["model"]
            captured["groq_messages"] = kwargs["messages"]

            class Msg:
                content = "Prepared flexible pricing recommendation from stored memory."

            class Choice:
                message = Msg()

            class Resp:
                choices = [Choice()]

            return Resp()

    class FakeGroqChat:
        completions = FakeGroqCompletions()

    class FakeGroqClient:
        chat = FakeGroqChat()

    monkeypatch.setattr(settings, "demo_mode", False)
    monkeypatch.setattr(settings, "ai_provider", "auto")
    monkeypatch.setattr(settings, "gemini_api_key", "dummy-gemini-key-for-mock-test")
    monkeypatch.setattr(settings, "groq_api_key", "dummy-groq-key-for-mock-test")
    monkeypatch.setattr(settings, "groq_model", "openai/gpt-oss-120b")
    monkeypatch.setattr(ai_service, "_get_gemini_client", lambda: FakeGeminiClient())
    monkeypatch.setattr(ai_service, "_get_groq_client", lambda: FakeGroqClient())

    with TestClient(app) as client:
        db = SessionLocal()
        try:
            deal = db.query(Deal).first()
            conv = AIConversation(deal_id=deal.id, channel="chat", title="Trim Test")
            db.add(conv)
            db.flush()
            # Insert 18 prior messages (9 user + 9 assistant)
            for idx in range(18):
                db.add(AIMessage(
                    conversation_id=conv.id,
                    role="user" if idx % 2 == 0 else "assistant",
                    content=f"History message #{idx + 1}",
                    mode="ai",
                    channel="chat",
                    deal_id=deal.id,
                ))
            db.commit()
            conv_id = conv.id
            deal_id = deal.id
        finally:
            db.close()

        resp = client.post(
            "/api/chat",
            json={
                "message": "What should I do next?",
                "deal_id": deal_id,
                "conversation_id": conv_id,
                "channel": "chat",
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["reply"] == "Prepared flexible pricing recommendation from stored memory."
        assert data["mode"] == "ai"

        # Verify Groq used openai/gpt-oss-120b, same system prompt, and trimmed history to 12 messages
        assert captured["groq_model"] == "openai/gpt-oss-120b"
        groq_msgs = captured["groq_messages"]
        assert groq_msgs[0]["role"] == "system"
        assert groq_msgs[0]["content"] == captured["gemini_system"]
        # 2 system messages (system prompt + context) + 12 history messages + 1 current user question = 15 messages
        assert len(groq_msgs) == 15
        history_slice = groq_msgs[2:14]
        assert len(history_slice) == 12
        assert history_slice[0]["content"] == "History message #7"
        assert history_slice[-1]["content"] == "History message #18"

        client.delete(f"/api/conversations/{conv_id}")


def test_sqlite_wal_and_busy_timeout_configured():
    from sqlalchemy import text
    from app.database.session import engine

    with engine.connect() as conn:
        journal_mode = conn.execute(text("PRAGMA journal_mode;")).scalar()
        busy_timeout = conn.execute(text("PRAGMA busy_timeout;")).scalar()
        assert str(journal_mode).lower() == "wal"
        assert int(busy_timeout) == 30000


def test_hindsight_strict_4s_timeout_and_immediate_sqlite_chat_fallback(monkeypatch):
    import asyncio
    from app.config import settings
    from app.database.session import SessionLocal
    from app.models.entities import Deal
    from app.services import ai_service, memory_service

    # 1. Verify _create_hindsight_client uses timeout=4.0 and max_attempts=1
    monkeypatch.setattr(settings, "hindsight_api_key", "dummy-hindsight-key-for-test")
    client_instance = memory_service._create_hindsight_client()
    try:
        assert client_instance._timeout == 4.0
        assert client_instance._max_attempts == 1
    finally:
        asyncio.run(client_instance.aclose())

    # 2. Verify chat immediately skips Hindsight when it times out / is unreachable and answers from SQLite
    class SlowBrokenHindsightClient:
        def recall(self, **kwargs):
            raise TimeoutError("Hindsight request timed out after 4.0s")

        def close(self):
            pass

    class FakeGeminiModels:
        def generate_content(self, **kwargs):
            class Resp:
                text = "Answered directly from SQLite context without waiting for Hindsight."

            return Resp()

    class FakeGeminiClient:
        models = FakeGeminiModels()

    monkeypatch.setattr(memory_service, "_create_hindsight_client", lambda: SlowBrokenHindsightClient())
    monkeypatch.setattr(settings, "demo_mode", False)
    monkeypatch.setattr(settings, "ai_provider", "auto")
    monkeypatch.setattr(settings, "gemini_api_key", "dummy-gemini-key-for-test")
    monkeypatch.setattr(ai_service, "_get_gemini_client", lambda: FakeGeminiClient())

    with TestClient(app) as client:
        db = SessionLocal()
        try:
            deal = db.query(Deal).first()
            deal_id = deal.id
        finally:
            db.close()

        resp = client.post(
            "/api/chat",
            json={
                "message": "What are this customer's main concerns?",
                "deal_id": deal_id,
                "channel": "chat",
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["hindsight_used"] is False
        assert data["memory_backend"] == "sqlite-fallback"
        assert "SQLite context" in data["reply"]
        client.delete(f"/api/conversations/{data['conversation_id']}")
