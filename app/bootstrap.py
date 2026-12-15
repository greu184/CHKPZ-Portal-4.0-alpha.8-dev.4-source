import argparse, getpass, re
from sqlalchemy import select, insert
from app.db.runtime import engine_from_env
from app.db.schema import users
from app.auth.security import seed_roles, grant, uid, PH, log
def prompt_password():
    while True:
        try:
            password = getpass.getpass("New administrator password (12-256 characters): ")
            if not 12 <= len(password) <= 256:
                print("Password length must be 12-256 characters. Try again.", flush=True)
                continue
            repeat = getpass.getpass("Repeat password: ")
            if password != repeat:
                print("Passwords do not match. Try again.", flush=True)
                continue
            return password
        except (EOFError, KeyboardInterrupt):
            raise SystemExit("Administrator setup cancelled. Re-run installer to resume.") from None

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--login",default="admin")
    args=parser.parse_args()
    if not re.fullmatch(r"[a-z0-9_.-]{3,64}",args.login): raise SystemExit("Invalid login")
    engine=engine_from_env()
    with engine.begin() as conn:
        seed_roles(conn)
        if conn.scalar(select(users.c.id).limit(1)):
            print("Already initialized; users unchanged."); return
        password=prompt_password()
        user_id=uid()
        conn.execute(insert(users).values(id=user_id,login=args.login,display_name="Administrator",password_hash=PH.hash(password),status="active",mfa_required=False,auth_provider="local"))
        grant(conn,user_id,"admin"); log(conn,None,"bootstrap",user_id)
    print("Administrator created.")
if __name__=="__main__": main()
