#!/usr/bin/env python3
"""Send synthetic event to approved test receiver only; never logs source tokens."""
import argparse
import datetime
import getpass
import json
import urllib.request
import urllib.error
import uuid

p=argparse.ArgumentParser()
p.add_argument("base_url",help="Test receiver URL, e.g. http://chkpz-receiver:8080")
p.add_argument("--count",type=int,default=1,choices=range(1,101),metavar="1..100")
p.add_argument("--code",default="test.event")
p.add_argument("--event-id",help="Reuse only for intentional replay; single event")
a=p.parse_args()
if a.event_id and a.count!=1:
    p.error("--event-id requires count=1")
token=getpass.getpass("Source token: ")
events=[dict(event_id=a.event_id or str(uuid.uuid4()),occurred_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
             code=a.code,kind="event",severity="INFO",message="0A-2 synthetic test") for _ in range(a.count)]
path="/ingest/v1/events" if a.count==1 else "/ingest/v1/events/batch"
data=events[0] if a.count==1 else {"events":events}
request=urllib.request.Request(a.base_url.rstrip("/")+path,data=json.dumps(data).encode(),
                               headers={"Authorization":"Bearer "+token,"Content-Type":"application/json"})
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None
try:
    with urllib.request.build_opener(NoRedirect).open(request,timeout=20) as r:
        print(r.status,r.read(1048576).decode())
except urllib.error.HTTPError as e:
    print(e.code,e.read(1048576).decode())
    raise SystemExit(1)
