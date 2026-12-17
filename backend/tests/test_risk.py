from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.intelligence.extract import InputFile, extract_schema
from app.risk.engine import assess
from app.risk.features import extract_features
from app.risk.schema import FeatureVector


def sql(text, path="schema.sql"):
    return extract_schema([InputFile(uuid4(), path, "sql", text.encode())])


def rules(report):
    return {item.rule_id for item in report.findings}


@pytest.mark.parametrize("before,after,rule,level", [
    ("CREATE TABLE t(id int)", "CREATE TABLE next(id int)", "DROP_TABLE", "critical"),
    ("CREATE TABLE t(id int, old text)", "CREATE TABLE t(id int)", "DROP_COLUMN", "high"),
    ("CREATE TABLE t(id int CHECK (id > 0))", "CREATE TABLE t(id int)", "DROP_CONSTRAINT", "medium"),
    ("CREATE TABLE p(id int PRIMARY KEY); CREATE TABLE t(x int REFERENCES p(id))",
     "CREATE TABLE p(id int PRIMARY KEY); CREATE TABLE t(x int)", "DROP_FOREIGN_KEY", "high"),
    ("CREATE TABLE t(id int); CREATE INDEX useful ON t(id)", "CREATE TABLE t(id int)", "DROP_INDEX", "medium"),
    ("CREATE TABLE t(id int)", "CREATE TABLE t(id bigint)", "COLUMN_TYPE_CHANGED", "medium"),
    ("CREATE TABLE t(id bigint)", "CREATE TABLE t(id int)", "LOSSY_TYPE_CONVERSION", "high"),
    ("CREATE TABLE t(code varchar(80))", "CREATE TABLE t(code varchar(20))", "LOSSY_TYPE_CONVERSION", "high"),
    ("CREATE TABLE t(value numeric(8,4))", "CREATE TABLE t(value numeric(8,2))", "LOSSY_TYPE_CONVERSION", "high"),
    ("CREATE TABLE t(value timestamp)", "CREATE TABLE t(value date)", "LOSSY_TYPE_CONVERSION", "high"),
    ("CREATE TABLE t(id int)", "CREATE TABLE t(id int NOT NULL)", "TIGHTEN_NULLABILITY", "high"),
    ("CREATE TABLE t(id int DEFAULT 42)", "CREATE TABLE t(id int)", "REMOVE_DEFAULT", "medium"),
    ("CREATE TABLE t(id int)", "CREATE TABLE t(id int, required text NOT NULL)", "ADD_REQUIRED_COLUMN", "high"),
    ("CREATE TABLE t(id int, CONSTRAINT k PRIMARY KEY(id))", "CREATE TABLE t(id int NOT NULL)",
     "PRIMARY_KEY_CHANGED", "high"),
    ("CREATE TABLE t(id int)", "CREATE TABLE t(id int, CONSTRAINT u UNIQUE(id))", "UNIQUE_CONSTRAINT_CHANGED", "medium"),
    ("CREATE TABLE t(id int)", "CREATE TABLE t(id int, CONSTRAINT u CHECK(id > 0))", "CONSTRAINT_VALIDATION_COST", "medium"),
    ("CREATE TABLE t(id int)", "CREATE TABLE t(id int, event_time timestamptz DEFAULT clock_timestamp())",
     "POSSIBLE_TABLE_REWRITE", "medium"),
    ("CREATE TABLE t(id int)", "CREATE TABLE t(id bigint)", "POSSIBLE_TABLE_REWRITE", "medium"),
    ("CREATE TABLE p(id int PRIMARY KEY); CREATE TABLE t(x int)",
     "CREATE TABLE p(id int PRIMARY KEY); CREATE TABLE t(x int REFERENCES p(id))", "FOREIGN_KEY_CHANGED", "high"),
])
def test_individual_structural_rules(before, after, rule, level):
    report = assess(sql(before, "before.sql"), sql(after, "after.sql"))
    found = [item for item in report.findings if item.rule_id == rule]
    assert len(found) == 1
    selected = found[0]
    assert selected.severity == level
    assert selected.evidence.comparison_ids and selected.evidence.sources
    assert selected.trigger and selected.required_evidence and selected.mitigation
    assert report.summary.total_findings == sum(report.summary.severity_counts.model_dump().values())


