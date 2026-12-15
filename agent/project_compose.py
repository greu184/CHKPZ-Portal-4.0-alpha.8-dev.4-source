"""Translate administrator Compose into a restricted runtime description."""
import copy
import re
from pathlib import PurePosixPath
import yaml

SERVICE_KEYS={'image','build','ports','volumes','command','entrypoint','depends_on','healthcheck','restart','environment','working_dir','user','mem_limit','cpus','expose','labels'}


def relative(value):
    p=PurePosixPath(value)
    if not value or p.is_absolute() or '..' in p.parts or '\\' in value:
        raise ValueError('relative_project_path_required:'+value)
    return value


def load(path):
    if path.stat().st_size>1048576:raise ValueError('compose_size_limit')
    class Loader(yaml.SafeLoader):
        def compose_node(self,parent,index):
            if self.check_event(yaml.AliasEvent):raise ValueError('compose_alias_not_supported')
            return super().compose_node(parent,index)
        def construct_mapping(self,node,deep=False):
            pairs=self.construct_pairs(node,deep=deep);result={}
            for k,v in pairs:
                if k in result:raise ValueError('duplicate_compose_key:'+str(k))
                result[k]=v
            return result
    data=yaml.load(path.read_text(),Loader=Loader)
    if not isinstance(data,dict) or set(data)-{'version','services','volumes','name'}:raise ValueError('unsupported_compose_top_level')
    services=data.get('services')
    if not isinstance(services,dict) or not 1<=len(services)<=8:raise ValueError('compose_services_limit')
    for key,s in services.items():
        if not re.fullmatch('[a-z][a-z0-9_-]{0,40}',key) or not isinstance(s,dict):raise ValueError('invalid_service')
        unsupported=set(s)-SERVICE_KEYS
        if unsupported:raise ValueError('unsupported_service_field:'+key+':'+','.join(sorted(unsupported)))
        if s.get('environment'):raise ValueError('environment_import_required:'+key)
        if s.get('labels'):raise ValueError('service_labels_not_supported:'+key)
        if s.get('user') in ('root','0','0:0'):raise ValueError('explicit_root_user_denied:'+key)
        if not 0<float(s.get('cpus',1))<=2:raise ValueError('service_cpu_limit:'+key)
        memory=str(s.get('mem_limit','512m')).lower()
        match=re.fullmatch(r'([1-9][0-9]*)([kmgt]?)',memory)
        if not match or int(match[1])*({'':1,'k':1024,'m':1024**2,'g':1024**3,'t':1024**4}[match[2]])>1024**3:raise ValueError('service_memory_limit_1GiB:'+key)
        build=s.get('build')
        if build is not None:
            if isinstance(build,str):relative(build)
            elif isinstance(build,dict) and not set(build)-{'context','dockerfile','target','args'}:
                relative(build.get('context','.'));relative(build.get('dockerfile','Dockerfile'))
                if build.get('args'):raise ValueError('build_args_require_explicit_review:'+key)
            else:raise ValueError('unsupported_build:'+key)
        if s.get('image') and not re.fullmatch('[a-zA-Z0-9][a-zA-Z0-9_./:@-]{0,240}',s['image']):raise ValueError('invalid_image:'+key)
        for volume in s.get('volumes',[]):
            if not isinstance(volume,str) or len(volume.split(':')) not in (2,3):raise ValueError('named_volume_required:'+key)
            parts=volume.split(':')
            if not re.fullmatch('[a-z][a-z0-9_-]{0,40}',parts[0]) or not parts[1].startswith('/') or '..' in PurePosixPath(parts[1]).parts:raise ValueError('host_mount_denied:'+key)
            if len(parts)==3 and parts[2] not in ('ro','rw'):raise ValueError('volume_mode_denied')
        for port in s.get('ports',[]):
            if not isinstance(port,str) or not re.fullmatch(r'(?:127\.0\.0\.1:|0\.0\.0\.0:)?[1-9][0-9]{3,4}:[1-9][0-9]{0,4}(?:/tcp|/udp)?',port):raise ValueError('explicit_port_mapping_required:'+key)
            nums=port.split('/')[0].split(':')
            if not 1024<=int(nums[-2])<=65535 or not 1<=int(nums[-1])<=65535:raise ValueError('port_range')
        health=s.get('healthcheck',{})
        if health and (not isinstance(health,dict) or set(health)-{'test','interval','timeout','retries','start_period','disable'}):raise ValueError('invalid_healthcheck:'+key)
    for key,v in data.get('volumes',{}).items():
        if not re.fullmatch('[a-z][a-z0-9_-]{0,40}',key) or v not in (None,{}):raise ValueError('external_or_driver_volume_denied')
    return data


def runtime(data,images,portal_port):
    result={'services':{},'volumes':copy.deepcopy(data.get('volumes',{}))}
    for key,source in data['services'].items():
        s=copy.deepcopy(source);s.pop('build',None);s.pop('labels',None)
        s['image']=images[key]
        for p in s.get('ports',[]):
            if int(p.split('/')[0].split(':')[-2])==portal_port:raise ValueError('portal_port_reserved')
        for v in s.get('volumes',[]):result['volumes'].setdefault(v.split(':')[0],{})
        s.update(cap_drop=['ALL'],security_opt=['no-new-privileges:true'],mem_limit=s.get('mem_limit','512m'),cpus=min(float(s.get('cpus',1)),2))
        result['services'][key]=s
    return result
