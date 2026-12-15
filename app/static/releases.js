"use strict";
async function versionsPanel(p,panel){
 const path=projectApi(p,""),infra=await api("/release-infrastructure"),items=await api(path+"/imports"),versions=await api(path+"/releases");
 const admin=permitted("release.manage");
 panel.innerHTML='<div class="panel"><h2>Инфраструктура поставки</h2><p>Forgejo: '+esc(infra.forgejo)+' · Registry: '+esc(infra.registry)+' · Runner: '+esc(infra.runner)+'</p><p class="notice">'+reason(infra.reason)+'</p></div>'+
 (admin?'<div class="panel"><h2>Импорт полного снимка</h2><div class="drop-zone" id="dropSource"><strong>Перетащите ZIP или TAR.GZ</strong><p class="sub">До 512 МиБ. Проверка без исполнения архива.</p><input id="sourceFile" type="file" accept=".zip,.tar.gz"></div><progress id="uploadProgress" max="100" value="0"></progress><p id="uploadState" class="notice"></p></div>':"")+
 '<h2>Импорты</h2>'+table(["ID","Размер","SHA-256","Состояние"],items.map(x=>['<button class="rowbtn" data-import-preview="'+esc(x.id)+'">'+esc(x.id.slice(0,8))+'</button>',esc(Math.round(x.file_size/1024)+" КиБ"),esc(x.file_sha256.slice(0,16)+"…"),esc(x.state)]))+
 '<h2>Версии</h2>'+table(["Версия","Состояние","Контекст","Причина"],versions.map(x=>[esc(x.version),esc(x.state),esc(x.context_digest.slice(0,16)+"…"),reason(x.reason)]))+'<div id="importDetail"></div>';
 if(admin){
  const controls=document.createElement('section');controls.className='panel';controls.innerHTML='<h2>Управление приложением</h2><div id="executionControls"></div><pre id="executionStatus" class="stage-pre"></pre>';panel.append(controls);
  for(const action of ['start','stop','restart']){const b=document.createElement('button');b.className='secondary';b.textContent={start:'Запустить',stop:'Остановить',restart:'Перезапустить'}[action];controls.querySelector('#executionControls').append(b);b.onclick=async()=>{try{const result=await api(path+'/execution/control/'+action,'POST',{});controls.querySelector('pre').textContent=JSON.stringify(result,null,2);}catch(e){controls.querySelector('pre').textContent=e.message;}};}
  const history=await api(path+'/execution');const list=document.createElement('div');list.innerHTML=table(['Операция',''],history.map(x=>[esc(x.id),'<button class="rowbtn" data-execution="'+esc(x.id)+'">Статус</button>']));controls.append(list);
  list.onclick=async e=>{const b=e.target.closest('[data-execution]');if(!b)return;try{const result=await api(path+'/execution/'+encodeURIComponent(b.dataset.execution));controls.querySelector('pre').textContent=JSON.stringify(result,null,2);}catch(err){controls.querySelector('pre').textContent=err.message;}};
  const rollback=document.createElement('button');rollback.className='secondary';rollback.textContent='Вернуть сохранённую версию';controls.append(rollback);rollback.onclick=()=>dialog('Возврат версии','<label class="field">ID успешной операции сборки<input name="release" required></label><label><input type="checkbox" required> Подтверждаю совместимость текущей БД с выбранной версией. Данные не восстанавливаются из старой копии.</label>',d=>api(path+'/execution/control/rollback','POST',{release:d.release,schema_compatible_confirmed:true}));
 }
 async function inspect(id,base=""){
  const d=await api(path+"/imports/"+encodeURIComponent(id)+(base?"?base="+encodeURIComponent(base):""));
  const el=$("importDetail");if(!el)return;
  el.innerHTML='<div class="panel"><h2>Проверка снимка</h2><p>Файлов: '+d.file_count+' · EPF: '+d.blob_count+'</p><p class="sub">SHA-256: '+esc(d.file_sha256)+'</p><label class="field">Сравнить с импортом<select id="compareImport"><option value="">Пустой снимок</option>'+items.filter(x=>x.id!==id).map(x=>'<option value="'+esc(x.id)+'" '+(base===x.id?"selected":"")+'>'+esc(x.id.slice(0,8))+'</option>').join("")+'</select></label><p>Добавлено '+d.diff.added.length+' · Изменено '+d.diff.changed.length+' · Удалено '+d.diff.deleted.length+'</p><pre class="stage-pre">'+esc(JSON.stringify(d.diff,null,2))+'</pre><p>Настройки: '+(d.settings_match?"Совпадают":"Требуется согласовать схему")+' · Коллизии резервов: '+esc(d.port_conflicts.join(", ")||"Нет")+' · План путей: '+esc(d.missing_path_plans.join(", ")||"Нет пропусков")+'</p><p class="sub">Фактические порты хоста не проверены.</p><pre class="stage-pre">'+esc(d.preview.dockerfile_preview||"Custom Dockerfile — требует проверки")+'</pre>'+(admin?'<button class="secondary" id="planRelease">Зафиксировать план версии</button>':"")+'</div>';
  if(admin){
   const launch=document.createElement('button');launch.className='primary';launch.textContent='Собрать и развернуть';el.querySelector('.panel').append(launch);
   launch.onclick=()=>dialog('Сборка и развёртывание','<label class="field">Dockerfile<input name="dockerfile" value="Dockerfile" required></label><label class="field">Порт приложения<input type="number" name="container_port" value="8000" required></label><label class="field">Внешний порт<input type="number" name="port" min="1024" max="65535" required></label>',async values=>{
    const result=await api(path+'/execution/deploy','POST',{import_id:id,dockerfile:values.dockerfile,port:Number(values.port),container_port:Number(values.container_port)});
    const op=result.id;const out=document.createElement('p');out.textContent='Операция '+op;el.append(out);
    const poll=async()=>{try{const status=await api(path+'/execution/'+op);out.textContent=status.state+(status.error?' · '+status.error:'');if(['queued','executing'].includes(status.state))setTimeout(poll,3000);}catch(e){out.textContent=e.message;}};poll();return false;
   });
  }
  $("compareImport").onchange=e=>inspect(id,e.target.value).catch(e=>failure(el,e));
  if($("planRelease"))$("planRelease").onclick=()=>dialog("План версии (без сборки)",'<label class="field">Версия<input name="version" required></label><label class="field">Описание<textarea name="notes"></textarea></label><label><input type="checkbox" required> Проверил SHA-256 и полный diff</label><p>Git commit и build заблокированы до допуска.</p>',v=>api(path+"/releases","POST",{...v,import_id:id,checksum:d.file_sha256,confirm_diff:true}));
 }
 panel.querySelectorAll("[data-import-preview]").forEach(b=>b.onclick=()=>inspect(b.dataset.importPreview).catch(e=>failure(panel,e)));
 if(!admin)return;
 function send(file){
  if(!file)return;const name=file.name.toLowerCase(),kind=name.endsWith(".tar.gz")?"tar.gz":name.endsWith(".zip")?"zip":null;
  if(!kind||file.size>infra.max_upload_bytes){$("uploadState").textContent="Неверный формат или размер.";return;}
  $("sourceFile").disabled=true;$("uploadState").textContent="Загрузка…";
  const xhr=new XMLHttpRequest();xhr.open("POST","/api/v1"+path+"/imports?kind="+kind);xhr.setRequestHeader("Content-Type","application/octet-stream");xhr.setRequestHeader("X-CSRF-Token",csrf);
  xhr.upload.onprogress=e=>{if(e.lengthComputable)$("uploadProgress").value=Math.floor(e.loaded/e.total*100);};
  xhr.upload.onload=()=>{$("uploadState").textContent="Проверка содержимого…";};
  xhr.onload=async()=>{try{const j=JSON.parse(xhr.responseText);if(xhr.status>=300)throw Error(j.code||xhr.status);await stagePage(p,"versions");}catch(e){$("uploadState").textContent=e.message;$("sourceFile").disabled=false;}};
  xhr.onerror=()=>{$("uploadState").textContent="Ошибка соединения";$("sourceFile").disabled=false;};
  xhr.send(file);
 }
 $("sourceFile").onchange=e=>send(e.target.files[0]);
 $("dropSource").ondragover=e=>e.preventDefault();
 $("dropSource").ondrop=e=>{e.preventDefault();if(!$("sourceFile").disabled)send(e.dataTransfer.files[0]);};
}
