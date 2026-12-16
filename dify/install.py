"""First setup in Dify, through Dify's own services (the same calls its API makes). Run inside the container dify-api-1:
   python install.py knowledge <folder>   -> creates the knowledge "FX 指示書" with every .md of the folder, prints its id
   python install.py app <make-plan.yml>  -> imports the workflow (as a draft), prints its id
It refuses when something with that name is there, so nothing that was edited in Dify is ever overwritten."""
import sys
import time
from pathlib import Path

sys.path.insert(0, "/app/api")
from app_factory import create_app
from sqlalchemy import text

made = create_app()
app = made[1] if isinstance(made, tuple) else made
NAME, APP = "FX 指示書", "FX 方針づくり"
SETTINGS = {"indexing_technique": "economy", "doc_form": "text_model", "doc_language": "Japanese", "process_rule": {
    "mode": "custom", "rules": {"pre_processing_rules": [{"id": "remove_extra_spaces", "enabled": False},
                                                         {"id": "remove_urls_emails", "enabled": False}],
                                "segmentation": {"separator": "===", "max_tokens": 4000, "chunk_overlap": 0}}}}
with app.app_context():
    from extensions.ext_application_services import application_services
    from extensions.ext_database import db
    from machinery.context import RequestContext
    rows = db.session.execute(text("SELECT account_id, tenant_id FROM tenant_account_joins WHERE role='owner'")).fetchall()
    assert len(rows) == 1, "one owner expected"
    context = RequestContext("fx-dify-install", None, str(rows[0][0]), str(rows[0][1]))
    count = lambda table, name: db.session.execute(text(f"SELECT count(*) FROM {table} WHERE name=:n"), {"n": name}).scalar()
    if sys.argv[1] == "knowledge":
        assert not count("datasets", NAME), "already there"
        files = sorted(Path(sys.argv[2]).glob("*.md"))
        if not files or not all(f.read_text(encoding="utf-8").strip() for f in files):
            sys.exit("FAILED: no .md file in the folder, or an empty one. Nothing was created.")
        from controllers.service_api.dataset.dataset import DatasetCreatePayload
        values = DatasetCreatePayload.model_validate({"name": NAME, "description": "方針の作り方と売買の手法。ワークフローが毎回ここを読む。",
                                                      "indexing_technique": "economy"}).model_dump()
        values["permission"] = str(values["permission"]) if values.get("permission") else None
        made = application_services().knowledge.datasets.create_dataset_with_requested_permission(context, values=values)
        dataset = str(made["id"] if isinstance(made, dict) else made.id)
        db.session.commit()
        for file in files:
            application_services().knowledge.documents.create_by_text(context, dataset_id=dataset, name=file.name,
                                                                      text=file.read_text(encoding="utf-8").strip(), settings=SETTINGS)
        for _ in range(60):
            time.sleep(2)
            db.session.rollback()
            states = db.session.execute(text("SELECT name, indexing_status, error FROM documents WHERE dataset_id=:d"), {"d": dataset}).fetchall()
            if len(states) == len(files) and all(s[1] in ("completed", "error") for s in states):
                break
        print("documents", [tuple(s) for s in states])
        parts = db.session.execute(text("SELECT content FROM document_segments WHERE dataset_id=:d"), {"d": dataset}).scalars().all()
        whole = {f.read_text(encoding="utf-8").strip() for f in files}
        print("pieces", len(parts))
        if len(states) != len(files) or any(s[1] != "completed" for s in states) or len(parts) != len(files) \
                or {p.strip() for p in parts} != whole:
            sys.exit(f"FAILED: knowledge {dataset} is not usable. Delete {NAME} in Dify, then run this again.")
        print("KNOWLEDGE", dataset)
    else:
        assert not count("apps", APP), "already there"
        from controllers.console.app.app_import import AppImportPayload
        result = application_services().apps.console.import_app(context, AppImportPayload(
            mode="yaml-content", yaml_content=Path(sys.argv[2]).read_text(encoding="utf-8")))
        db.session.commit()
        print("import", result.status, result.error or "", "APP", result.app_id)
        if str(getattr(result.status, "value", result.status)) not in ("completed", "completed-with-warnings"):
            sys.exit("FAILED: the workflow was not imported.")
