"""Only the three canonical routes are exposed on the project network."""
import asyncio
import os
import sqlite3
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from app.domain.canonical import ContractError
from app.ingest.spool import Spool, Refusal
from app.ingest.validation import decode, envelope, event_id, wire_sizes
from app.ingest.ipc import serve


def error(code):
    return dict(code=code,message=code,request_id=str(uuid.uuid4()))


def failure(status, code):
    return JSONResponse(error(code), status, headers={"Retry-After":"1"} if status in (429,503) else {})


async def body(request, limit, code, with_raw=False):
    if request.headers.get("content-type","").split(";")[0].strip().lower() != "application/json":
        raise Refusal(400,"invalid_envelope")
    if request.headers.get("content-encoding","identity") != "identity":
        raise Refusal(400,"invalid_envelope")
    try:
        if int(request.headers.get("content-length","0")) > limit:
            raise Refusal(413,code)
    except ValueError:
        raise Refusal(400,"invalid_envelope") from None
    data = bytearray()
    try:
        async with asyncio.timeout(10):
            async for chunk in request.stream():
                if len(data)+len(chunk)>limit:
                    raise Refusal(413,code)
                data.extend(chunk)
    except TimeoutError:
        raise Refusal(400,"invalid_envelope") from None
    try:
        obj=decode(bytes(data))
        return (obj,bytes(data)) if with_raw else obj
    except ContractError as exc:
        raise Refusal(400,exc.code) from None


def create_app(spool, ipc=False):
    @asynccontextmanager
    async def lifespan(_):
        servers=[]
        if ipc:
            def admin(data):
                op=data["op"]
                if op=="diagnostics":
                    return spool.diagnostics()
                if op=="config":
                    spool.configure(data["source"],data["config"],data["expected"])
                    return {"revision":data["config"]["revision"]}
                if op=="get_config":
                    with spool.lock:
                        return spool.configs().get(data["source"])
                raise Refusal(403,"source_disabled")
            def worker(data):
                if data["op"]=="status":
                    with spool.lock:
                        spool.worker_status={"state":"ok" if data.get("ok") is True else "dependency_unavailable","last_seen":int(spool.clock())}
                    return {}
                if data["op"]=="lease":
                    return spool.lease()
                if data["op"]=="ack":
                    spool.ack(data["source"],data["event"],data["lease"],data["conflict"])
                    return {}
                raise Refusal(403,"source_disabled")
            servers=[serve("/ipc-admin/receiver.sock",admin),serve("/ipc-worker/receiver.sock",worker)]
        async def cleanup():
            while True:
                await asyncio.sleep(30)
                try:
                    await asyncio.to_thread(spool.cleanup)
                except Refusal:
                    pass
        task=asyncio.create_task(cleanup())
        try:
            yield
        finally:
            task.cancel()
            for server in servers:
                server.shutdown()
                server.server_close()
    app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None,lifespan=lifespan)
    @app.exception_handler(Refusal)
    async def refused(_,exc):
        return failure(exc.status,exc.code)
    @app.exception_handler(sqlite3.Error)
    async def storage_error(_,exc):
        return failure(503,"spool_unavailable")
    def auth(request):
        value=request.headers.get("authorization","")
        if not value.startswith("Bearer "):
            raise Refusal(401,"token_invalid")
        return spool.authenticate(value[7:])
    def accept(source,config,event):
        try:
            return spool.accept(source,config,event)
        except ContractError as exc:
            return 422,error(exc.code)
        except Refusal as exc:
            return exc.status,error(exc.code)
        except (ValueError, KeyError, TypeError):
            return 422,error("schema_violation")
    @app.post("/ingest/v1/events")
    async def single(request:Request):
        source,config=auth(request)
        obj=await body(request,65536,"event_too_large")
        if not spool.consume(source,1):
            return failure(429,"rate_limited")
        status,data=await asyncio.to_thread(accept,source,config,obj)
        return JSONResponse(data,status,headers={"Retry-After":"1"} if status in (429,503) else {})
    @app.post("/ingest/v1/events/batch")
    async def batch(request:Request):
        source,config=auth(request)
        obj,raw=await body(request,1048576,"batch_too_large",with_raw=True)
        try:
            events=envelope(obj)
        except ContractError as exc:
            return failure(413 if exc.code=="batch_too_many_items" else 400,exc.code)
        sizes=wire_sizes(raw)
        allowed=spool.consume(source,len(events))
        results=[]
        for index,event in enumerate(events):
            if index>=allowed:
                status,data=429,error("rate_limited")
            elif sizes[index]>65536:
                status,data=413,error("event_too_large")
            else:
                status,data=await asyncio.to_thread(accept,source,config,event)
            results.append(dict(index=index,event_id=event["event_id"],status=status,**({"receipt":data} if status in (200,202) else {"error":data})))
        return {"results":results}
    @app.get("/ingest/v1/receipts/{eid}")
    async def receipt(eid:str,request:Request):
        source,_=auth(request)
        try:
            eid=event_id(eid)
        except ValueError:
            raise Refusal(404,"receipt_not_found") from None
        return spool.get(source,eid)
    return app


def factory():
    return create_app(Spool(os.getenv("CHKPZ_SPOOL","/spool/events.sqlite")),ipc=True)
