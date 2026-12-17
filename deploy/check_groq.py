"""List Groq models and optionally send a fictional SchemaPilot investigation."""
import argparse
import asyncio
from getpass import GetPassWarning, getpass
import os
import re
import warnings

import httpx

from app.investigation.documentation import PROVIDERS, VectorStore
from app.investigation.evidence import InvestigationContext, validate_grounding
from app.investigation.groq import GPT_OSS_MODELS, GroqProvider, ProviderFailure
from app.investigation.schema import LocalEvidence

MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_./:-]{0,119}")


def fictional_context():
    change = LocalEvidence(id="C1", description="A fictional migration removes an optional text column.")
    citations = VectorStore(PROVIDERS["word-hash.v1"]).retrieve(["PostgreSQL drop column dependencies ALTER TABLE"], limit=2)
    outbound = {
        "confirmed_schema_changes": [{"id": change.id, "operation": "drop_column", "table": "table-1",
                                      "column": "column-2", "description": change.description}],
        "deterministic_risk_findings": [],
        "observed_dependency_paths": [],
        "experimental_ml": None,
        "retrieved_documentation": [item.model_dump(mode="json", exclude={"relevance", "verified_on"})
                                    for item in citations],
        "missing_information": ["Application usage of the column is unknown."],
        "focus": "initial_investigation",
    }
    return InvestigationContext(outbound, [change], citations, outbound["missing_information"])


async def check(key, models, chat):
    async with httpx.AsyncClient(timeout=12, follow_redirects=False, trust_env=False) as client:
        catalog = await GroqProvider(client, key, models[0]).list_models()
        public_ids = sorted(model for model in catalog if MODEL_ID.fullmatch(model) and key not in model
                            and "gsk_" not in model)
        print("Active model IDs in the catalog returned for this API key:")
        for model in public_ids:
            print(f"  {model}")
        if not chat:
            return 0
        context = fictional_context()
        failed = False
        for model in models:
            if model not in public_ids:
                print(f"{model}: absent from the active catalog; chat skipped")
                failed = True
                continue
            try:
                generated = await GroqProvider(client, key, model).generate(context.outbound)
                validate_grounding(generated, context)
                print(f"{model}: live chat, structured JSON and evidence validation passed")
            except ProviderFailure as error:
                print(f"{model}: {error.code}. {error}")
                failed = True
        return int(failed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chat", action="store_true", help="Send one fictional evidence bundle per selected model.")
    parser.add_argument("--model", action="append", help="Limit chat to this model ID. Repeat for additional models.")
    args = parser.parse_args()
    models = args.model or sorted(GPT_OSS_MODELS)
    if any(not MODEL_ID.fullmatch(model) or "gsk_" in model for model in models):
        parser.error("Supply model IDs only.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", GetPassWarning)
            key = os.environ.get("GROQ_API_KEY") or getpass("Groq API key (hidden): ")
    except (EOFError, GetPassWarning):
        parser.error("Use an interactive terminal for the hidden prompt or an existing GROQ_API_KEY environment variable.")
    if not re.fullmatch(r"[!-~]+", key) or any(quote in key for quote in ('\"', "'")):
        parser.error("Supply a nonempty Groq API key without spaces or quotes.")
    if any(key in model for model in models):
        parser.error("Supply model IDs only.")
    try:
        return asyncio.run(check(key, models, args.chat))
    except ProviderFailure as error:
        print(f"Model catalog: {error.code}. {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
