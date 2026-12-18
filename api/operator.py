"""Local TTY operator. Service container never bootstraps accounts implicitly."""
import argparse
import getpass
import os
import sys
from .auth import Accounts, audit, normal, password_hash, revoke
from .store import Problem, one, require, sql
from .recovery import Maintenance

def prompt():
    value=getpass.getpass("New password (14–128 characters): ")
    require(value==getpass.getpass("Confirm password: "),422,"Passwords differ")
    return value

def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser()
    parser.add_argument("command", choices=["init","bootstrap","reset","backup","scheduled-backup","restore","cold","recover","upgrade","verify"])
    parser.add_argument("--login")
    parser.add_argument("--backup-id")
    a=parser.parse_args()
    env=os.environ["APP_ENV"]
    root=os.environ["DATA_ROOT"]
    service=Accounts(root,env)
    if a.command=="init":
        service.init()
        return
    if a.command=="verify":
        with service.lock():
            service.verify()
        return
    if a.command=="scheduled-backup":
        require(not a.login and not a.backup_id and not os.getenv("RECOVERY_IDENTITY_FILE"))
        m=Maintenance(root,env,os.environ["ARCHIVE_ROOT"],os.environ["CATALOG_ROOT"],
            os.environ["BACKUP_RECIPIENTS_FILE"],os.environ["BACKUP_MAC_SECRET_FILE"])
        m.verify()
        m.backup()
        print("Full backup completed")
        return
    require(sys.stdin.isatty() and sys.stderr.isatty(),403,"Interactive terminal required")
    require(input("Confirm environment by typing "+env+": ")==env)
    if a.command=="bootstrap":
        service.provision(normal(a.login or ""),prompt(),"admin")
        print("Administrator created")
        return
    m=Maintenance(root,env,os.environ["ARCHIVE_ROOT"],os.environ["CATALOG_ROOT"],
        os.environ["BACKUP_RECIPIENTS_FILE"],os.environ["BACKUP_MAC_SECRET_FILE"],
        os.getenv("RECOVERY_IDENTITY_FILE"))
    if a.command=="cold":
        require(a.login and a.backup_id and input("Type COLD and the backup ID: ")=="COLD "+a.backup_id)
        m.cold(a.backup_id,input("Escrowed installation ID: "),normal(a.login),
               getpass.getpass("Administrator password at backup time: "))
        print("Cold recovery verified. Review accounts before starting any service.")
        return
    if a.command=="recover":
        m.recover()
        return
    owner=expected_store=None
    if a.login:
        with m.identity() as c:
            u=one(c,"SELECT id,store FROM users JOIN registry ON id=owner WHERE login=:l",l=normal(a.login))
            require(u)
            owner,expected_store=u["id"],u["store"]
    if a.command=="backup":
        print("Backup ID",m.backup(owner))
    elif a.command=="reset":
        require(owner)
        replacement=password_hash(prompt())
        print("Rollback backup",m.backup())
        with m.identity() as c:
            sql(c,"UPDATE users SET password=:p WHERE id=:o",p=replacement,o=owner)
            revoke(c,owner)
            audit(c,"operator-reset",owner)
    elif a.command=="restore":
        require(a.backup_id and input("Type target login or FULL: ")==(a.login or "FULL"))
        print("Rollback backup",m.restore(a.backup_id,owner,getpass.getpass("Current owner password: ") if owner else None,expected_store=expected_store))
    else:
        require(owner is None)
        print("Rollback backup",m.upgrade())

if __name__=="__main__":
    try:
        main()
    except Problem as exc:
        sys.exit(exc.message)
    except (KeyError, ValueError, OSError):
        sys.exit("Configuration or recovery check failed. Verify paths and credentials privately.")
