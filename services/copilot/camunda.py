"""Camunda 8 REST client (TDD 6.1): job activation by long polling, completion, failure, message publication."""
from __future__ import annotations

from typing import Any

import httpx

from . import config


class Camunda:
    def __init__(self, client: httpx.AsyncClient | None = None) -> None:
        self.client = client or httpx.AsyncClient(
            base_url=config.env("CAMUNDA_REST_URL"),
            auth=(config.env("CAMUNDA_USER"), config.secret("CAMUNDA_PASSWORD")),
            timeout=5.0)

    async def activate(self, job_type: str, worker: str, max_jobs: int, job_timeout_ms: int,
                       request_timeout_ms: int) -> list[dict[str, Any]]:
        response = await self.client.post("/v2/jobs/activation", json={
            "type": job_type, "worker": worker, "timeout": job_timeout_ms, "maxJobsToActivate": max_jobs,
            "requestTimeout": request_timeout_ms}, timeout=request_timeout_ms / 1000 + 10)
        response.raise_for_status()
        return response.json().get("jobs", [])

    async def complete(self, job_key: str, variables: dict[str, Any]) -> None:
        response = await self.client.post(f"/v2/jobs/{job_key}/completion", json={"variables": variables})
        if response.status_code != 404:  # 404: already completed or timed out and taken by another worker
            response.raise_for_status()

    async def fail(self, job_key: str, retries: int, backoff_ms: int, message: str) -> None:
        response = await self.client.post(f"/v2/jobs/{job_key}/failure", json={
            "retries": retries, "retryBackOff": backoff_ms, "errorMessage": message[:500]})
        if response.status_code != 404:
            response.raise_for_status()

    async def publish_message(self, name: str, correlation_key: str, variables: dict[str, Any],
                              message_id: str, ttl_ms: int = 60000) -> None:
        response = await self.client.post("/v2/messages/publication", json={
            "name": name, "correlationKey": correlation_key, "timeToLive": ttl_ms, "messageId": message_id,
            "variables": variables})
        if response.status_code == 409:  # the engine already holds a message with this id: a duplicate publish
            return
        response.raise_for_status()

    async def create_instance(self, process_id: str, variables: dict[str, Any]) -> str:
        response = await self.client.post("/v2/process-instances", json={
            "processDefinitionId": process_id, "variables": variables})
        response.raise_for_status()
        return str(response.json()["processInstanceKey"])
