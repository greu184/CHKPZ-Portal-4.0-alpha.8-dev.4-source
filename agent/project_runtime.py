"""Host-owned persistent project queue. Docker is accessed only by the agent."""
import hashlib,json,os,re,sqlite3,subprocess,time,uuid,zipfile,tarfile,shutil,threading
from pathlib import Path

ROOT=Path('/var/lib/chkpz-agent/projects')


def command(args,cwd,log,timeout=1800):
    with log.open('ab') as out:
        proc=subprocess.Popen(args,cwd=cwd,stdout=out,stderr=subprocess.STDOUT,shell=False,start_new_session=True,
            env={'PATH':'/usr/bin:/bin','HOME':'/root','DOCKER_HOST':'unix:///var/run/docker.sock'})
        try:
            deadline=time.monotonic()+timeout
            while proc.poll() is None:
                if time.monotonic()>deadline or os.fstat(out.fileno()).st_size>32*1024**2:raise RuntimeError('command_timeout_or_log_limit')
                time.sleep(.2)
            if proc.returncode: raise RuntimeError('command_failed:'+str(proc.returncode))
        finally:
            if proc.poll() is None:
                import signal
                os.killpg(proc.pid,signal.SIGKILL);proc.wait()


def extract(archive,dest):
    dest.mkdir(mode=0o700)
    if zipfile.is_zipfile(archive):
        with zipfile.ZipFile(archive) as z:
            entries=[]
            for i in z.infolist():
                if (i.external_attr>>16)&0o170000 not in (0,0o100000,0o040000):raise ValueError('links_or_device')
                entries.append((i.filename,i.file_size,i.is_dir(),lambda i=i:z.open(i)))
            unpack(entries,dest)
    else:
        with tarfile.open(archive,'r:gz') as t:
            entries=[]
            for i in t:
                if not(i.isfile() or i.isdir()):raise ValueError('links_or_device')
                entries.append((i.name,i.size,i.isdir(),lambda i=i:t.extractfile(i)))
            unpack(entries,dest)
    children=list(dest.iterdir())
    return children[0] if len(children)==1 and children[0].is_dir() else dest


def unpack(entries,dest):
    if len(entries)>10000 or sum(x[1] for x in entries)>2*1024**3:raise ValueError('expanded_limit')
    seen=set()
    for name,size,directory,open_file in entries:
        parts=name.rstrip('/').split('/')
        if any(x in ('','..','.') for x in parts) or name.startswith('/') or '\\' in name or ':' in name or len(parts)>16:raise ValueError('unsafe_path')
        if any(x.lower() in ('.git','.ssh') for x in parts):raise ValueError('forbidden_path')
        if name.casefold() in seen:raise ValueError('duplicate_path')
        seen.add(name.casefold());p=dest.joinpath(*parts)
        if directory:p.mkdir(parents=True,exist_ok=True);continue
        p.parent.mkdir(parents=True,exist_ok=True)
        with open_file() as src,p.open('xb') as out:
            remaining=size
            while remaining:
                data=src.read(min(1024*1024,remaining))
                if not data:raise ValueError('truncated_archive')
                out.write(data);remaining-=len(data)


