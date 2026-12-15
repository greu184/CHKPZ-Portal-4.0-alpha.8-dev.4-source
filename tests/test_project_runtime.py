import io,tempfile,unittest,zipfile,uuid
from pathlib import Path
from agent.project_runtime import extract,Runtime

class ProjectRuntimeTest(unittest.TestCase):
 def test_archive_root_and_escape(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);archive=root/'a.zip'
   with zipfile.ZipFile(archive,'w') as z:z.writestr('folder/Dockerfile','FROM scratch')
   self.assertEqual(extract(archive,root/'src').name,'folder')
   with zipfile.ZipFile(archive,'w') as z:z.writestr('../outside','bad')
   with self.assertRaises(ValueError):extract(archive,root/'bad')
 def test_durable_queue_and_idempotency(self):
  with tempfile.TemporaryDirectory() as td:
   runtime=Runtime(td);body=dict(id=str(uuid.uuid4()),project=str(uuid.uuid4()),action='deploy',port=18000,container_port=8000,dockerfile='Dockerfile',archive=str(uuid.uuid4()))
   self.assertEqual(runtime.submit(body)['state'],'queued')
   self.assertEqual(runtime.submit(body)['id'],body['id'])
   with self.assertRaises(ValueError):runtime.submit({**body,'port':18001})
   runtime.db.close()

class ComposeTest(unittest.TestCase):
 def test_multi_service_and_host_mount_denial(self):
  from agent.project_compose import load,runtime
  with tempfile.TemporaryDirectory() as td:
   path=Path(td)/'compose.yaml'
   path.write_text('services:\n  web:\n    build: .\n    ports: ["18080:8000"]\n    volumes: ["data:/app/data"]\n  cache:\n    image: redis:7\nvolumes:\n  data: {}\n')
   data=load(path);result=runtime(data,{'web':'sha256:'+'a'*64,'cache':'sha256:'+'b'*64},8501)
   self.assertEqual(result['services']['web']['volumes'],['data:/app/data'])
   self.assertNotIn('build',result['services']['web'])
   path.write_text('services:\n  web:\n    image: example\n    volumes: ["/etc:/host"]\n')
   with self.assertRaises(ValueError):load(path)
 def test_unsafe_compose_properties(self):
  from agent.project_compose import load
  with tempfile.TemporaryDirectory() as td:
   path=Path(td)/'compose.yaml'
   for field in ('privileged: true','network_mode: host','pid: host'):
    path.write_text('services:\n  web:\n    image: example\n    '+field+'\n')
    with self.assertRaises(ValueError):load(path)