def test_safe_changes_replacements_and_categories():
    safe = assess(sql("CREATE TABLE t(id int PRIMARY KEY, name varchar(10))"),
                  sql("CREATE TABLE t(id integer PRIMARY KEY, name varchar(50), note text, filled int NOT NULL DEFAULT 0)"))
    assert rules(safe) == {"COLUMN_TYPE_CHANGED"}
    assert safe.summary.assessment == "informational"
    assert safe.features.added_columns == 2
    assert safe.features.known_type_changes == 1
    assert len(safe.summary.affected_tables) == 1

    renamed = assess(
        sql("CREATE TABLE t(id int CONSTRAINT old_pk PRIMARY KEY); CREATE INDEX old_name ON t(id)"),
        sql("CREATE TABLE t(id int CONSTRAINT new_pk PRIMARY KEY); CREATE INDEX new_name ON t(id)"),
    )
    assert renamed.summary.assessment == "no_rules_triggered"
    assert renamed.features.removed_indexes == 1
    assert not renamed.findings

    no_changes = assess(sql("CREATE TABLE t(id integer)"), sql("CREATE TABLE t(id int)"))
    assert no_changes.summary.assessment == "no_rules_triggered"
    assert no_changes.features.structural_operations == 0


def test_constraint_kind_changes_expose_removal_and_addition():
    base = "CREATE TABLE p(id int PRIMARY KEY); "
    report = assess(sql(base + "CREATE TABLE t(id int, CONSTRAINT k FOREIGN KEY (id) REFERENCES p(id))"),
                    sql(base + "CREATE TABLE t(id int, CONSTRAINT k CHECK (id > 0))"))
    assert {"DROP_FOREIGN_KEY", "CONSTRAINT_VALIDATION_COST"} <= rules(report)


def test_failed_table_coverage_does_not_report_every_table_removed():
    report = assess(sql("CREATE TABLE t(id int)"), sql("CREATE VIEW v AS SELECT 1"))
    assert report.summary.coverage.after_blocking_diagnostics > 0
    assert "DROP_TABLE" not in rules(report)
    assert any("withheld" in note for note in report.summary.coverage.limitations)


def test_dependency_paths_are_exact_directional_deduplicated_and_backed_by_sources():
    baseline = """
CREATE TABLE parent(id int PRIMARY KEY, alternate int UNIQUE, spare int);
CREATE TABLE child(id int PRIMARY KEY, parent_id int REFERENCES parent(id), other int REFERENCES parent(alternate));
CREATE TABLE grandchild(child_id int REFERENCES child(id));
CREATE TABLE unrelated(id int);
"""
    previous = sql(baseline)
    report = assess(previous, sql(baseline.replace("id int PRIMARY KEY, alternate", "id bigint PRIMARY KEY, alternate", 1)))
    findings = [item for item in report.findings if item.rule_id == "REFERENCED_COLUMN_CHANGED"]
    assert len(findings) == 1
    paths = findings[0].evidence.paths
    assert {tuple(table.name for table in path.tables) for path in paths} == {
        ("public.child", "public.parent"), ("public.grandchild", "public.child", "public.parent"),
    }
    assert all("public.child.other" not in [item.name for item in path.columns] for path in paths)
    assert all(path.side == "before" and path.relationship_ids and path.sources for path in paths)
    assert "DOWNSTREAM_DEPENDENCY_IMPACT" in rules(report)
    assert "public.unrelated" not in {item.name for item in report.summary.affected_tables}
    assert len({item.id for item in report.findings}) == len(report.findings)

    unrelated = assess(previous, sql(baseline.replace("spare int", "spare bigint")))
    assert not {"REFERENCED_COLUMN_CHANGED", "DOWNSTREAM_DEPENDENCY_IMPACT"} & rules(unrelated)


def test_unnamed_fk_replacement_is_one_change_and_validation_has_target_evidence():
    previous = sql("CREATE TABLE a(id int PRIMARY KEY); CREATE TABLE b(id int PRIMARY KEY); CREATE TABLE c(x int REFERENCES a(id))")
    next_doc = sql("CREATE TABLE a(id int PRIMARY KEY); CREATE TABLE b(id int PRIMARY KEY); CREATE TABLE c(x int REFERENCES b(id))")
    report = assess(previous, next_doc)
    changed = next(item for item in report.findings if item.rule_id == "FOREIGN_KEY_CHANGED")
    assert len(changed.evidence.comparison_ids) == 2
    assert "DROP_FOREIGN_KEY" not in rules(report)
    assert report.features.modified_constraints == 1

    bad = sql("CREATE TABLE b(id int PRIMARY KEY); CREATE TABLE c(x int REFERENCES a(id))")
    violated = assess(previous, bad)
    evidence = next(item for item in violated.findings if item.rule_id == "NEW_DEPENDENCY_VIOLATION")
    assert "table absent" in evidence.description
    assert evidence.evidence.related[0].name == "public.a"


