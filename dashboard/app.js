'use strict';
const $ = id => document.getElementById(id);
const colors = {O1:'#4470d8', O2:'#20a37c', T3:'#e8a147', T4:'#a37bd3'};
const channels = Object.keys(colors);
const history = [];
let activeTab = 'control';
let bridge = null;
const demo = new URLSearchParams(location.search).has('demo');

function demoBridge() {
  const state = {bands:[],cars:[],selected_band:null,selected_car:null,band_connected:false,car_status:'не подключена',sync:false,calibrated:false,calibration_active:false,label:null,command:'S',sensors:{},message:'Демонстрация: устройства не подключены',log:'Демонстрационный режим'};
  return {
    async get_state(){return state;},
    async action(name,value){
      if(name==='scan'){state.bands=[{id:'821733',name:'Headband'},{id:'822587',name:'Headband'}];state.cars=[{id:'red',name:'neuro_car_red'},{id:'black',name:'neuro_car_black'}];state.message='Демонстрация: найдены устройства';}
      if(name==='select_band')state.selected_band=value;
      if(name==='select_car')state.selected_car=value;
      if(name==='connect'){if(!state.selected_band || !state.selected_car){state.message='Выберите повязку и машинку';return {ok:true};}state.band_connected=true;state.car_status='ready';state.message='Демонстрация: подключение';}
      if(name==='disconnect'){state.band_connected=false;state.car_status='не подключена';state.sync=false;}
      if(name==='calibrate'){state.calibration_active=true;state.calibration_block=1;state.message='1/6. Откройте глаза и нажмите «Начать блок»';}
      if(name==='begin_block' && state.calibration_active){state.calibration_block++;if(state.calibration_block>6){state.calibration_active=false;state.calibrated=true;state.message='Демонстрация: калибровка завершена';}else state.message=`${state.calibration_block}/6. Подготовьте следующий блок`;}
      if(name==='toggle' && state.calibrated){state.sync=!state.sync;state.label=state.sync?0:null;state.command=state.sync?'F,100':'S';}
      if(name==='stop'){state.sync=false;state.command='S';}
      return {ok:true};
    }
  };
}
function setText(id,value){$(id).textContent=value;}
function selectOptions(element,items,selected,placeholder){
  const key=JSON.stringify([items,selected]); if(element.dataset.key===key)return;
  element.dataset.key=key; element.replaceChildren();
  const empty=document.createElement('option');empty.value='';empty.textContent=items.length?'Выберите устройство':placeholder;element.append(empty);
  for(const item of items){const option=document.createElement('option');option.value=item.id;option.textContent=item.name===item.id?item.name:`${item.name} (${item.id})`;element.append(option);}
  element.value=selected || '';
}
function update(state){
  if(state.error){markUnavailable(state.message || 'Ошибка контроллера');return;}
  setText('status-text',demo?'Демонстрационный режим':state.loading?'Запускаем':state.sync?'Синхронизация включена':'Приложение готово');
  selectOptions($('band'),state.bands||[],state.selected_band,'Повязки не найдены');
  selectOptions($('car'),state.cars||[],state.selected_car,'Машинки не найдены');
  const carConnected=['ready','stop_written','forward_written','backward_written'].includes(state.car_status);
  setText('band-status',state.band_connected?'Подключена':'Не подключена');
  setText('car-status',carConnected?'Подключена':state.car_status==='подключаем'?'Подключаем':'Не подключена');
  const connected = !!state.band_connected && carConnected;
  if (connected !== wasConnected) { setConnection(!connected); wasConnected = connected; }
  const hasError = state.message && /ошибк|не удалось|потерян|выберите повязку|недостаточно данных|нестабильн/i.test(state.message);
  if (hasError && state.message !== lastError) { lastError=state.message; showError(state.message); }
  if (!hasError) lastError='';
  $('band-status').classList.toggle('connected',!!state.band_connected);$('car-status').classList.toggle('connected',carConnected);
  setText('calibration-status',state.calibration_active?'Идет калибровка':state.calibrated?(state.ready_for_pilot===false?'Ответы нестабильны':'Калибровка завершена'):'Ожидает калибровки');
  setText('block-count',state.calibration_active?`${state.calibration_block} из 6`:'6 блоков');
  setText('message',state.message||'Ожидаем данные');
  setText('eyes',state.label===0?'Глаза открыты':state.label===1?'Глаза закрыты':'Ожидаем сигнал');
  setText('command',state.command==='F,100'?'вперед':state.command==='B,100'?'назад':'стоп');
  setText('toggle',state.sync?'Выключить синхронизацию':'Включить синхронизацию');
  setText('footer-band',state.band_connected?'Повязка подключена':'Повязка не подключена');
  setText('footer-car',carConnected?'Машинка подключена':'Машинка не подключена');
  setText('footer-sync',state.sync?'Синхронизация включена':'Синхронизация выключена');
  setText('log-path',state.log||'—');
  const metrics=$('metrics');
  for(const ch of channels){
    let node=document.getElementById('metric-'+ch);
    if(!node){node=document.createElement('article');node.className='metric';node.id='metric-'+ch;const h=document.createElement('h3'), val=document.createElement('div'), p=document.createElement('p');h.textContent=ch;val.className='metric-value';node.append(h,val,p);metrics.append(node);}
    const sensor=(state.sensors||{})[ch]||{};
    node.children[1].textContent=sensor.alpha==null?'—':`${sensor.alpha} мкВ²`;
    node.children[2].textContent=sensor.contact==null?'Контакт: ожидаем':`Контакт: ${sensor.contact} кОм`;
  }
  const values=channels.map(ch=>(state.sensors||{})[ch]?.alpha ?? null);
  if(values.some(Number.isFinite)){history.push(values);if(history.length>60)history.shift();}
  if(activeTab==='signal')drawChart();
}
function drawChart(){
  const canvas=$('chart'),rect=canvas.getBoundingClientRect();if(!rect.width||!rect.height)return;
  const scale=window.devicePixelRatio||1;canvas.width=Math.round(rect.width*scale);canvas.height=Math.round(rect.height*scale);
  const ctx=canvas.getContext('2d');ctx.scale(scale,scale);const w=rect.width,h=rect.height,p=22;
  ctx.strokeStyle='#eef1f5';ctx.lineWidth=1;for(let i=0;i<4;i++){const y=p+(h-2*p)*i/3;ctx.beginPath();ctx.moveTo(p,y);ctx.lineTo(w-p,y);ctx.stroke();}
  const numbers=history.flat().filter(Number.isFinite);$('chart-empty').hidden=!!numbers.length;
  if(!numbers.length)return;
  const max=Math.max(...numbers,1);
  channels.forEach((ch,index)=>{ctx.beginPath();ctx.strokeStyle=colors[ch];ctx.lineWidth=2;let pen=false;history.forEach((row,i)=>{const v=row[index];if(!Number.isFinite(v)){pen=false;return;}const x=p+i*(w-2*p)/59,y=h-p-(v/max)*(h-2*p);if(pen)ctx.lineTo(x,y);else ctx.moveTo(x,y);pen=true;});ctx.stroke();});
}
let wasConnected=false;
let lastError='';
function showError(message){setText('notification-text',message || 'Не удалось выполнить действие');$('notification').hidden=false;}
function markUnavailable(message){setConnection(true);for(const ch of channels){const node=$('metric-'+ch);if(node){node.children[1].textContent='—';node.children[2].textContent='Контакт: ожидаем';}}setText('status-text','Связь потеряна');setText('eyes','Ожидаем сигнал');setText('command','неизвестно');setText('footer-sync','Состояние неизвестно');if(message!==lastError){lastError=message;showError(message);}}
function setConnection(open){const panel=$('connection');if(!open && panel.contains(document.activeElement))$('connection-toggle').focus();panel.hidden=!open;$('connection-toggle').setAttribute('aria-expanded',String(open));}
$('connection-toggle').addEventListener('click',()=>setConnection($('connection').hidden));
$('notice-dismiss').addEventListener('click',()=>{$('notification').hidden=true;});
async function call(name,value){if(!bridge){showError('Приложение еще запускается');return;}try{const result=await bridge.action(name,value);if(!result.ok)showError(result.error);await poll();}catch(e){showError(`Ошибка: ${e.message}`);}}
let polling=false;
async function poll(){if(!bridge||polling)return;polling=true;try{update(await bridge.get_state());}catch(e){markUnavailable('Связь с приложением потеряна');}finally{polling=false;}}
document.querySelectorAll('[data-action]').forEach(button=>button.addEventListener('click',()=>call(button.dataset.action)));
$('band').addEventListener('change',e=>call('select_band',e.target.value));$('car').addEventListener('change',e=>call('select_car',e.target.value));
document.querySelectorAll('[data-tab]').forEach(tab=>tab.addEventListener('click',()=>{activeTab=tab.dataset.tab;document.querySelectorAll('[data-tab]').forEach(t=>{const selected=t===tab;t.classList.toggle('active',selected);t.setAttribute('aria-selected',selected);});$('control').hidden=activeTab!=='control';$('signal').hidden=activeTab!=='signal';if(activeTab==='signal')drawChart();}));
window.addEventListener('resize',()=>{if(activeTab==='signal')drawChart();});
function start(api){if(bridge)return;bridge=api;poll();setInterval(poll,500);}
if(demo)start(demoBridge());else if(window.pywebview?.api)start(window.pywebview.api);else window.addEventListener('pywebviewready',()=>start(window.pywebview.api));
