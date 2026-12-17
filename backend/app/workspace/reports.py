import csv
from dataclasses import dataclass
from datetime import UTC, datetime
from html import escape
from io import BytesIO, StringIO
import json
from pathlib import Path
import re

from fastapi import Response
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

from ..ingestion.validation import reject
from ..intelligence.compare import compare_schemas
from ..intelligence.snapshots import get_snapshot
from ..investigation.service import get_report
from ..migration.service import details
from ..ml.service import RELEASE_DIR
from ..risk.analyses import load_analysis

ARTIFACTS = Path(__file__).with_name("artifacts")
MAX_PDF_ROWS = 160


@dataclass(frozen=True)
class Report:
    title: str
    data: dict
    columns: tuple[str, ...]
    rows: list[tuple]
    notes: tuple[str, ...] = ()


def raw(model):
    return model.model_dump(mode="json")


def source_list(sources):
    return ", ".join(f"{source.path}:{source.line}" for source in sources)


def comparison(engine, owner, before, after):
    old = get_snapshot(engine, owner, before)
    new = get_snapshot(engine, owner, after)
    changes = compare_schemas(old.document, new.document)
    rows = [(item.change, item.object_type, item.name, item.description, source_list(item.sources)) for item in changes]
    diagnostics = tuple(f"{snapshot.label}: {item.message} ({item.source.path}:{item.source.line})"
                        for snapshot in (old, new) for item in snapshot.document.diagnostics)
    inventories = tuple(
        f"{side} schema: {table.schema_name}.{table.name} · {len(table.columns)} columns · "
        f"{len(table.constraints)} constraints · {len(table.indexes)} indexes · {table.source.path}:{table.source.line}"
        for side, snapshot in (("Baseline", old), ("Target", new)) for table in snapshot.document.tables.values()
    )
    return Report("Schema comparison", {"baseline": raw(old), "target": raw(new), "changes": [raw(i) for i in changes]},
                  ("Change", "Object type", "Object", "Finding", "Source"), rows,
                  (f"Baseline: {old.label} · {old.table_count} tables", f"Target: {new.label} · {new.table_count} tables",
                   f"{len(changes)} structural changes · {len(diagnostics)} extraction diagnostics", *diagnostics, *inventories))


def risk(engine, owner, analysis):
    identity, result = load_analysis(engine, owner, analysis)
    rows = [(item.severity, item.rule_id, item.subject.name, item.description, item.mitigation,
             " → ".join(" / ".join(table.name for table in path.tables) for path in item.evidence.paths),
             source_list(item.evidence.sources), json.dumps(raw(item.evidence), ensure_ascii=False))
            for item in result.findings]
    counts = identity.summary.severity_counts.model_dump()
    return Report("Migration risk assessment", {"assessment": raw(identity), "findings": [raw(i) for i in result.findings]},
                  ("Severity", "Rule", "Object", "Finding", "Mitigation", "Dependency paths", "Source", "Evidence"), rows,
                  ("Deterministic assessment: " + identity.summary.assessment.replace("_", " "),
                   " · ".join(f"{key.title()} {number}" for key, number in counts.items()),
                   *identity.summary.coverage.limitations))


def load_research():
    names = ("phase6-errors", "phase61-results", "phase61-selection")
    return {"frozen": json.loads((RELEASE_DIR / "manifest.json").read_text(encoding="utf-8")),
            **{name: json.loads((ARTIFACTS / (name + ".json")).read_text(encoding="utf-8")) for name in names}}


def high(metrics, field):
    return metrics["classes"]["high"][field]


