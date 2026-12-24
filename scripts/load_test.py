"""Test de charge Locust (extra)."""

from locust import HttpUser, between, task


class ScoreUser(HttpUser):
    wait_time = between(0.1, 0.5)

    @task
    def score(self) -> None:
        self.client.get("/health")