class Runtime:
    def __init__(self,root=ROOT):
        self.root=Path(root);self.root.mkdir(mode=0o700,parents=True,exist_ok=True)
        self._local=threading.local()
        self.db.executescript('PRAGMA journal_mode=WAL; PRAGMA synchronous=FULL; CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,project TEXT,body TEXT,state TEXT,error TEXT); CREATE TABLE IF NOT EXISTS active(project TEXT PRIMARY KEY,job TEXT);')
        with self.db:self.db.execute("UPDATE jobs SET state='interrupted',error='agent_restart_requires_review' WHERE state='executing'")
    @property
    def db(self):
        if not hasattr(self._local,'connection'):
            self._local.connection=sqlite3.connect(self.root/'queue.sqlite',timeout=10)
            self._local.connection.row_factory=sqlite3.Row
        return self._local.connection
    def submit(self,body):
        project=str(uuid.UUID(body['project']));ident=str(uuid.UUID(body['id']))
        if body['action'] not in ('deploy','start','stop','restart','rollback'):raise ValueError('action')
        if body['action']=='rollback' and not body.get('schema_compatible_confirmed'):raise ValueError('schema_compatibility_confirmation_required')
        if not 1024<=body['port']<=65535 or not 1<=body['container_port']<=65535:raise ValueError('port')
        if not re.fullmatch('[a-zA-Z0-9_./-]{1,128}',body['dockerfile']) or body['dockerfile'].startswith('/') or '..' in body['dockerfile'].split('/'):raise ValueError('dockerfile')
        encoded=json.dumps(body,sort_keys=True)
        with self.db:
            old=self.db.execute('SELECT body FROM jobs WHERE id=?',(ident,)).fetchone()
            if old and old[0]!=encoded:raise ValueError('idempotency_conflict')
            self.db.execute('INSERT OR IGNORE INTO jobs VALUES(?,?,?, ?,NULL)',(ident,project,encoded,'queued'))
        return self.status(ident)
    def status(self,ident):
        row=self.db.execute('SELECT id,project,state,error FROM jobs WHERE id=?',(ident,)).fetchone()
        if not row:raise KeyError('unknown_operation')
        result=dict(row)
        logfile=self.root/row['project']/ident/'operation.log'
        if logfile.is_file():
            from agent.docker import redact
            with logfile.open('rb') as f:
                f.seek(max(0,logfile.stat().st_size-16000));result['log_tail']=redact(f.read().decode('utf-8','replace'))
        active=self.db.execute('SELECT job FROM active WHERE project=?',(row['project'],)).fetchone()
        if active:
            config=self.root/row['project']/active[0]/'compose.json'
            if config.is_file():
                try:
                    response=subprocess.run(['/usr/bin/docker','compose','-p','chkpz-'+row['project'],'-f',str(config),'ps','--format','json'],capture_output=True,text=True,timeout=2,check=True)
                    result['observed_services']=response.stdout[:16000]
                    result['active_release']=active[0]
                except Exception:result['observed_services']=None
        return result
    def work(self):
        row=self.db.execute("SELECT * FROM jobs WHERE state='queued' ORDER BY rowid LIMIT 1").fetchone()
        if not row:return
        body=json.loads(row['body']);ident=row['id'];project=row['project'];folder=self.root/project/ident;folder.mkdir(parents=True,mode=0o700)
        log=folder/'operation.log'
        with self.db:self.db.execute("UPDATE jobs SET state='executing' WHERE id=?",(ident,))
        try:
            if body['action']=='deploy':
                import shutil
                available=next(int(x.split()[1])*1024 for x in Path('/proc/meminfo').read_text().splitlines() if x.startswith('MemAvailable:'))
                if available<2600*1024**2:raise ValueError('insufficient_available_memory_2600MiB_required')
                if shutil.disk_usage(folder).free<2*1024**3:raise ValueError('insufficient_build_disk_2GiB_required')
                source=Path('/opt/chkpz-portal/quarantine')/(body['archive']+'.archive')
                if not re.fullmatch('[a-zA-Z0-9-]{1,64}',body['archive']) or source.is_symlink():raise ValueError('archive')
                context=extract(source,folder/'source')
                if any(context.glob('.env*')):raise ValueError('env_import_required_remove_plaintext_env')
                candidates=[context/x for x in ('compose.yaml','compose.yml','docker-compose.yaml','docker-compose.yml') if (context/x).is_file()]
                if len(candidates)>1:raise ValueError('multiple_compose_files_choose_one')
                if candidates:
                    from agent.project_compose import load,runtime
                    data=load(candidates[0]);images={}
                    for service,definition in data['services'].items():
                        build=definition.get('build')
                        if build:
                            options={'context':build} if isinstance(build,str) else build
                            location=context/options.get('context','.')
                            tag='chkpz-project-'+project+'-'+service+':'+ident
                            args=['/usr/bin/docker','build','--memory','1700m','--cpu-period','100000','--cpu-quota','200000','-f',str(location/options.get('dockerfile','Dockerfile')),'-t',tag]
                            if options.get('target'):args+=['--target',options['target']]
                            command(args+[str(location)],folder,log)
                        else:
                            tag=definition.get('image')
                            if not tag:raise ValueError('image_or_build_required:'+service)
                            command(['/usr/bin/docker','pull',tag],folder,log)
                        probe=subprocess.run(['/usr/bin/docker','image','inspect','--format','{{.Id}}',tag],capture_output=True,text=True,check=True,timeout=10)
                        image=probe.stdout.strip()
                        if not re.fullmatch('sha256:[a-f0-9]{64}',image):raise ValueError('invalid_image_digest')
                        images[service]=image
                    compose=runtime(data,images,body.get('portal_port',8501))
                    (folder/'compose.json').write_text(json.dumps(compose))
                    command(['/usr/bin/docker','compose','-p','chkpz-'+project,'-f',str(folder/'compose.json'),'up','-d','--wait','--wait-timeout','90'],folder,log,120)
                    with self.db:
                        self.db.execute('INSERT INTO active VALUES(?,?) ON CONFLICT(project) DO UPDATE SET job=excluded.job',(project,ident))
                        self.db.execute("UPDATE jobs SET state='succeeded' WHERE id=?",(ident,))
                    return
                dockerfile=context/body['dockerfile']
                if not dockerfile.is_file() or dockerfile.is_symlink():raise ValueError('dockerfile_missing')
                tag='chkpz-project-'+project+':'+ident
                command(['/usr/bin/docker','build','--memory','1700m','--cpu-period','100000','--cpu-quota','200000','-f',str(dockerfile),'-t',tag,str(context)],folder,log)
                result=subprocess.run(['/usr/bin/docker','image','inspect','--format','{{.Id}}',tag],capture_output=True,text=True,check=True,timeout=10)
                digest=result.stdout.strip()
                if not re.fullmatch('sha256:[a-f0-9]{64}',digest):raise ValueError('invalid_image_digest')
                compose={'services':{'app':{'image':digest,'ports':[str(body['port'])+':'+str(body['container_port'])],'restart':'unless-stopped','mem_limit':'512m','cpus':1,'cap_drop':['ALL'],'security_opt':['no-new-privileges:true']}}}
                (folder/'compose.json').write_text(json.dumps(compose))
                command(['/usr/bin/docker','compose','-p','chkpz-'+project,'-f',str(folder/'compose.json'),'up','-d','--wait','--wait-timeout','90'],folder,log,120)
                with self.db:self.db.execute('INSERT INTO active VALUES(?,?) ON CONFLICT(project) DO UPDATE SET job=excluded.job',(project,ident))
            else:
                active=self.db.execute('SELECT job FROM active WHERE project=?',(project,)).fetchone()
                if body['action']=='rollback':
                    release=str(uuid.UUID(body['release']))
                    prior=self.db.execute("SELECT id FROM jobs WHERE id=? AND project=? AND state='succeeded'",(release,project)).fetchone()
                    if not prior:raise ValueError('rollback_release_not_found')
                    config=self.root/project/release/'compose.json'
                    if not config.is_file():raise ValueError('rollback_configuration_missing')
                    command(['/usr/bin/docker','compose','-p','chkpz-'+project,'-f',str(config),'up','-d','--wait','--wait-timeout','90'],folder,log,120)
                    with self.db:
                        self.db.execute('INSERT INTO active VALUES(?,?) ON CONFLICT(project) DO UPDATE SET job=excluded.job',(project,release))
                        self.db.execute("UPDATE jobs SET state='succeeded' WHERE id=?",(ident,))
                    return
                if not active:raise ValueError('not_deployed')
                config=self.root/project/active[0]/'compose.json'
                command(['/usr/bin/docker','compose','-p','chkpz-'+project,'-f',str(config),body['action']],folder,log,120)
            with self.db:self.db.execute("UPDATE jobs SET state='succeeded' WHERE id=?",(ident,))
        except Exception as exc:
            with self.db:self.db.execute("UPDATE jobs SET state='failed',error=? WHERE id=?",(str(exc)[:160],ident))
