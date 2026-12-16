"""First setup in Dify, through Dify's own services (the same calls its API makes). Run inside the container dify-api-1:
   python install.py knowledge <folder> [name]  -> creates the knowledge (FX 指示書 if left out) with every .md of the folder, prints its id
   python install.py app <file.yml>       -> imports the workflow (as a draft), prints its id
   python install.py publish <app name>   -> turns its login-free web page off, then publishes the draft inside Dify
   python install.py label <app name> <new name> <tag> [tag...]  -> renames it and adds tags that say who uses it
It refuses when something with that name is there, so nothing that was edited in Dify is ever overwritten."""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, "/app/api")
from app_factory import create_app
from sqlalchemy import text

made = create_app()
app = made[1] if isinstance(made, tuple) else made
NAME = "FX 指示書"
SETTINGS = {"indexing_technique": "economy", "doc_form": "text_model", "doc_language": "Japanese", "process_rule": {
    "mode": "custom", "rules": {"pre_processing_rules": [{"id": "remove_extra_spaces", "enabled": False},
                                                         {"id": "remove_urls_emails", "enabled": False}],
                                "segmentation": {"separator": "===", "max_tokens": 4000, "chunk_overlap": 0}}}}
with app.app_context():
    from extensions.ext_application_services import application_services
    from extensions.ext_database import db
    from machinery.context import RequestContext
    rows = db.session.execute(text("SELECT account_id, tenant_id FROM tenant_account_joins WHERE role='owner'")).fetchall()
    if len(rows) != 1:
        sys.exit("FAILED: exactly one owner is expected.")
    context = RequestContext("fx-dify-install", None, str(rows[0][0]), str(rows[0][1]))
    count = lambda table, name: db.session.execute(text(f"SELECT count(*) FROM {table} WHERE name=:n"), {"n": name}).scalar()
    if sys.argv[1] == "knowledge":
        NAME = sys.argv[3] if len(sys.argv) > 3 else NAME
        if count("datasets", NAME):
            sys.exit(f"FAILED: {NAME} is already there.")
        files = sorted(Path(sys.argv[2]).glob("*.md"))
        if not files or not all(f.read_text(encoding="utf-8").strip() for f in files):
            sys.exit("FAILED: no .md file in the folder, or an empty one. Nothing was created.")
        from controllers.service_api.dataset.dataset import DatasetCreatePayload
        values = DatasetCreatePayload.model_validate({"name": NAME, "description": "ワークフローが毎回ここを読む。最初と最後の【】の行は消さない。",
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
    elif sys.argv[1] in ("publish", "label"):
        from models.account import Account
        from models.model import App, AppMode
        from services.workflow_service import WorkflowService
        found = db.session.query(App).filter_by(tenant_id=context.active_workspace_id, name=sys.argv[2]).all()
        if len(found) != 1:
            sys.exit(f"FAILED: {len(found)} apps have this name.")
        app_id, was_on = str(found[0].id), found[0].enable_site
        if sys.argv[1] == "label":
            from services.tag_application_service import CreateTagInput, TagBindingInput, TagKind
            new, wanted, tags = sys.argv[3], sys.argv[4:], application_services().tags
            if not wanted or (new != sys.argv[2] and count("apps", new)):
                sys.exit("FAILED: no tag given, or the new name is already used.")
            if new != sys.argv[2]:
                application_services().apps.console.rename(context, app_id, new)
            known = {t.name: str(t.id) for t in tags.list_tags(context, TagKind.APP)}
            ids = [known.get(name) or str(tags.create_tag(context, CreateTagInput(name=name, type=TagKind.APP)).id) for name in wanted]
            tags.create_bindings(context, TagBindingInput(tag_ids=tuple(ids), target_id=app_id, type=TagKind.APP))
            db.session.commit()
            print("labelled", new, sorted(t.name for t in tags.list_tags_by_target(context, app_id, TagKind.APP)))
            sys.exit(0)
        if found[0].mode != AppMode.WORKFLOW or not WorkflowService.get_draft_workflow(found[0], session=db.session):
            sys.exit("FAILED: this app is not a workflow with a draft. Nothing was changed.")
        application_services().apps.console.set_site_enabled(context, app_id, False)
        db.session.commit()
        db.session.expire_all()
        target, owner = db.session.get(App, app_id), db.session.get(Account, context.account_id)
        if target.enable_site:
            sys.exit("FAILED: the web page is still on, nothing was published.")
        owner.set_tenant_id_with_session(context.active_workspace_id, session=db.session)
        try:
            workflow = WorkflowService().publish_workflow(session=db.session, app_model=target, account=owner)
            target.workflow_id = workflow.id
            db.session.commit()
        except Exception:
            db.session.rollback()
            if was_on:  # nothing was published, so the page goes back to how it was
                application_services().apps.console.set_site_enabled(context, app_id, True)
                db.session.commit()
            raise
        print("published", sys.argv[2], "version", workflow.version, "web page on:", target.enable_site)
    else:
        content = Path(sys.argv[2]).read_text(encoding="utf-8")
        app_name = json.loads(content)["app"]["name"]  # the files of build.py are JSON
        if count("apps", app_name):
            sys.exit(f"FAILED: {app_name} is already there.")
        from controllers.console.app.app_import import AppImportPayload
        result = application_services().apps.console.import_app(context, AppImportPayload(
            mode="yaml-content", yaml_content=content))
        db.session.commit()
        print("import", result.status, result.error or "", "APP", result.app_id)
        if str(getattr(result.status, "value", result.status)) not in ("completed", "completed-with-warnings"):
            sys.exit("FAILED: the workflow was not imported.")
