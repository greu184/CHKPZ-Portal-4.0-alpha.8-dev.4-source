import os, socket, http.client, json
class AgentError(Exception):
    def __init__(self,status,code): self.status=status; self.code=code
class UnixConnection(http.client.HTTPConnection):
    def connect(self):
        self.sock=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM); self.sock.settimeout(self.timeout); self.sock.connect(self.host)
def call(path,method="GET",data=None):
    conn=UnixConnection(os.getenv("CHKPZ_AGENT_SOCKET","/run/chkpz/ipc/agent.sock"),timeout=4)
    try:
        conn.request(method,path,body=json.dumps(data) if data is not None else None,headers={"Content-Type":"application/json"})
        response=conn.getresponse(); raw=response.read(1048577)
        if len(raw)>1048576: raise ValueError()
        obj=json.loads(raw)
        if not isinstance(obj,dict): raise ValueError()
        if response.status not in (200,202): raise AgentError(response.status,obj.get("code","dependency_unavailable"))
        return obj
    except (OSError,ValueError,http.client.HTTPException): raise AgentError(503,"dependency_unavailable") from None
    finally: conn.close()
