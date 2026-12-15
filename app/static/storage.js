"use strict";
const stageReasons={
 host_approval_and_recent_mfa_required:"Физические операции требуют одобренной привязки на хосте и свежей MFA.",
 host_approved_root_and_recent_mfa_required:"Доступ только к одобренным каталогам хоста и после MFA.",
 host_approval_ddl_fence_and_recent_mfa_required:"Для копии требуется одноразовый доступ и подтверждённое отсутствие DDL.",
 deployment_stage_6_required:"Применение конфигурации — этап 6. Работающие контейнеры не изменяются.",
 mfa_and_agent_provisioning_unverified:"Provisioning заблокирован: требуется MFA и проверенный агент.",
 project_uid_worker_not_verified:"Файловый доступ заблокирован до проверки worker UID и approved roots.",
 mfa_and_consistent_backup_agent_required:"Создание резервной копии заблокировано: MFA и проверка агента.",
 mfa_and_root_vault_required:"Хранилище секретов закрыто. Требуется MFA и root-only vault.",
 forgejo_runner_registry_and_admission_gate_required:"Git/Runner/Registry и ресурсный допуск не подтверждены. Сборка заблокирована."
};
const reason=s=>esc(stageReasons[s]||s||"—");
const projectApi=(p,s)=>"/projects/"+encodeURIComponent(p)+s;
async function revisionPut(path,data,revision){
 const r=await fetch("/api/v1"+path,{method:"PUT",headers:{"Content-Type":"application/json","X-CSRF-Token":csrf,"If-Match":'"'+revision+'"'},body:JSON.stringify(data)});
 const j=await r.json();if(!r.ok)throw Error(j.code||r.status);return j;
}
function stageNav(p){
 const items=[["settings","Настройки"],["db","MariaDB"],["paths","Файлы"],["backups","Backup"],["versions","Версии"]];
 return '<div class="panel stage-nav">'+items.map(([k,v])=>'<button class="secondary" data-stage="'+k+'" data-project="'+esc(p)+'">'+v+'</button>').join("")+'</div>';
}
function fieldView(f,current,secretOptions=[]){
 const v=current??f.default??"";
 let input="";
 if(f.type==="bool")input='<select name="'+esc(f.key)+'"><option value="true" '+(v===true?"selected":"")+'>Да</option><option value="false" '+(v!==true?"selected":"")+'>Нет</option></select>';
 else if(f.type==="enum")input='<select name="'+esc(f.key)+'">'+f.choices.map(x=>'<option '+(v===x?"selected":"")+'>'+esc(x)+'</option>').join("")+'</select>';
 else if(f.type==="secret")input='<select name="'+esc(f.key)+'" '+(f.required?"required":"")+'><option value="">Выберите версию</option>'+secretOptions.map(x=>'<option value="'+esc(x.id)+'" '+(current===x.id?"selected":"")+'>'+esc(x.key+" v"+x.version)+'</option>').join("")+'</select>';
 else input='<input name="'+esc(f.key)+'" type="'+(f.type==="int"?"number":"text")+'" value="'+esc(v)+'" '+(f.required?"required":"")+' maxlength="'+f.max_length+'">';
 return '<label class="field">'+esc(f.label)+' '+(f.restart_required?'<span class="badge pending">После деплоя</span>':"")+input+'<small class="sub">'+esc(f.help)+'</small></label>';
}
async function stagePage(p,tab){
 const c=$("content"),path=projectApi(p,""),project=await api(path);if(current!=="projects")return;
 c.innerHTML=header(project.name,"Карточка проекта · "+({settings:"Настройки",db:"MariaDB",paths:"Файлы",backups:"Backup",versions:"Версии"}[tab]),'<button class="secondary" data-catalog-id="'+esc(p)+'">К обзору</button>')+stageNav(p)+'<div id="stagePanel"></div>';
 const panel=$("stagePanel"),admin=permitted("storage.manage")||me?.scoped_permissions?.includes("storage.manage");
 function error(e){failure(panel,e);}
 if(tab==="settings"){
  const d=await api(path+"/settings"),history=await api(path+"/settings/history"),secretOptions=admin?(await api(path+"/vault")).filter(x=>!x.revoked_at):[];
  panel.innerHTML='<div class="stats"><div class="stat">Схема<b>'+d.head.schema_rev+'</b></div><div class="stat">Желаемая<b>'+d.head.desired_rev+'</b></div><div class="stat">Установленная<b>'+esc(d.head.installed_rev??"—")+'</b></div></div><div class="panel"><h2>Параметры</h2><p class="hint">'+reason(d.apply_reason)+'</p><form id="settingsForm">'+d.schema.settings.map(f=>fieldView(f,f.type==="secret"?d.secret_refs?.[f.key]:d.desired?.values_json[f.key],secretOptions)).join("")+(admin&&d.schema.settings.length?'<button class="primary">Сохранить новую ревизию</button>':"")+'</form>'+(admin?'<button class="secondary" id="editSchema">Изменить схему</button>':"")+'</div><h2>История</h2>'+table(["Ревизия","Схема","Контрольная сумма"],history.map(x=>[esc(x.rev),esc(x.schema_rev),esc(x.checksum)]))+(history.length>1?'<button class="secondary" id="diffSettings">Сравнить две последние</button>':"");
  $("settingsForm").onsubmit=async e=>{e.preventDefault();try{
   const form=new FormData(e.target),values={};
   for(const f of d.schema.settings){if(f.type==="secret"){const id=form.get(f.key);values[f.key]=id?{secret_version_id:id}:null;continue;}let v=form.get(f.key);if(f.type==="bool")v=v==="true";else if(f.type==="int")v=v===""?null:Number(v);else if(v===""&&!f.required)v=null;values[f.key]=v;}
   await revisionPut(path+"/settings",{values},d.head.revision);await stagePage(p,tab);
  }catch(e){error(e);}};
  if($("editSchema"))$("editSchema").onclick=()=>dialog("Схема настроек v1",'<label class="field">JSON<textarea name="schema" rows="12" required>'+esc(JSON.stringify(d.schema,null,2))+'</textarea></label>',async v=>{await revisionPut(path+"/settings/schema",JSON.parse(v.schema),d.head.revision);});
  if($("diffSettings"))$("diffSettings").onclick=async()=>{try{const x=await api(path+"/settings/diff?old="+history[1].rev+"&new="+history[0].rev);dialog("Изменения",table(["Ключ","Было","Стало"],x.map(a=>[esc(a.key),esc(JSON.stringify(a.old)),esc(JSON.stringify(a.new))])),async()=>{});}catch(e){error(e);}};
  if(admin)await runtimeVault(p,panel);
 }else if(tab==="db"){
  const d=await api("/storage/db-profiles"),b=await api(path+"/database-bindings");
  panel.innerHTML='<div class="panel"><h2>MariaDB</h2><p>Режим портала: '+esc(d.portal_mode)+'</p><p class="notice">'+reason(d.reason)+'</p></div>'+table(["Профиль","Хост","TLS","Статус"],d.profiles.map(x=>[esc(x.name),esc(x.host+":"+x.port),esc(x.tls_mode),"Не проверено"]))+'<h2>Желаемые привязки</h2>'+table(["Схема","Ревизия","Состояние"],b.map(x=>[esc(x.schema_name),esc(x.rev),esc(x.status)]))+(admin?'<div class="panel"><button class="secondary" id="profilePlan">Новый профиль</button> <button class="secondary" id="bindingPlan">План привязки</button><button class="secondary" id="sqlPreview">Проверить синтаксис SELECT</button></div>':"");
  if($("profilePlan"))$("profilePlan").onclick=()=>dialog("Новый профиль (без подключения)",'<label class="field">Имя<input name="name" required></label><label class="field">Хост<input name="host" required></label><label class="field">Порт<input name="port" type="number" value="3306" required></label><label class="field">SHA-256 CA<input name="ca_ref" required pattern="[a-f0-9]{64}"></label>',v=>api("/storage/db-profiles","POST",{...v,port:Number(v.port),tls_mode:"verify_identity",provisioning_policy:"manual"}));
  if($("bindingPlan"))$("bindingPlan").onclick=()=>dialog("План привязки",'<label class="field">Профиль<select name="profile_id">'+d.profiles.map(x=>'<option value="'+esc(x.id)+'">'+esc(x.name)+'</option>').join("")+'</select></label><label class="field">Ключ<input name="logical_key" required></label><label class="field">Схема<input name="schema_name" value="chkpz_prj_" required></label>',v=>api(path+"/database-bindings","POST",v));
  if($("sqlPreview"))$("sqlPreview").onclick=()=>dialog("Проверить синтаксис, без выполнения",'<label class="field">SELECT<textarea name="query" required></textarea></label>',async v=>{const result=await api(path+"/database/sql-preview","POST",v);alert("Синтаксис разрешён. Запрос НЕ выполнен. Лимит: "+result.limit);});
  if(admin)await runtimeDb(p,panel,b);
 }else if(tab==="paths"){
  const d=await api(path+"/paths");
  panel.innerHTML='<div class="panel"><h2>Планы каталогов</h2><p class="notice">'+reason(d.reason)+'</p>'+(admin?'<button class="primary" id="pathPlan">Добавить план</button>':"")+'</div>'+table(["Ключ","Каталог контейнера","Класс","Квота, МиБ","Состояние"],d.paths.map(x=>[esc(x.mount_key),esc(x.container_path),esc(x.ownership_class),esc(Math.round(x.quota_bytes/1048576)),esc(x.status)]));
  if($("pathPlan"))$("pathPlan").onclick=()=>dialog("План каталога",'<label class="field">Ключ<input name="mount_key" required></label><label class="field">Путь в контейнере<input name="container_path" required></label><label class="field">Тип<select name="ownership_class"><option>mutable-data</option><option>release-owned</option><option>config-rendered</option></select></label><label class="field">Квота МиБ<input type="number" name="quota_bytes" min="1" max="8192" value="100" required></label>',v=>api(path+"/paths","POST",{...v,quota_bytes:Number(v.quota_bytes)*1048576}));
  if(admin)await runtimeFiles(p,panel,d.paths);
 }else if(tab==="backups"){
  const d=await api(path+"/backups");
  panel.innerHTML='<div class="panel"><h2>Резервные копии</h2><p class="notice">'+reason(d.reason)+'</p></div>'+table(["ID","Состояние","Размер"],d.items.map(x=>[esc(x.id),esc(x.state),esc(x.size_bytes??"—")]));
  if(admin)await runtimeBackups(p,panel,d.items);
 }else if(tab==="versions"){await versionsPanel(p,panel);}
}
document.addEventListener("click",e=>{
 const b=e.target.closest("[data-stage]");
 if(b)stagePage(b.dataset.project,b.dataset.stage).catch(e=>failure($("content"),e));
});