def research():
    data = load_research()
    frozen, offline = data["frozen"], data["phase61-results"]
    locked = data["phase61-selection"]["candidates"]
    rows = [("Phase 6 authored scenarios", key, item["validation"]["macro_f1"], item["test"]["macro_f1"],
             high(item["test"], "precision"), high(item["test"], "recall"))
            for key, item in frozen["models"].items()]
    for key, item in offline["stress_results"].items():
        candidate = locked.get(key)
        val = candidate["variants"][candidate["selected_variant"]]["validation"]["macro_f1"] if candidate else None
        metric = item["metrics"]
        rows.append(("Phase 6.1 stress holdout", key, val, metric["macro_f1"], high(metric, "precision"), high(metric, "recall")))
    errors = data["phase6-errors"][frozen["selected"]]["test"]["misclassified"]
    false_calls = tuple(f"{i['id']}: authored label {i['actual']}, predicted {i['predicted']}. {i['scenario']}" for i in errors)
    offline_selected = offline["stress_results"][offline["selected_model"]]["predictions"]
    offline_errors = tuple(f"{i['id']}: scenario label {i['actual']}, predicted {i['predicted']} · {i['provenance']}"
                           for i in offline_selected if i["actual"] != i["predicted"])
    return Report("Experimental ML evaluation", data,
                  ("Experiment", "Model", "Validation macro F1", "Holdout macro F1", "High-risk precision", "High-risk recall"), rows,
                  (f"Frozen version {frozen['model_version']} · {sum(frozen['class_distribution'].values())} project-authored synthetic cases",
                   f"Phase 6.1 candidate: {offline['selected_model']} · offline only. {offline['promotion']}",
                   "No independent labels or production outcomes. Scores are uncalibrated scenario scores.",
                   *frozen["limitations"], *false_calls, *offline_errors))


def investigation(engine, owner, analysis, report_id):
    data = raw(get_report(engine, owner, analysis, report_id))
    rows = [(key.replace("_", " "), item["text"], ", ".join(item["evidence"]))
            for key in ("potential_impacts", "recommendations", "migration_considerations", "validation_steps")
            for item in data[key]]
    notes = (f"Groq · {data['model']} · {data['created_at']}", data["summary"]["text"],
             *(f"Confirmed {i['id']} · {i['description']}" for i in data["confirmed_findings"]),
             *(f"Evidence {i['id']} · {i['description']} · {i.get('object_name') or ''}" for i in data["supporting_evidence"]),
             *(f"Documentation {i['id']} · {i['title']} · {i['url']} · {i['excerpt']}" for i in data["retrieved_sources"]),
             *data["missing_information"], *data["limitations"])
    return Report("AI migration investigation", data, ("Section", "Explanation", "Citations"), rows, notes)


def migration(engine, owner, draft_id, version):
    data = raw(details(engine, owner, draft_id, version, None))
    entry = data["version"]
    historical = entry["version"] != data["current_version"]
    live = entry["sandbox"]
    static = entry["validation"]
    source = live or static or {}
    rows = [("Check", item["object_name"], item["result"], item["expectation"]) for item in source.get("tests", [])]
    for run, report in (("Static", static), ("Sandbox", live)):
        if report:
            rows.extend((run, i["object_name"] or i["rule_id"], i["severity"], f"{i['evidence']} {i['recommendation']}")
                        for i in report["findings"])
    status = entry["status"]
    data["reported_version_status"] = status
    notes = (f"Draft {draft_id} · version {entry['version']} · {entry['created_at']}",
             f"{'Historical' if historical else 'Current'} version review status: {status.replace('_', ' ')}",
             "Static validation: " + (static["status"] if static else "not run"),
             "Sandbox: " + (live["status"] if live else "not run"),
             "Target catalog: " + ("not compared" if not live or live["target_matches"] is None else
                                    "matches" if live["target_matches"] else "differs"),
             "Reviewed rollback: " + (live["rollback"].replace("_", " ") if live else "not run"),
             "Sandbox checks use empty schemas. Production rows, clients and workload are unverified.",
             *data["rollback_limitations"], *data["generation_notes"])
    return Report("Migration validation", data, ("Category", "Object or rule", "Result", "Evidence"), rows, notes)


