"""Load test for POST /v1/compare (Prompt 10 acceptance: p95 < 800 ms on a warm cache).

    uvx locust -f infra/load/compare.py --host http://localhost:8000 \
        --headless -u 20 -r 5 -t 60s

Needs a seeded stack with prices (make seed import-pincodes import-golden refresh-prices).
Each simulated user gets its own anonymous device session, so the per-user rate limit
(30 compares per minute) is respected by waiting 2-4 s between compares.
"""

from __future__ import annotations

import os
import random
import uuid

from locust import HttpUser, between, task

PINCODE = os.environ.get("LOAD_PINCODE", "560034")
CART_SIZE = (3, 12)


class CompareUser(HttpUser):
    wait_time = between(2, 4)

    def on_start(self) -> None:
        device = f"load-{uuid.uuid4().hex}"
        tok = self.client.post("/v1/auth/device", json={"device_id": device}).json()
        self.client.headers["Authorization"] = f"Bearer {tok['access_token']}"
        found = self.client.get("/v1/catalog/search", params={"q": "a", "limit": 50}).json()
        rows = found if isinstance(found, list) else found.get("results", found.get("items", []))
        self.product_ids = [r["id"] for r in rows] or []
        # A few fixed carts per user so most requests hit the 5-minute compare cache.
        self.carts = [
            random.sample(
                self.product_ids, k=min(len(self.product_ids), random.randint(*CART_SIZE))
            )
            for _ in range(3)
        ]

    @task
    def compare(self) -> None:
        cart = random.choice(self.carts)
        items = [{"product_id": p, "qty": 1 + i % 2} for i, p in enumerate(cart)]
        with self.client.post(
            "/v1/compare",
            json={"items": items, "pincode": PINCODE},
            name="/v1/compare",
            catch_response=True,
        ) as r:
            if r.status_code != 200:
                r.failure(f"{r.status_code}: {r.text[:200]}")
