"""Optional browser smoke test (Playwright + Chromium installed on test machine)."""
import os,sys,tempfile,subprocess,time,socket
from pathlib import Path
from urllib.request import urlopen
from playwright.sync_api import sync_playwright
from sqlalchemy import insert
with tempfile.TemporaryDirectory() as td:
    os.environ.update(CHKPZ_DB_MODE="sqlite",CHKPZ_ENV="development",CHKPZ_SQLITE_PATH=str(Path(td)/"browser.sqlite"))
    subprocess.run([sys.executable,"-m","alembic","upgrade","head"],check=True)
    from app.db.runtime import engine_from_env
    from app.db.schema import users
    from app.auth.security import seed_roles,grant,uid,PH
    with engine_from_env().begin() as conn:
        seed_roles(conn); u=uid()
        conn.execute(insert(users).values(id=u,login="admin",display_name="Test admin",password_hash=PH.hash("local-browser-test-123"),status="active",mfa_required=False,auth_provider="local"))
        grant(conn,u,"admin")
    with socket.socket() as s:s.bind(("127.0.0.1",0)); port=s.getsockname()[1]
    base=f"http://127.0.0.1:{port}"
    proc=subprocess.Popen([sys.executable,"-m","uvicorn","app.main:app","--host","127.0.0.1","--port",str(port)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            try:
                with urlopen(base+"/ready",timeout=.2):break
            except Exception:time.sleep(.1)
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.getenv("CHROMIUM","/usr/bin/chromium"),args=["--no-sandbox"])
            page=browser.new_page(viewport={"width":1440,"height":900})
            external=[]; errors=[]
            def route(r):
                if r.request.url.startswith(base+"/"):r.continue_()
                else:external.append(r.request.url);r.abort()
            page.route("**/*",route);page.on("pageerror",lambda e:errors.append(str(e)))
            page.goto(base);page.locator('[name=login]').fill("admin");page.locator('[name=password]').fill("local-browser-test-123")
            page.get_by_role("button",name="Войти").click();page.locator(".hero").wait_for()
            page.screenshot(path="build/browser-home-light.png")
            page.locator("#theme").click();page.wait_for_timeout(250);page.screenshot(path="build/browser-home-dark.png")
            page.locator('#nav [data-page=projects]').click();page.get_by_role("button",name="Добавить проект").click()
            page.locator('[name=slug]').fill("test-project");page.locator('[name=name]').fill("Тестовый проект");page.get_by_role("button",name="Подтвердить").click();page.locator("td").filter(has_text="Тестовый проект").wait_for(timeout=7000)
            page.reload();page.locator(".hero").wait_for()
            page.locator('#nav [data-page=projects]').click();page.locator("td").filter(has_text="Тестовый проект").wait_for(timeout=7000)
            page.locator('#nav [data-page=people]').click();page.locator("td").filter(has_text="Test admin").wait_for(timeout=7000)
            page.locator('#nav [data-page=journal]').click();page.get_by_text("project.register",exact=True).wait_for()
            page.goto(base+"/docs");page.locator(".swagger-ui .info").wait_for()
            assert not external,external
            assert not errors,errors
            page.screenshot(path="build/browser-swagger.png");browser.close()
        print("Browser smoke: PASS; no external network requests; light/dark, login, create project, reload, journal, Swagger")
    finally:
        proc.terminate();proc.wait(timeout=10)