def test_missing_index_only_reports_new_or_lost_observed_coverage():
    tables = "CREATE TABLE p(id int PRIMARY KEY); CREATE TABLE c(x int REFERENCES p(id), y int);"
    covered = sql(tables + " CREATE INDEX coverage ON c(x); CREATE INDEX unrelated ON c(y);")
    uncovered = sql(tables)
    report = assess(covered, uncovered)
    findings = [item for item in report.findings if item.rule_id == "FK_WITHOUT_OBSERVED_INDEX"]
    assert len(findings) == 1 and len(findings[0].evidence.comparison_ids) == 1
    assert findings[0].evidence.after["referencing_columns"] == ["x"]
    replacement = sql(tables + " CREATE INDEX broader ON c(x,y);")
    assert "FK_WITHOUT_OBSERVED_INDEX" not in rules(assess(covered, replacement))
    unrelated = sql(tables + " CREATE INDEX unrelated ON c(y);")
    assert "FK_WITHOUT_OBSERVED_INDEX" not in rules(assess(unrelated, uncovered))
    partial = sql(tables + " CREATE INDEX partial ON c(x) WHERE x > 2;")
    assert "FK_WITHOUT_OBSERVED_INDEX" in rules(assess(covered, partial))


def test_incomplete_schema_records_coverage_without_inventing_relationships():
    previous = sql("CREATE TABLE c(x int REFERENCES outside_project(id)); CREATE INDEX x_index ON c(x);")
    next_doc = sql("CREATE TABLE c(x bigint REFERENCES outside_project(id)); CREATE VIEW other AS SELECT x FROM c;")
    result = assess(previous, next_doc)
    assert result.summary.coverage.after_blocking_diagnostics == 1
    assert result.summary.coverage.before_graph_issues == 1
    assert not {"FK_WITHOUT_OBSERVED_INDEX", "NEW_DEPENDENCY_VIOLATION", "DOWNSTREAM_DEPENDENCY_IMPACT"} & rules(result)
    assert all(not item.evidence.paths for item in result.findings)


def orm(include_target=True, relationship=True):
    declarations = """from sqlalchemy.orm import mapped_column, Mapped, relationship
class Source(Base):
    __tablename__ = "owners"
    id: Mapped[int] = mapped_column(primary_key=True)
"""
    if relationship:
        declarations += '    related = relationship("Target")\n'
    if include_target:
        declarations += """class Target(Base):
    __tablename__ = "things"
    id: Mapped[int] = mapped_column(primary_key=True)
"""
    return extract_schema([InputFile(uuid4(), "models.py", "sqlalchemy", declarations.encode())])


def test_orm_dependency_is_labeled_and_excludes_unresolved_paths():
    report = assess(orm(), orm(include_target=False))
    finding = next(item for item in report.findings if item.rule_id == "ORM_RELATIONSHIP_IMPACT")
    assert finding.evidence.paths[0].kind == "orm"
    assert [item.name for item in finding.evidence.paths[0].tables] == ["public.owners", "public.things"]
    assert "DOWNSTREAM_DEPENDENCY_IMPACT" not in rules(report)
    assert "ORM_MAPPING_CHANGED" in rules(assess(orm(), orm(relationship=False)))


def test_features_shared_interface_reproducible_no_rule_severity_and_strict_input():
    previous = sql("CREATE TABLE t(id int PRIMARY KEY, value text DEFAULT 'x', gone int); CREATE INDEX gone_index ON t(gone);")
    next_doc = sql("CREATE TABLE t(id bigint PRIMARY KEY, value text NOT NULL, added boolean);")
    result = assess(previous, next_doc)
    expected = extract_features(previous, next_doc)
    assert result.features == expected == extract_features(previous, next_doc)
    empty_version = FeatureVector.model_validate_json(expected.model_dump_json())
    assert empty_version == expected
    values = expected.model_dump()
    assert values["schema_version"] == "migration-features.v1"
    assert values["affected_tables"] == 1
    assert values["removed_columns"] == values["added_columns"] == values["removed_indexes"] == 1
    assert values["modified_columns"] == 2
    assert values["destructive_operations"] == 2
    assert values["contains_type_conversion"] == values["contains_nullability_change"] == 1
    assert not {"severity", "risk", "confidence", "label"} & values.keys()
    for invalid in ({"affected_tables": "3"}, {"removed_columns": -1}, {"contains_nullability_change": True},
                    {"contains_type_conversion": 2}, {"target": "fake"}, {"schema_version": "wrong"}):
        with pytest.raises(ValidationError):
            FeatureVector.model_validate(values | invalid)
