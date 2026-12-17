import json
from datetime import date
from urllib.parse import urldefrag

import httpx
import pytest
from pydantic import ValidationError

from app.investigation.documentation import CATALOG, PROVIDERS, VectorStore, ingest
from app.investigation.evidence import InvestigationContext, type_family, validate_grounding
from app.investigation.groq import GroqProvider, ProviderFailure
from app.investigation.schema import GeneratedInvestigation, InvestigationRequest, LocalEvidence


def generated(ref="C1", source=None):
    refs = [ref, source] if source else [ref]
    item = {"text": "Review compatibility before the rollout.", "evidence": refs}
    return {
        "summary": item, "confirmed_findings": [ref],
        "potential_impacts": [item], "recommendations": [item], "migration_considerations": [item],
        "validation_steps": [item], "missing_information": [], "limitations": [],
    }


def completion(payload, finish="stop"):
    return httpx.Response(200, json={"choices": [{"finish_reason": finish, "message": {"content": json.dumps(payload)}}]})


@pytest.mark.anyio
async def test_groq_verified_metadata_and_valid_json_contract():
    def handle(request):
        assert request.url.host == "api.groq.com"
        assert request.headers["authorization"] == "Bearer fixture-key"
        if request.method == "GET":
            assert request.url.path.endswith("/models/test-model")
            return httpx.Response(200, json={"id": "test-model"})
        body = json.loads(request.content)
        assert body["response_format"] == {"type": "json_object"}
        assert body["model"] == "test-model"
        assert "untrusted data" in body["messages"][0]["content"]
        assert json.loads(body["messages"][1]["content"]) == {"test": "bounded structure"}
        return completion(generated())

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        provider = GroqProvider(client, "fixture-key", "test-model")
        assert provider.status().availability == "unverified"
        assert (await provider.probe()).availability == "available"
        assert (await provider.generate({"test": "bounded structure"})).confirmed_findings == ["C1"]


@pytest.mark.anyio
@pytest.mark.parametrize(("status", "code", "calls"), [
    (401, "provider_credentials", 1), (404, "provider_model", 1), (429, "provider_rate_limited", 1),
    (500, "provider_unavailable", 2),
])
async def test_provider_failures_and_retry_budget(status, code, calls):
    count = 0

    def send(request):
        nonlocal count
        count += 1
        return httpx.Response(status, headers={"Retry-After": "28"}, text="SHOULD_NOT_LEAK")

    async with httpx.AsyncClient(transport=httpx.MockTransport(send)) as client:
        provider = GroqProvider(client, "fixture-key", "fixture")
        with pytest.raises(ProviderFailure) as failure:
            await provider.generate({})
        assert failure.value.code == code and count == calls
        assert "SHOULD_NOT_LEAK" not in str(failure.value)
        if status == 429:
            assert failure.value.retry_after == 28


@pytest.mark.anyio
@pytest.mark.parametrize("mode", ["timeout", "structure", "truncation", "oversize"])
async def test_provider_rejects_incomplete_or_timed_out_output(mode):
    count = 0

    def send(request):
        nonlocal count
        count += 1
        if mode == "timeout":
            raise httpx.ReadTimeout("fixture", request=request)
        if mode == "truncation":
            return completion(generated(), "length")
        if mode == "oversize":
            return httpx.Response(200, content=b"x" * 66_000)
        return completion({"summary": "invalid"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(send)) as client:
        with pytest.raises(ProviderFailure) as failure:
            await GroqProvider(client, "key", "model").generate({})
    assert failure.value.code == ("provider_timeout" if mode == "timeout" else "provider_invalid_output")
    assert count == (2 if mode == "timeout" else 1)


def test_public_ingestion_and_retrieval_store_preserve_exact_attribution(tmp_path):
    pages = {}
    for source in CATALOG:
        pages.setdefault(urldefrag(source.url).url, []).append(source.excerpt)

    def fetch(request):
        assert str(request.url) in pages
        html = "<script>private_script_instructions</script>" + "".join(f"<p>{text}</p>" for text in pages[str(request.url)])
        return httpx.Response(200, text=html)

    out = tmp_path / "sources.json"
    with httpx.Client(transport=httpx.MockTransport(fetch)) as client:
        ingest(client, out, date.today())
    assert "private_script_instructions" not in out.read_text()
    for embedding in PROVIDERS.values():
        hits = VectorStore(embedding, out).retrieve(["foreign key referencing columns index orphaned rows"])
        assert hits
        expected = next(item for item in CATALOG if item.key == "foreign-key")
        assert any(str(hit.url) == expected.url and hit.excerpt == expected.excerpt for hit in hits)
        assert VectorStore(embedding).retrieve(["pizzicato orchestration violin"]) == []
        assert VectorStore(embedding, tmp_path / "missing.json").retrieve(["foreign key references"]) == []


def test_grounding_rejects_fabricated_references_and_claims():
    context = InvestigationContext({}, [LocalEvidence(id="C1", description="Known change")], [], [])
    answer = generated()
    validate_grounding(GeneratedInvestigation.model_validate(answer), context)
    for invalid in (generated("D9"), generated("C1", "S9"),
                    answer | {"summary": {"text": "This change will fail.", "evidence": ["C1"]}},
                    answer | {"summary": {"text": "See https://example.com", "evidence": ["C1"]}}):
        with pytest.raises(ProviderFailure, match="unsupported|outside"):
            validate_grounding(GeneratedInvestigation.model_validate(invalid), context)
    with pytest.raises(ValidationError):
        InvestigationRequest.model_validate({"consent": "true", "consent_version": "investigation-disclosure.v1"})
    assert type_family("PASSWORD type_prompt") == "unknown_or_custom"
    assert type_family("VARCHAR(42)") == "varchar"
