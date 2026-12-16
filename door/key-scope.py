"""Asks Dify's own permission check what a key may do with every app. Changes nothing and needs only the id of the key.
Run inside dify-api-1: python key-scope.py <key id>. Prints one line "SCOPE <json>"."""
import json
import sys
from uuid import UUID

sys.path.insert(0, "/app/api")
from app_factory import create_app
from sqlalchemy import text

made = create_app()
app = made[1] if isinstance(made, tuple) else made
with app.app_context():
    from constants.personal_access_token import PersonalAccessTokenPolicy as Policy
    from extensions.ext_application_services import application_services
    from extensions.ext_database import db
    from services.personal_access_token_service import PersonalAccessTokenAccessDeniedError

    key = str(UUID(sys.argv[1]))
    row = db.session.execute(text("select account_id from personal_access_tokens where id = :id and revoked_at is null"), {"id": key}).fetchone()
    result = {"known": row is not None, "apps": []}
    for a in db.session.execute(text("select id, name, tenant_id from apps order by name, id")).fetchall() if row else ():
        may = {}
        for what, policy in (("run", Policy.RESOURCE_CALLS), ("change", Policy.WORKSPACE_OPERATIONS)):
            try:
                application_services().personal_access_tokens.authorize(
                    account_id=str(row.account_id), token_id=key, policy=policy, workspace_id=str(a.tenant_id), app_id=str(a.id))
                may[what] = True
            except PersonalAccessTokenAccessDeniedError:  # anything else is a failure of this test, not a "no"
                may[what] = False
        result["apps"].append({"id": str(a.id), "name": a.name, **may})
    print("SCOPE " + json.dumps(result))
