from hashlib import sha256

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..ingestion.inventory import SourceFile
from ..ingestion.storage import build_record
from ..ingestion.validation import reject
from ..intelligence.extract import InputFile, VERSION, extract_schema
from ..models import Repository, SchemaSnapshot, User

BASE = """CREATE TABLE studios (id integer PRIMARY KEY, label text NOT NULL);
CREATE TABLE bookings (id integer PRIMARY KEY, studio_id integer NOT NULL, duration_minutes integer,
    CONSTRAINT studio_booking_fk FOREIGN KEY (studio_id) REFERENCES studios(id));
"""
DEMO = (
    ("Baseline", BASE),
    ("Add a booking note", BASE.replace("duration_minutes integer,", "duration_minutes integer, notes text,")),
    ("Remove booked duration", BASE.replace(" duration_minutes integer,", "")),
    ("Change booking dependency", BASE.replace("REFERENCES studios(id)", "REFERENCES studios(id) ON DELETE CASCADE")),
    ("Widen duration type", BASE.replace("duration_minutes integer", "duration_minutes bigint")),
)


def demo_project(engine, owner):
    with Session(engine) as db, db.begin():
        if db.scalar(select(User.id).where(User.id == owner).with_for_update()) is None:
            reject("session_required", "Sign in to continue.", 401)
        repository = db.scalar(select(Repository).where(Repository.user_id == owner, Repository.source == "demo"))
        if repository is None:
            payloads = [script.encode() for _, script in DEMO]
            repository = Repository(user_id=owner, name="Studio bookings · Demo", source="demo", file_count=len(DEMO),
                                    total_bytes=sum(map(len, payloads)))
            db.add(repository)
            db.flush()
            for index, ((label, _), payload) in enumerate(zip(DEMO, payloads, strict=True)):
                path = f"{index:02d}-{label.lower().replace(' ', '-')}.sql"
                row = build_record(SourceFile(path, "sql", payload))
                row.repository_id = repository.id
                db.add(row)
                db.flush()
                schema = extract_schema([InputFile(row.id, path, "sql", payload)])
                db.add(SchemaSnapshot(repository_id=repository.id, label=label, engine_version=VERSION,
                                      fingerprint=sha256(f"demo-v1:{row.id}".encode()).hexdigest(),
                                      table_count=len(schema.tables), diagnostic_count=len(schema.diagnostics),
                                      document=schema.model_dump(mode="json")))
            db.flush()
        labels = dict(db.execute(select(SchemaSnapshot.label, SchemaSnapshot.id)
                                 .where(SchemaSnapshot.repository_id == repository.id)).all())
        return {"repository_id": repository.id, "baseline": labels[DEMO[0][0]],
                "scenarios": [{"label": label, "snapshot_id": labels[label]} for label, _ in DEMO[1:]]}
