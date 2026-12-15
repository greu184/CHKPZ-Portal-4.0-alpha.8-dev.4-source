"use strict";
function runtimeForm(panel,title,fields,handler){
 const box=document.createElement('div');box.className='panel';box.innerHTML='<h2>'+esc(title)+'</h2><form>'+fields+'<button class="primary">Выполнить</button></form><pre class="wiki-source" aria-live="polite"></pre>';panel.append(box);
 const form=box.querySelector('form'),out=box.querySelector('pre');
 form.onsubmit=async e=>{e.preventDefault();const btn=form.querySelector('button');btn.disabled=true;out.textContent='Выполнение…';try{const data=Object.fromEntries(new FormData(form));const result=await handler(data,form);out.textContent=JSON.stringify(result,null,2);}catch(err){out.textContent=err.message;}finally{btn.disabled=false;for(const input of form.querySelectorAll('input[type=password]'))input.value='';}};
}
const field=(name,label,extra='')=>'<label class="field">'+esc(label)+'<input name="'+esc(name)+'" '+extra+'></label>';
const choices=(name,label,items,show)=>'<label class="field">'+esc(label)+'<select name="'+esc(name)+'" required>'+items.map(x=>'<option value="'+esc(x.id)+'">'+esc(show(x))+'</option>').join('')+'</select></label>';
async function runtimeDb(p,panel,bindings){
 const root=projectApi(p,'');const secrets=await api(root+'/vault');const active=secrets.filter(s=>!s.revoked_at);
 panel.append(Object.assign(document.createElement('p'),{className:'sub',textContent:'Физические операции требуют свежей MFA и одобренного хостом binding ID. Для provisioning и проверочного восстановления загрузите одноразовый админ-доступ на сервере.'}));
 try{const status=await api(root+'/runtime/status');panel.append(Object.assign(document.createElement('p'),{className:'sub',textContent:'Одобрено на хосте: '+status.database_bindings.join(', ')}));}catch(e){failure(panel,e);}
 const pick=choices('binding','Привязка',bindings,x=>x.schema_name+' · '+x.status+' · '+x.id);
 const versions=n=>choices(n,n==='runtime_version'?'Учётная запись приложения':'Учётная запись SELECT',active,x=>x.key+' v'+x.version+' · '+x.id);
 runtimeForm(panel,'Создание схемы и пользователей',pick+versions('runtime_version')+versions('reader_version'),async d=>api(root+'/runtime/database/'+encodeURIComponent(d.binding)+'/provision','POST',{runtime_version:d.runtime_version,reader_version:d.reader_version}));
 runtimeForm(panel,'Проверить подключение',pick+versions('reader_version'),d=>api(root+'/runtime/database/'+encodeURIComponent(d.binding)+'/test','POST',{reader_version:d.reader_version}));
 runtimeForm(panel,'SQL только для чтения',pick+versions('reader_version')+'<label class="field">SELECT (явные столбцы, одна таблица)<textarea name="query" required maxlength="4096" rows="4"></textarea></label>',d=>api(root+'/runtime/database/'+encodeURIComponent(d.binding)+'/select','POST',{reader_version:d.reader_version,query:d.query}));
}
async function runtimeVault(p,panel){
 const root=projectApi(p,''),rows=await api(root+'/vault');
 const box=document.createElement('section');box.innerHTML='<h2>Хранилище секретов</h2>'+table(['Ключ','Версия','ID','Состояние'],rows.map(x=>[esc(x.key),esc(x.version),esc(x.id),x.revoked_at?'Отозван':'Активен']));panel.append(box);
 runtimeForm(panel,'Новая версия секрета',field('name','Ключ','required pattern="[A-Za-z][A-Za-z0-9_]{0,63}"')+field('expected_version','Ожидаемая версия (0 для новой)','type="number" min="0" value="0" required')+field('material','Значение','type="password" autocomplete="new-password" required maxlength="8192"'),d=>api(root+'/vault/'+encodeURIComponent(d.name),'PUT',{expected_version:Number(d.expected_version),material:d.material}));
 if(rows.some(x=>!x.revoked_at))runtimeForm(panel,'Отозвать версию',choices('version','Версия',rows.filter(x=>!x.revoked_at),x=>x.key+' v'+x.version),d=>api(root+'/vault/versions/'+encodeURIComponent(d.version)+'/revoke','POST'));
}
async function runtimeFiles(p,panel,paths){
 if(!paths.length)return;
 const root=projectApi(p,'');const box=document.createElement('div');box.className='panel';box.innerHTML='<h2>Файловый менеджер</h2><p class="sub">Одобренные хостом каталоги. Загрузка до 16 МиБ, EPF/JSON. Изменение существующего файла требует SHA-256.</p><form>'+choices('target','Каталог',paths,x=>x.mount_key+' · '+x.id)+field('path','Относительный путь')+'<button class="primary">Открыть</button></form><div class="file-list"></div>';panel.append(box);
 const form=box.querySelector('form'),list=box.querySelector('.file-list');let target='',path='';
 async function command(action,data){return api(root+'/runtime/files/'+encodeURIComponent(target)+'/'+action,'POST',data);}
 async function load(){try{target=form.elements.target.value;path=form.elements.path.value;const r=await command('list',{path});list.innerHTML='<p>Занято: '+esc(r.used_bytes)+' / '+esc(r.quota_bytes)+' байт</p>'+table(['Имя','Размер',''],r.items.map((x,i)=>[esc(x.name),esc(x.size),'<button class="rowbtn" data-entry="'+i+'">'+(x.directory?'Открыть':'Читать')+'</button>']));list.onclick=async e=>{const btn=e.target.closest('[data-entry]');if(!btn)return;const item=r.items[Number(btn.dataset.entry)],full=[path,item.name].filter(Boolean).join('/');if(item.directory){form.elements.path.value=full;await load();return;}try{const d=await command('read',{path:full});const raw=Uint8Array.from(atob(d.data),c=>c.charCodeAt(0));const blob=new Blob([raw]);const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;a.download=item.name;a.click();setTimeout(()=>URL.revokeObjectURL(url),5000);if(item.name.endsWith('.json')){const pre=document.createElement('pre');pre.className='wiki-source';pre.textContent=new TextDecoder().decode(raw);list.append(pre);}const info=document.createElement('p');info.textContent='SHA-256: '+d.sha256;list.append(info);}catch(err){failure(list,err);}};}catch(err){failure(list,err);}}
 form.onsubmit=e=>{e.preventDefault();load();};
 const pick=choices('target','Каталог',paths,x=>x.mount_key+' · '+x.id);
 const send=(d,action,params)=>api(root+'/runtime/files/'+encodeURIComponent(d.target)+'/'+action,'POST',params);
 runtimeForm(panel,'Создать каталог',pick+field('path','Относительный путь','required'),d=>send(d,'mkdir',{path:d.path}));
 runtimeForm(panel,'Загрузить EPF / JSON',pick+field('path','Имя файла','required')+field('expected_hash','SHA-256 прежнего файла (пусто для нового)')+'<label class="field">Файл<input name="upload" type="file" accept=".epf,.json" required></label>',async(d,f)=>{const file=f.elements.upload.files[0];if(file.size>16*1024*1024)throw Error('Файл больше 16 МиБ');const b=new Uint8Array(await file.arrayBuffer());let raw='';for(let i=0;i<b.length;i+=8192)raw+=String.fromCharCode(...b.subarray(i,i+8192));return send(d,'write',{path:d.path,data:btoa(raw),expected_hash:d.expected_hash||null});});
 runtimeForm(panel,'Редактировать JSON',pick+field('path','JSON путь','required')+field('expected_hash','SHA-256 прежней версии','required pattern="[a-f0-9]{64}"')+'<label class="field">JSON<textarea name="json" rows="8" required></textarea></label>',d=>{JSON.parse(d.json);const bytes=new TextEncoder().encode(d.json);let raw='';for(let i=0;i<bytes.length;i+=8192)raw+=String.fromCharCode(...bytes.subarray(i,i+8192));return send(d,'write',{path:d.path,data:btoa(raw),expected_hash:d.expected_hash});});
 runtimeForm(panel,'Переименовать файл',pick+field('path','Исходный путь','required')+field('destination','Новый путь','required')+field('expected_hash','SHA-256 файла','required pattern="[a-f0-9]{64}"'),d=>send(d,'rename',{path:d.path,destination:d.destination,expected_hash:d.expected_hash}));
 runtimeForm(panel,'Удалить файл',pick+field('path','Путь EPF/JSON','required')+field('expected_hash','SHA-256 файла','required pattern="[a-f0-9]{64}"'),d=>{if(!confirm('Удалить выбранный файл?'))throw Error('Отменено');return send(d,'delete',{path:d.path,expected_hash:d.expected_hash});});
}
async function runtimeBackups(p,panel,items){
 const root=projectApi(p,''),bindings=await api(root+'/database-bindings');
 runtimeForm(panel,'Создать логическую копию',choices('binding','Привязка',bindings,x=>x.schema_name+' · '+x.id),d=>api(root+'/runtime/database/'+encodeURIComponent(d.binding)+'/backup/create','POST'));
 runtimeForm(panel,'Проверочное восстановление (отдельная схема)',choices('backup','Копия',items.filter(x=>['created','verified'].includes(x.state)),x=>x.id+' · '+x.state),d=>api(root+'/runtime/backups/'+encodeURIComponent(d.backup)+'/rehearse','POST'));
}
