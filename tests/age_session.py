"""Live fixture helper. Only valid for the supervisor's one-owner scratch store."""
from pathlib import Path
import os
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from api.auth import Accounts
from api.store import require,sql

def main():
    env=os.environ
    require(env.get("DAYBOOK_LIVE_AUTHORIZED")=="isolated-synthetic" and env["APP_ENV"] in ("dev","qa"))
    claim=Path(env["DAYBOOK_CASE_CLAIM"]).resolve(strict=True)
    require(claim.name=="claim" and claim.read_text()=="claimed")
    require(claim.parent.parent==Path(env["RUN"]).resolve() and claim.parent/"state"==Path(env["DATA_ROOT"]))
    a=Accounts(env["DATA_ROOT"],env["APP_ENV"])
    with a.identity() as c:
        require(sql(c,"SELECT id FROM users").scalar_one()==env["DAYBOOK_OWNER"])
        require(sql(c,"UPDATE sessions SET seen=0 WHERE owner=:o",o=env["DAYBOOK_OWNER"]).rowcount==1)

if __name__=="__main__":main()
