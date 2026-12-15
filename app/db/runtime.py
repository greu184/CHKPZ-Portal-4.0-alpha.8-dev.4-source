import os
from pathlib import Path
from sqlalchemy import create_engine, event
from sqlalchemy.engine import URL
def engine_from_env():
    mode = os.getenv("CHKPZ_DB_MODE","sqlite")
    if mode == "sqlite":
        if os.getenv("CHKPZ_ENV","development") != "development":
            raise RuntimeError("SQLite only supported for local development")
        path = Path(os.getenv("CHKPZ_SQLITE_PATH","data/portal.sqlite"))
        path.parent.mkdir(parents=True,exist_ok=True)
        engine = create_engine(URL.create("sqlite",database=str(path)),pool_pre_ping=True,connect_args={"timeout":10})
        @event.listens_for(engine,"connect")
        def setup(conn, _):
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA journal_mode=WAL")
    elif mode == "mariadb":
        password = Path(os.environ["CHKPZ_DB_PASSWORD_FILE"]).read_text().strip()
        engine = create_engine(URL.create("mysql+pymysql",username=os.environ["CHKPZ_DB_USER"],password=password,host=os.environ["CHKPZ_DB_HOST"],port=int(os.getenv("CHKPZ_DB_PORT","3306")),database=os.getenv("CHKPZ_DB_NAME","chkpz_portal"),query={"charset":"utf8mb4"}),pool_pre_ping=True,pool_size=3,max_overflow=2, pool_recycle=300, hide_parameters=True)
    else: raise RuntimeError("Unsupported database mode")
    return engine
