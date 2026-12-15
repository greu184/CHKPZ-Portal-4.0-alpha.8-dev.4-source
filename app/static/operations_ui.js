"use strict";
async function wikiPage(c){
    c.innerHTML=header("База знаний","Статьи с историей изменений",'<button class="primary" id="wikiNew">Создать статью</button>')+'<div class="panel"><label class="field">Поиск по названию<input id="wikiQuery" maxlength="160"></label><button class="secondary" id="wikiSearch">Найти</button></div><div id="wikiList"></div>';
    async function load(){try{const rows=await api('/wiki?q='+encodeURIComponent($("wikiQuery").value));$("wikiList").innerHTML=table(['Название','Версия',''],rows.map(x=>[esc(x.title),esc(x.revision),'<button class="rowbtn" data-wiki="'+esc(x.id)+'">Открыть</button>']));}catch(e){failure(c,e);}}
    $("wikiSearch").onclick=load;
    $("wikiNew").onclick=()=>wikiEditor();
    $("wikiList").onclick=async e=>{const b=e.target.closest('[data-wiki]');if(!b)return;try{const a=await api('/wiki/'+encodeURIComponent(b.dataset.wiki));c.innerHTML=header(a.title,'Версия '+a.revision,'<button class="secondary" id="wikiBack">К списку</button>')+'<div class="panel"><pre id="wikiBody" class="wiki-source"></pre><button class="primary" id="wikiEdit">Редактировать</button><button class="secondary" id="wikiHistory">История</button><div id="wikiVersions"></div></div>';$("wikiBody").textContent=a.content.body;$("wikiEdit").onclick=()=>wikiEditor(a);$("wikiBack").onclick=()=>wikiPage(c);$("wikiHistory").onclick=async()=>{try{const rows=await api('/wiki/'+a.id+'/history');$("wikiVersions").innerHTML=table(['Версия','SHA-256','Время'],rows.map(x=>[esc(x.revision),esc(x.checksum),esc(new Date(x.created_at*1000).toLocaleString('ru-RU'))]));}catch(err){failure(c,err);}};}catch(err){failure(c,err);}};
    await load();
}
function wikiEditor(a){dialog(a?'Редактировать статью':'Создать статью','<label class="field">Название<input name="title" value="'+esc(a?.title||'')+'" required maxlength="160"></label><label class="field">Текст Markdown<textarea name="body" rows="16" maxlength="100000">'+esc(a?.content.body||'')+'</textarea></label>',d=>api('/wiki'+(a?'/'+encodeURIComponent(a.id):''),a?'PUT':'POST',{...d,project_id:a?.project_id||null,revision:a?.revision||0}));}
async function securityPage(c){
    const state=await api('/auth/mfa');
    c.innerHTML=header('Безопасность','Двухфакторная аутентификация и подтверждение действий')+'<div class="panel"><h2>Второй фактор</h2><p>MFA '+(state.enabled?'включена':'не настроена')+'. Код TOTP действителен 30 секунд и используется один раз.</p><button class="primary" id="mfaAction">'+(state.enabled?'Подтвердить личность':'Настроить TOTP')+'</button><p class="sub">Подтверждение чувствительных действий действует 5 минут.</p><div id="mfaResult"></div></div>';
    $("mfaAction").onclick=()=>dialog(state.enabled?'Подтверждение личности':'Настройка TOTP','<label class="field">Текущий пароль<input name="password" type="password" required autocomplete="current-password"></label>'+(state.enabled?'<label class="field">Код TOTP или recovery<input name="code" required autocomplete="one-time-code" maxlength="64"></label>':''),async d=>{
        if(state.enabled){await api('/auth/step-up','POST',d);return;}
        const result=await api('/auth/mfa/enroll','POST',{...d,code:''});
        // Never place key material into attributes, URLs, localStorage or logs.
        const panel=document.createElement('div');panel.className='notice';
        const info=document.createElement('p');info.textContent='Добавьте в аутентификатор CHKPZ. Секрет: '+result.secret;panel.append(info);
        const form=document.createElement('form');form.innerHTML='<label class="field">Пароль<input name="password" type="password" required autocomplete="current-password"></label><label class="field">Код из аутентификатора<input name="code" required pattern="[0-9]{6}" autocomplete="one-time-code"></label><button class="primary">Завершить настройку</button>';
        form.onsubmit=async e=>{e.preventDefault();try{const verified=await api('/auth/mfa/confirm','POST',Object.fromEntries(new FormData(form)));panel.replaceChildren();const codes=document.createElement('pre');codes.textContent='Сохраните recovery-коды во внешнем сейфе. Они показываются один раз.\n\n'+verified.recovery_codes.join('\n');panel.append(codes);}catch(err){failure(panel,err);}finally{form.reset();}};
        panel.append(form);$("mfaResult").replaceChildren(panel);return false;
    });
    if(me.permissions.includes('security.manage')){
        const panel=document.createElement('div');panel.className='panel';panel.innerHTML='<h2>Роли и права</h2><button class="secondary" id="roleCreate">Создать роль</button><div id="roleList"></div>';c.append(panel);
        const roles=await api('/admin/roles');$("roleList").innerHTML=table(['Роль','Тип'],roles.map(x=>[esc(x.name),x.system?'Системная':'Пользовательская']));
        $("roleCreate").onclick=async()=>{try{const rights=await api('/admin/permissions');dialog('Новая роль','<label class="field">Код<input name="code" required pattern="[a-z][a-z0-9_.-]{2,31}"></label><label class="field">Название<input name="name" required maxlength="100"></label><label><input type="checkbox" id="rightsAll"> Выбрать все права</label><div class="permission-grid">'+rights.map(x=>'<label><input type="checkbox" name="right_'+esc(x.code)+'"> '+esc(x.code)+'</label>').join('')+'</div>',async d=>{const selected=Object.keys(d).filter(x=>x.startsWith('right_')).map(x=>x.slice(6));await api('/admin/roles/'+roleUuid(),'PUT',{code:d.code,name:d.name,permissions:selected,revision:0});});$("rightsAll").onchange=e=>document.querySelectorAll('#modalForm input[name^="right_"]').forEach(x=>x.checked=e.target.checked);}catch(e){failure(c,e);}};
    }
}
async function eventsPage(c){
    c.innerHTML=header('События проектов','Сохранённые события приёмника')+'<form class="panel" id="eventFilters"><div class="permission-grid"><label class="field">Код<input name="code" maxlength="96"></label><label class="field">Источник<input name="source" maxlength="36"></label><label class="field">Важность<select name="severity"><option value="">Все</option><option>INFO</option><option>WARNING</option><option>ERROR</option><option>CRITICAL</option></select></label><label class="field">Корреляция<input name="correlation" maxlength="128"></label></div><button class="primary">Применить</button></form><div id="eventList"></div><button class="secondary" id="eventPrevious">Назад</button><button class="secondary" id="eventNext">Далее</button>';
    let offset=0;
    async function load(){try{const q=new URLSearchParams();for(const [k,v] of new FormData($("eventFilters")))if(v)q.set(k,v);q.set('offset',String(offset));q.set('limit','50');const rows=await api('/events?'+q);$("eventList").innerHTML=table(['Код','Важность','Время',''],rows.map(x=>[esc(x.code),esc(x.severity),esc(x.occurred_at),'<button class="rowbtn" data-source="'+esc(x.source_id)+'" data-event="'+esc(x.event_id)+'">Подробнее</button>']));$("eventPrevious").disabled=offset===0;$("eventNext").disabled=rows.length<50;}catch(e){failure(c,e);}}
    $("eventFilters").onsubmit=e=>{e.preventDefault();offset=0;load();};$("eventNext").onclick=()=>{offset+=50;load();};$("eventPrevious").onclick=()=>{offset=Math.max(0,offset-50);load();};
    $("eventList").onclick=async e=>{const b=e.target.closest('[data-event]');if(!b)return;try{const row=await api('/events/'+encodeURIComponent(b.dataset.source)+'/'+encodeURIComponent(b.dataset.event));dialog('Событие','<pre id="eventDetail" class="wiki-source"></pre>',async()=>{});$("eventDetail").textContent=JSON.stringify(row,null,2);}catch(err){failure(c,err);}};
    await load();
}

function roleUuid(){
    const bytes=crypto.getRandomValues(new Uint8Array(16));bytes[6]=(bytes[6]&15)|64;bytes[8]=(bytes[8]&63)|128;
    const hex=Array.from(bytes,x=>x.toString(16).padStart(2,'0')).join('');
    return [hex.slice(0,8),hex.slice(8,12),hex.slice(12,16),hex.slice(16,20),hex.slice(20)].join('-');
}
