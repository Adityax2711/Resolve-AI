"""Locust load testing suite targeting verified ResolveAI FastAPI endpoints."""

import itertools
import os
import uuid

from locust import HttpUser, between, task

_OPERATORS = [
    ("admin@resolveai.dev", "admin"),
    ("senior@resolveai.dev", "senior_reviewer"),
    ("reviewer@resolveai.dev", "reviewer"),
]
_USER_CYCLE = itertools.cycle(_OPERATORS)
_DEV_PASSWORD = os.environ.get("LOAD_TEST_PASSWORD", "ResolveAI-Dev-2026!")


class ResolveAIOperatorUser(HttpUser):
    """Simulates authenticated customer-operations traffic against ResolveAI."""

    wait_time = between(0.2, 0.8)

    def on_start(self) -> None:
        email, role = next(_USER_CYCLE)
        self.role = role
        self.headers: dict[str, str] = {}
        resp = self.client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": _DEV_PASSWORD},
            name="/api/v1/auth/login",
        )
        if resp.status_code == 200:
            token = resp.json().get("access_token", "")
            self.headers = {"Authorization": f"Bearer {token}"}

    @task(4)
    def get_health(self) -> None:
        self.client.get("/health", name="/health")

    @task(2)
    def get_readiness(self) -> None:
        self.client.get("/ready", name="/ready")

    @task(4)
    def list_refund_cases(self) -> None:
        self.client.get(
            "/api/v1/refunds?limit=25&offset=0&sort_dir=desc",
            headers=self.headers,
            name="/api/v1/refunds",
        )

    @task(3)
    def analytics_overview_and_refunds(self) -> None:
        self.client.get(
            "/api/v1/analytics/overview",
            headers=self.headers,
            name="/api/v1/analytics/overview",
        )
        self.client.get(
            "/api/v1/analytics/refunds",
            headers=self.headers,
            name="/api/v1/analytics/refunds",
        )

    @task(3)
    def list_reviews(self) -> None:
        self.client.get(
            "/api/v1/reviews?limit=25&offset=0&sort_by=priority&sort_dir=asc",
            headers=self.headers,
            name="/api/v1/reviews",
        )

    @task(2)
    def search_policies(self) -> None:
        self.client.get(
            "/api/v1/policies/search?q=damaged&top_k=5",
            headers=self.headers,
            name="/api/v1/policies/search",
        )

    @task(2)
    def list_audit_logs(self) -> None:
        if self.role in ("senior_reviewer", "admin"):
            self.client.get(
                "/api/v1/audit-logs?limit=25&offset=0",
                headers=self.headers,
                name="/api/v1/audit-logs",
            )

    @task(1)
    def submit_simulated_investigation(self) -> None:
        self.client.post(
            "/api/v1/refunds/investigate",
            headers=self.headers,
            json={
                "customer_email": "diana.frost@example.com",
                "order_ref": f"ORD-LOAD-{uuid.uuid4().hex[:6].upper()}",
                "reason_text": "Locust baseline simulation claim for damaged item packaging.",
                "requested_amount_cents": 4500,
                "currency": "USD",
                "priority": "medium",
                "idempotency_key": f"locust-{uuid.uuid4()}",
                "is_simulation": True,
            },
            name="/api/v1/refunds/investigate",
        )