def csv_cell(value):
    if value is None:
        return ""
    if isinstance(value, str) and (value.startswith(("\t", "\r", "\n")) or value.lstrip().startswith(("=", "+", "-", "@"))):
        return "'" + value
    return value


def pdf(report, generated):
    target = BytesIO()
    document = SimpleDocTemplate(target, title=report.title, author="SchemaPilot", subject="SchemaPilot workspace report",
                                 leftMargin=48, rightMargin=48, topMargin=65, bottomMargin=52)
    styles = getSampleStyleSheet()
    title = ParagraphStyle("ReportTitle", parent=styles["Title"], alignment=TA_LEFT,
                           textColor=colors.HexColor("#182a22"), fontSize=24, leading=28)
    body = ParagraphStyle("ReportBody", parent=styles["BodyText"], spaceAfter=6, leading=14,
                          textColor=colors.HexColor("#27372d"))
    headline = ParagraphStyle("ReportHeadline", parent=body, fontName="Helvetica-Bold", spaceBefore=8,
                              keepWithNext=True, textColor=colors.HexColor("#246342"))
    # Paragraph uses a markup parser, so all record content is escaped.
    def safe(text):
        return escape(re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(text)))

    story = [Paragraph(safe(report.title), title), Paragraph(safe(generated), body), Spacer(1, 14)]
    for note in report.notes[:MAX_PDF_ROWS]:
        story.append(Paragraph(safe(note[:3000]), body))
    if len(report.notes) > MAX_PDF_ROWS or len(report.rows) > MAX_PDF_ROWS:
        story.append(Paragraph("This PDF is a review summary. Use JSON for the complete record or CSV for the complete table.", body))
    story.append(Paragraph("Results", headline))
    if not report.rows:
        story.append(Paragraph("No results were recorded in this section.", body))
    for row in report.rows[:MAX_PDF_ROWS]:
        lead = " · ".join(map(str, row[:3]))
        story.append(Paragraph(safe(lead[:800]), headline))
        tail = [f"<b>{safe(label)}</b> {safe(str(value)[:1300])}" for label, value in zip(report.columns[3:], row[3:])
                if value is not None and value != "" and (label != "Evidence" or len(str(value)) <= 1200)]
        story.append(Paragraph("<br/>".join(tail) if tail else " ", body))

    def decorate(canvas, doc):
        canvas.setFillColor(colors.HexColor("#246342"))
        canvas.setFont("Helvetica-Bold", 10)
        canvas.drawString(48, doc.pagesize[1] - 34, "SCHEMAPILOT  /  WORKSPACE REPORT")
        canvas.setStrokeColor(colors.HexColor("#d7e4dc"))
        canvas.line(48, 44, doc.pagesize[0] - 48, 44)
        canvas.setFont("Helvetica", 9)
        canvas.drawRightString(doc.pagesize[0] - 48, 29, f"Page {doc.page}")

    document.build(story, onFirstPage=decorate, onLaterPages=decorate)
    return target.getvalue()


def download(report, extension):
    generated = datetime.now(UTC).isoformat(timespec="seconds")
    if extension == "pdf":
        content, mime = pdf(report, generated), "application/pdf"
    elif extension == "csv":
        output = StringIO(newline="")
        writer = csv.writer(output)
        writer.writerow(report.columns)
        writer.writerows(tuple(csv_cell(value) for value in row) for row in report.rows)
        content, mime = output.getvalue().encode("utf-8-sig"), "text/csv"
    elif extension == "json":
        content, mime = json.dumps({"report": report.title, "generated_at": generated, "data": report.data},
                                   ensure_ascii=False, allow_nan=False), "application/json"
    else:
        reject("unsupported_report_format", "Choose PDF, JSON, or CSV.", 422)
    filename = "schemapilot-" + report.title.lower().replace(" ", "-") + "." + extension
    return Response(content=content, media_type=mime, headers={
        "Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
    })
