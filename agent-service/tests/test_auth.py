"""设置 RUN_AUTH_DB_TESTS=1 可运行 PostgreSQL 集成测试，独立 schema 和数据随事务回滚。"""
import os
from pathlib import Path
from unittest import IsolatedAsyncioTestCase, skipUnless
from unittest.mock import patch
from uuid import uuid4

from httpx import ASGITransport, AsyncClient
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine


class AuthTestCase(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        with patch.dict(os.environ, APP_NAME="test", DEEPSEEK_API_KEY="test", MINERU_TOKEN="test"):
            from app.main import app
        self.app = app
        self.client = await self.browser()

    async def browser(self):
        return await self.enterAsyncContext(AsyncClient(
            transport=ASGITransport(app=self.app), base_url="https://test.local/api/v1/",
        ))


class AuthTests(AuthTestCase):
    async def test_private_routes_require_a_session(self):
        self.client.headers["x-user-id"] = "1"
        thread = str(uuid4())
        for method, path, body in [
            ("GET", "auth/me", None),
            ("GET", "chat-threads", None),
            ("POST", "chat-threads", {"title": "test"}),
            ("GET", f"chat-threads/{thread}/messages", None),
            ("PATCH", f"chat-threads/{thread}", {"title": "changed"}),
            ("DELETE", f"chat-threads/{thread}", None),
            ("POST", "chat", {"thread_id": thread, "message": "你好"}),
            ("GET", f"insurance-plans/{uuid4()}", None),
            ("PATCH", f"insurance-plans/{uuid4()}/items/{uuid4()}/insured", None),
        ]:
            with self.subTest(path=path):
                response = await self.client.request(method, path, json=body)
                self.assertEqual(response.status_code, 401)

    async def test_cross_site_writes_and_invalid_password(self):
        login = {"username": "sample", "password": "sample1234"}
        for url in ("auth/login", "auth/logout", "chat-threads"):
            response = await self.client.post(url, headers={"origin": "https://other.local"}, json=login)
            self.assertEqual(response.status_code, 403)
        data = dict(login, email="sample@example.org", password="short")
        response = await self.client.post("auth/register", json=data)
        self.assertEqual(response.status_code, 422)
        self.assertNotIn(data["password"], response.text)


@skipUnless(os.getenv("RUN_AUTH_DB_TESTS") == "1", "需要 PostgreSQL 测试连接")
class AuthDatabaseTests(AuthTestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        from app.agents.orchestrator import init_insurance_orchestrator
        from app.core.config import settings
        from app.infra.database import get_session

        engine = create_async_engine(settings.db.url)
        self.addAsyncCleanup(engine.dispose)
        self.connection = await self.enterAsyncContext(engine.connect())
        transaction = await self.connection.begin()
        self.addAsyncCleanup(transaction.rollback)
        schema = f"auth_test_{uuid4().hex}"
        await self.connection.exec_driver_sql(f"CREATE SCHEMA {schema}")
        await self.connection.exec_driver_sql(f"SET LOCAL search_path TO {schema}")
        raw = await self.connection.get_raw_connection()
        init = Path(__file__).resolve().parents[2] / "deploy/postgres/init"
        for script in sorted(init.glob("*.sql")):
            await raw.driver_connection.execute(script.read_text(encoding="utf-8"))

        self.sessions = async_sessionmaker(
            self.connection, expire_on_commit=False, join_transaction_mode="create_savepoint",
        )

        async def test_session():
            async with self.sessions() as session:
                yield session

        self.enterContext(patch.dict(self.app.dependency_overrides, {get_session: test_session}))
        agent = init_insurance_orchestrator(InMemorySaver())
        self.enterContext(patch.object(self.app.state, "agent", agent, create=True))
        self.alice, self.bob = self.client, await self.browser()
        self.data = {"username": "小王", "email": "alice@example.org", "password": "test-pass-123"}
        registration = await self.alice.post("auth/register", json=self.data)
        self.assertEqual(registration.status_code, 201)
        self.assertIn("HttpOnly", registration.headers["set-cookie"])
        self.assertIn("Secure", registration.headers["set-cookie"])
        self.user = registration.json()["user"]
        self.assertEqual(set(self.user), {"id", "username", "email", "displayName"})

    async def register_bob(self):
        data = dict(self.data, username="bob", email="bob@example.org")
        self.assertEqual((await self.bob.post("auth/register", json=data)).status_code, 201)
        self.bob.headers["x-user-id"] = str(self.user["id"])

    async def test_registration_login_logout_and_expiry(self):
        from app.modules.user.models import User, UserSession

        me = await self.alice.get("auth/me")
        self.assertEqual(me.json()["user"], self.user)
        self.assertEqual(me.headers["cache-control"], "no-store")
        stored = await self.connection.scalar(select(User.password_hash).where(User.id == self.user["id"]))
        self.assertTrue(stored.startswith("$argon2id$"))
        old_token = self.alice.cookies["insurance_session"]
        self.assertNotEqual(await self.connection.scalar(select(UserSession.token_hash)), old_token)
        for change in ({"username": "another", "email": self.data["email"].upper()}, {"email": "other@example.org"}):
            duplicate = await self.bob.post("auth/register", json={**self.data, **change})
            self.assertEqual(duplicate.status_code, 409)

        self.assertEqual((await self.alice.post("auth/logout")).status_code, 204)
        self.assertNotIn("insurance_session", self.alice.cookies)
        self.alice.cookies.set("insurance_session", old_token)
        self.assertEqual((await self.alice.get("auth/me")).status_code, 401)
        self.alice.cookies.clear()
        credentials = {"username": self.data["username"], "password": "invalid-password"}
        self.assertEqual((await self.alice.post("auth/login", json=credentials)).status_code, 401)
        credentials["password"] = self.data["password"]
        for account in (self.data["username"], self.data["email"].upper()):
            credentials["username"] = account
            login = await self.alice.post("auth/login", json=credentials)
            self.assertEqual(login.json()["user"], self.user)
        self.assertEqual(await self.connection.scalar(select(func.count()).select_from(UserSession)), 1)
        await self.connection.execute(update(UserSession).values(expires_at=func.now()))
        self.assertEqual((await self.alice.get("auth/me")).status_code, 401)
        await self.alice.post("auth/login", json=credentials)
        await self.connection.execute(update(User).where(User.id == self.user["id"]).values(status="disabled"))
        self.assertEqual((await self.alice.get("auth/me")).status_code, 401)
        self.assertEqual((await self.alice.post("auth/login", json=credentials)).status_code, 401)

    async def test_conversation_isolation_and_stream(self):
        self.assertEqual((await self.bob.get("products")).status_code, 200)
        await self.register_bob()
        thread = (await self.alice.post("chat-threads", json={"title": "私密咨询"})).json()
        path = f"chat-threads/{thread['id']}"
        body = {"thread_id": thread["id"], "message": "你好"}
        chat = await self.alice.post("chat", json=body)
        self.assertIn("event: done", chat.text)
        self.assertEqual((await self.bob.get("chat-threads")).json(), [])
        self.assertEqual((await self.bob.get(path + "/messages")).status_code, 404)
        self.assertEqual((await self.bob.patch(path, json={"title": "test"})).status_code, 404)
        self.assertEqual((await self.bob.delete(path)).status_code, 404)
        self.assertEqual((await self.bob.post("chat", json=body)).status_code, 404)
        resume = {"thread_id": thread["id"], "decision": {"action": "approve"}}
        self.assertEqual((await self.bob.post("chat", json=resume)).status_code, 404)
        messages = (await self.alice.get(path + "/messages")).json()["messages"]
        self.assertEqual([entry["role"] for entry in messages], ["user", "assistant"])
        self.assertEqual((await self.alice.patch(path, json={"title": "新标题"})).status_code, 200)
        self.assertEqual((await self.alice.delete(path)).status_code, 204)

    async def test_plan_isolation_and_item_ownership(self):
        from app.modules.insurance_plan.schemas import InsurancePlanCreate
        from app.modules.insurance_plan.service import InsurancePlanService

        await self.register_bob()
        data = InsurancePlanCreate(
            plan_name="测试方案",
            items=[{"product_id": 1, "product_name": "测试", "category": "medical"}],
        )
        async with self.sessions() as session:
            service = InsurancePlanService(session)
            saved = await service.create_plan(self.user["id"], data)
            other = await service.create_plan(self.user["id"], data)
        path = f"insurance-plans/{saved.id}"
        item = (await self.alice.get(path)).json()["items"][0]
        self.assertEqual(item["id"], str(saved.items[0].id))
        self.assertEqual(item["plan_id"], str(saved.id))
        suffix = f"/items/{item['id']}/insured"
        self.assertEqual((await self.bob.get(path)).status_code, 404)
        self.assertEqual((await self.bob.patch(path + suffix)).status_code, 404)
        self.assertEqual((await self.alice.patch(f"insurance-plans/{other.id}" + suffix)).status_code, 404)
        self.assertEqual((await self.alice.get(path)).json()["status"], "uninsured")
        self.assertEqual((await self.alice.patch(path + suffix)).status_code, 204)
        self.assertEqual((await self.alice.get(path)).json()["status"], "insured")
