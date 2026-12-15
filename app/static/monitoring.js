"use strict";
let monitoringTimer=null, monitoringGeneration=0;
const finite=v=>typeof v==="number"&&Number.isFinite(v);
const num=(v,d=1)=>finite(v)?v.toLocaleString("ru-RU",{maximumFractionDigits:d}):"—";
const pct=v=>finite(v)?num(v)+"%":"—";
const bytes=v=>finite(v)?num(v/1073741824,2)+" ГБ":"—";
const speed=v=>finite(v)?num(v/1024,1)+" КБ/с":"—";
const duration=v=>finite(v)?Math.floor(v/86400)+" д "+Math.floor(v%86400/3600)+" ч "+Math.floor(v%3600/60)+" мин":"—";
function stopMonitoring(){clearTimeout(monitoringTimer);monitoringGeneration++;}
function monitorKpi(title,value,sub,color,progress){
 const bar=finite(progress)?'<div class="mon-progress"><i style="width:'+Math.max(0,Math.min(100,progress))+'%;background:'+color+'"></i></div>':'<div class="mon-progress"></div>';
 return '<article class="mon-kpi"><span class="mon-label">'+esc(title)+'</span><strong>'+esc(value)+'</strong>'+bar+'<small>'+esc(sub)+'</small></article>';
}
function monitorChart(title,points,series,format,maxY){
 const values=points.flatMap(p=>series.map(s=>p[s.key])).filter(finite);
 const w=640,h=200,left=61,right=16,top=12,bottom=34;
 const max=maxY||Math.max(1,...values)*1.1, width=w-left-right,height=h-top-bottom;
 const x=i=>left+i*width/Math.max(1,points.length-1);
 const y=v=>top+height*(1-Math.min(max,Math.max(0,v))/max);
 let lines="";
 for(let i=0;i<=4;i++){
  const yy=top+height*i/4;
  lines+='<line class="mon-gridline" x1="'+left+'" y1="'+yy+'" x2="'+(w-right)+'" y2="'+yy+'"/><text x="'+(left-8)+'" y="'+(yy+4)+'" text-anchor="end">'+esc(format(max*(1-i/4)))+'</text>';
 }
 const ticks=[0,Math.floor((points.length-1)/2),points.length-1].filter((v,i,a)=>v>=0&&a.indexOf(v)===i);
 for(const i of ticks){const d=new Date(points[i].ts*1000);lines+='<text x="'+x(i)+'" y="'+(h-9)+'" text-anchor="'+(i===0?"start":i===points.length-1?"end":"middle")+'">'+esc(d.toLocaleString("ru-RU",{day:"2-digit",month:"2-digit",hour:"2-digit",minute:"2-digit"}))+'</text>';}
 for(const s of series){
  let path="",prior=false;
  points.forEach((p,i)=>{const v=p[s.key];if(finite(v)){path+=(prior?"L":"M")+x(i).toFixed(2)+","+y(v).toFixed(2)+" ";prior=true;}else prior=false;});
  lines+='<path d="'+path+'" fill="none" stroke="'+s.color+'" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>';
  points.forEach((p,i)=>{if(finite(p[s.key])&&(!finite(points[i-1]?.[s.key])||!finite(points[i+1]?.[s.key])))lines+='<circle cx="'+x(i)+'" cy="'+y(p[s.key])+'" r="2.5" fill="'+s.color+'"><title>'+esc(format(p[s.key]))+'</title></circle>';});
 }
 const legend=series.map(s=>{const a=points.map(p=>p[s.key]).filter(finite);return '<div class="mon-series"><span><i style="background:'+s.color+'"></i>'+esc(s.label)+'</span><small>Мин '+esc(a.length?format(Math.min(...a)):"—")+' · Сред '+esc(a.length?format(a.reduce((x,y)=>x+y,0)/a.length):"—")+' · Макс '+esc(a.length?format(Math.max(...a)):"—")+'</small></div>';}).join("");
 return '<article class="panel mon-chart"><h3>'+esc(title)+'</h3><div class="mon-plot"><svg viewBox="0 0 '+w+' '+h+'" role="img" aria-label="'+esc(title)+'">'+lines+'</svg>'+(!values.length?'<p class="mon-empty">История ещё не накоплена</p>':'')+'</div>'+legend+'</article>';
}
function monitorRender(d,ready){
 const v=d.latest||{}, points=d.points||[], stale=d.stale;
 const live=stale?{}:v;
 const blue="#2878ef",green="#14a78c",purple="#8857dc",orange="#e58c36";
 const groups=(!stale&&!d.docker_stale&&Array.isArray(v.groups))?v.groups:null;
 const services=groups?groups.reduce((n,g)=>n+g.total,0):null;
 const running=groups?groups.reduce((n,g)=>n+g.running,0):null;
 $("monStatus").innerHTML='<span class="mon-dot '+(stale?"warn":"")+'"></span>'+ (stale?"Нет свежих данных":"Агент на связи")+' · '+(v.ts?esc(new Date(v.ts*1000).toLocaleString("ru-RU")):"ожидание сбора");
 $("monCards").innerHTML=monitorKpi("Процессор",pct(live.cpu_pct),num(live.cpu_count,0)+" логических CPU",blue,live.cpu_pct)
 +monitorKpi("Оперативная память",pct(live.ram_pct),bytes(live.ram_used)+" / "+bytes(live.ram_total),green,live.ram_pct)
 +monitorKpi("Диск /",pct(live.disk_pct),bytes(live.disk_used)+" / "+bytes(live.disk_total),purple,live.disk_pct)
 +monitorKpi("Compose-сервисы",groups?running+" / "+services:"—",groups?groups.length+" групп · вне ядра портала":"Данные Docker недоступны",orange,groups&&services?running*100/services:null);
 $("monServices").innerHTML='<span><i class="mon-dot"></i> Web API: отвечает</span><span><i class="mon-dot '+(ready?"":"warn")+'"></i> Готовность портала / БД: '+(ready?"готов":"не подтверждена")+'</span><span><i class="mon-dot '+(d.docker_stale?"warn":"")+'"></i> Docker: '+(d.docker_stale?"нет данных":"наблюдается")+'</span><span>Сбор: ~30 с · средние по интервалам · хранение: '+esc(d.retention_days)+' дней</span>';
 $("monCharts").innerHTML=monitorChart("Загрузка CPU",points,[{key:"cpu_pct",label:"CPU",color:blue}],pct,100)
 +monitorChart("Использование памяти",points,[{key:"ram_pct",label:"RAM",color:green}],pct,100)
 +monitorChart("Сетевой трафик",points,[{key:"net_rx_bps",label:"Получено",color:blue},{key:"net_tx_bps",label:"Отправлено",color:green}],speed)
 +monitorChart("Средняя нагрузка системы",points,[{key:"load1",label:"Load average 1m",color:purple}],x=>num(x,2))
 +monitorChart("Заполнение диска",points,[{key:"disk_pct",label:"Занято /",color:orange}],pct,100)
 +monitorChart("Дисковый ввод-вывод",points,[{key:"disk_read_bps",label:"Чтение /",color:blue},{key:"disk_write_bps",label:"Запись /",color:orange}],speed);
 $("monSystem").innerHTML='<dl><dt>Время работы</dt><dd>'+esc(duration(live.uptime))+'</dd><dt>Ядро Linux</dt><dd>'+esc(live.kernel||"—")+'</dd><dt>Load 1 / 5 / 15 мин</dt><dd>'+[live.load1,live.load5,live.load15].map(v=>esc(num(v,2))).join(" / ")+'</dd><dt>Swap</dt><dd>'+esc(bytes(live.swap_used)+" / "+bytes(live.swap_total))+'</dd><dt>Сетевые интерфейсы</dt><dd>'+esc(live.interfaces?.join(", ")||"—")+'</dd></dl>';
 const alerts=[];
 if(stale)alerts.push("Нет свежих измерений хоста");
 if(d.docker_stale)alerts.push("Нет свежих данных Docker");
 for(const [key,label] of [["cpu_pct","CPU"],["ram_pct","RAM"],["disk_pct","Диск"]])if(finite(live[key])&&live[key]>=85)alerts.push(label+": "+pct(live[key])+" (порог 85%)");
 if(groups)for(const g of groups)if(g.running<g.total)alerts.push(g.name+": "+g.running+" из "+g.total+" сервисов запущено");
 $("monAlerts").innerHTML=alerts.length?alerts.map(a=>'<div class="mon-alert"><span class="mon-dot warn"></span>'+esc(a)+'</div>').join(""):(!stale&&!d.docker_stale?'<p class="sub">По доступным показателям пороговых предупреждений нет.</p>':'<p class="sub">Недостаточно данных.</p>');
 $("monGroups").innerHTML=groups?.length?'<div class="tablewrap"><table><thead><tr><th>Compose-группа</th><th>Запущено</th><th>Всего</th><th>Состояние</th></tr></thead><tbody>'+groups.map(g=>'<tr><td>'+esc(g.name)+'</td><td>'+esc(g.running)+'</td><td>'+esc(g.total)+'</td><td><span class="status '+(g.running===g.total?"":"warn")+'">'+(g.running===g.total?"Работает":"Неполный состав")+'</span></td></tr>').join("")+'</tbody></table></div>': '<p class="sub">'+(groups?"Нет обнаруженных внешних Compose-групп.":"Данные Docker недоступны.")+'</p>';
}
async function monitoring(c){
 stopMonitoring();
 if(!permitted("project.manage")){c.innerHTML=header("Мониторинг","Доступно администраторам")+'<div class="panel">Недостаточно прав для просмотра ресурсов сервера.</div>';return;}
 const gen=monitoringGeneration;
 c.innerHTML=header("Мониторинг","Ресурсы сервера, системная статистика и состояние проектов",'<button class="secondary" id="monRefresh">↻ Обновить</button>')+
 '<div class="mon-top"><div id="monStatus" class="mon-status" role="status">Загрузка…</div><div class="tabs mon-tabs" id="monWindows" role="group" aria-label="Интервал">'+[["1h","1 час"],["6h","6 часов"],["24h","24 часа"],["7d","7 дней"],["30d","30 дней"]].map(([k,l])=>'<button data-window="'+k+'" class="'+(k==="1h"?"active":"")+'">'+l+'</button>').join("")+'</div></div><div id="monCards" class="mon-kpis"></div><div class="mon-servicebar" id="monServices"></div><div id="monCharts" class="mon-charts"></div><div class="mon-details"><article class="panel"><h3>Сведения о системе</h3><div id="monSystem"></div></article><article class="panel"><h3>Текущие предупреждения</h3><p class="hint">Показатели выше 85% и остановленные сервисы. Не журнал событий.</p><div id="monAlerts"></div></article></div><article class="panel mon-group"><h3>Docker Compose · внешние проекты</h3><div id="monGroups"></div></article><article class="panel mon-group"><h3>Технические инструменты</h3><div class="mon-links"><a href="/health">Health</a><a href="/ready">Ready</a><a href="/docs">Swagger</a><a href="/openapi.json">OpenAPI</a></div></article>';
 let windowKey="1h", busy=false, queued=false;
 async function load(){
  clearTimeout(monitoringTimer);if(gen!==monitoringGeneration||!me||current!=="settings")return;
  if(busy){queued=true;return;}busy=true;
  const requested=windowKey;
  try{
   if(!document.hidden){
    const [d,ready]=await Promise.all([api("/admin/monitoring?window="+requested),fetch("/ready",{cache:"no-store"}).then(r=>r.ok).catch(()=>false)]);
    if(gen===monitoringGeneration&&me&&current==="settings"&&requested===windowKey)monitorRender(d,ready);
   }
  }catch(e){if(gen===monitoringGeneration&&me&&current==="settings"){$("monStatus").textContent="Агент недоступен · данные не обновлены";$("monCards").innerHTML="";$("monServices").innerHTML="";$("monCharts").innerHTML='<article class="panel"><p class="sub">Нет данных мониторинга. Проверьте службу chkpz-agent.</p></article>';$("monSystem").innerHTML="";$("monAlerts").textContent="Нет актуальных данных";$("monGroups").innerHTML="";}}
  finally{busy=false;if(gen===monitoringGeneration&&current==="settings"&&me){if(queued){queued=false;load();}else monitoringTimer=setTimeout(load,30000);}}
 }
 $("monRefresh").onclick=load;
 $("monWindows").onclick=e=>{const b=e.target.closest("[data-window]");if(!b)return;windowKey=b.dataset.window;for(const i of $("monWindows").querySelectorAll("button"))i.classList.toggle("active",i===b);load();};
 await load();
}
