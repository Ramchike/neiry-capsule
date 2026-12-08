'use strict';
const $ = id => document.getElementById(id);
const colors = {O1:'#4470d8', O2:'#20a37c', T3:'#e8a147', T4:'#a37bd3'};
const channels = Object.keys(colors);
const STATE_POLL_MS = 100;
const CHART_SAMPLE_MS = 500;
const history = [];
let lastChartSample = -Infinity;
let activeTab = 'control';
let bridge = null;
function setText(id, value) {
  const element = $(id);
  if (element.textContent !== value) element.textContent = value;
}
function selectOptions(element,items,selected,placeholder){
  const key=JSON.stringify([items,selected]); if(element.dataset.key===key)return;
  element.dataset.key=key; element.replaceChildren();
  const empty=document.createElement('option');empty.value='';empty.textContent=items.length?'Выберите устройство':placeholder;element.append(empty);
  for(const item of items){const option=document.createElement('option');option.value=item.id;option.textContent=item.name===item.id?item.name:`${item.name} (${item.id})`;element.append(option);}
  element.value=selected || '';
}
function update(state){
  if(state.error){markUnavailable(state.message || 'Ошибка контроллера');return;}
  setText('status-text',state.loading?'Запускаем':state.sync?'Синхронизация включена':'Приложение готово');
  selectOptions($('band'),state.bands||[],state.selected_band,'Повязки не найдены');
  selectOptions($('car'),state.cars||[],state.selected_car,'Машинки не найдены');
  const bandConnected = !!state.band_connected;
  const carConnected=['ready','stop_written','forward_written','backward_written'].includes(state.car_status);
  const carConnecting = state.car_status === 'подключаем';
  setText('band-status',bandConnected?'Подключена':'Не подключена');
  setText('car-status',carConnected?'Подключена':carConnecting?'Подключаем':'Не подключена');
  const connected = bandConnected && carConnected;
  if (connected !== wasConnected) { setConnection(!connected); wasConnected = connected; }
  const hasError = state.message && /ошибк|не удалось|потерян|выберите повязку|недостаточно данных|нестабильн/i.test(state.message);
  if (hasError && state.message !== lastError) { lastError=state.message; showError(state.message); }
  if (!hasError) lastError='';
  $('band-status').classList.toggle('connected',bandConnected);$('car-status').classList.toggle('connected',carConnected);
  const button = $('toggle');
  const connectCar = $('connect-car');
  const active = !!state.calibration_active;
  const calibrated = !!state.calibrated;
  button.disabled = active && !!state.calibration_running;
  connectCar.hidden = !bandConnected || active || !calibrated || carConnected || !!state.sync;
  connectCar.disabled = carConnecting;
  connectCar.dataset.action = state.selected_car ? 'connect' : 'choose_car';
  setText('connect-car', carConnecting ? 'Подключаем машинку…' : 'Подключить машинку');
  $('recalibrate').hidden = !bandConnected || !calibrated || active || !!state.sync;
  $('command-line').hidden = !carConnected || !calibrated || active;
  const direction = state.command?.split(',')[0];
  setText('command', direction === 'F' ? 'вперёд' : direction === 'B' ? 'назад' : 'стоп');
  if (Number.isInteger(state.motor_power) && $('motor-power-control').hidden) {
    $('motor-power-control').hidden = false;
    $('motor-power').value = state.motor_power;
    setText('motor-power-value', `${state.motor_power} %`);
  }
  if (!bandConnected) {
    setText('eyes','Подключите повязку');
    button.dataset.action='open_connection';
    setText('toggle','Подключение');
  } else if (active) {
    setText('eyes',state.calibration_running?'Идет запись':'Следуйте подсказке');
    button.dataset.action='begin_block';
    setText('toggle',state.calibration_running?'Идет запись':'Начать блок');
  } else if (!calibrated || state.ready_for_pilot === false) {
    setText('eyes','Калибровка повязки');
    button.dataset.action='calibrate';
    setText('toggle',calibrated?'Повторить калибровку':'Начать калибровку');
  } else {
    setText('eyes',state.label===0?'По модели глаза открыты':state.label===1?'По модели глаза закрыты':'Ожидаем сигнал');
    button.dataset.action = 'toggle';
    button.disabled = !carConnected && !state.sync;
    setText('toggle', state.sync ? 'Выключить синхронизацию' : 'Включить синхронизацию');
  }
  const warning = calibrated && state.ready_for_pilot === false ? 'Ответы нестабильны. Рекомендуется откалибровать заново.' : '';
  const needsSignal = active && !state.calibration_running && !state.signal_good;
  setText('message', needsSignal ? `${state.message || ''} Дождитесь сигнала и контакта электродов.` : ([warning, state.message].filter(Boolean).join(' ') || 'Ожидаем данные'));
  setText('footer-band',bandConnected?'Повязка подключена':'Повязка не подключена');
  setText('footer-car',carConnected?'Машинка подключена':'Машинка не подключена');
  setText('footer-sync',calibrated ? (state.sync?'Синхронизация включена':'Синхронизация выключена') : '');
  setText('log-path',state.log||'—');
  const metrics=$('metrics');
  for(const ch of channels){
    let node=document.getElementById('metric-'+ch);
    if(!node){node=document.createElement('article');node.className='metric';node.id='metric-'+ch;const h=document.createElement('h3'), val=document.createElement('div'), p=document.createElement('p');h.textContent=ch;val.className='metric-value';node.append(h,val,p);metrics.append(node);}
    const sensor=(state.sensors||{})[ch]||{};
    node.children[1].textContent=sensor.alpha==null?'—':`${sensor.alpha} мкВ²`;
    node.children[2].textContent=sensor.contact==null?'Контакт: ожидаем':`Контакт: ${sensor.contact} кОм`;
  }
  const now = window.performance.now();
  if (now - lastChartSample >= CHART_SAMPLE_MS) {
    lastChartSample = now;
    const values = channels.map(ch => state.sensors?.[ch]?.alpha ?? null);
    if (values.some(Number.isFinite)) {
      history.push(values);
      if (history.length > 60) history.shift();
    }
    if (activeTab === 'signal') drawChart();
  }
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
function markUnavailable(message){wasConnected=false;setConnection(true);$('toggle').disabled=true;setText('toggle','Связь потеряна');for(const ch of channels){const node=$('metric-'+ch);if(node){node.children[1].textContent='—';node.children[2].textContent='Контакт: ожидаем';}}setText('status-text','Связь потеряна');setText('eyes','Ожидаем сигнал');setText('command','неизвестно');setText('footer-sync','Состояние неизвестно');if(message!==lastError){lastError=message;showError(message);}}
function setConnection(open){const panel=$('connection');if(!open && panel.contains(document.activeElement))$('connection-toggle').focus();panel.hidden=!open;$('connection-toggle').setAttribute('aria-expanded',String(open));}
$('connection-toggle').addEventListener('click',()=>setConnection($('connection').hidden));
$('notice-dismiss').addEventListener('click',()=>{$('notification').hidden=true;});
async function call(name, value) {
  if (name === 'open_connection' || name === 'choose_car') {
    setConnection(true);
    if (name === 'choose_car') {
      const car = $('car');
      const target = car.options.length > 1 ? car : $('connection').querySelector('[data-action="scan"]');
      target.focus();
    }
    $('connection').scrollIntoView({behavior:'smooth'});
    return;
  }
  if (!bridge) {
    showError('Приложение еще запускается');
    return;
  }
  try {
    const result = await bridge.action(name, value);
    if (!result.ok) showError(result.error);
    await poll();
  } catch (e) {
    showError(`Ошибка: ${e.message}`);
  }
}
let polling=false;
async function poll(){if(!bridge||polling)return;polling=true;try{update(await bridge.get_state());}catch(e){markUnavailable('Связь с приложением потеряна');}finally{polling=false;}}
document.querySelectorAll('[data-action]').forEach(button=>button.addEventListener('click',()=>call(button.dataset.action)));
$('band').addEventListener('change',e=>call('select_band',e.target.value));$('car').addEventListener('change',e=>call('select_car',e.target.value));
const motorPower = $('motor-power');
motorPower.addEventListener('input', () => setText('motor-power-value', `${motorPower.value} %`));
motorPower.addEventListener('change', () => call('set_motor_power', motorPower.valueAsNumber));
document.querySelectorAll('[data-tab]').forEach(tab=>tab.addEventListener('click',()=>{activeTab=tab.dataset.tab;document.querySelectorAll('[data-tab]').forEach(t=>{const selected=t===tab;t.classList.toggle('active',selected);t.setAttribute('aria-selected',selected);});$('control').hidden=activeTab!=='control';$('signal').hidden=activeTab!=='signal';if(activeTab==='signal')drawChart();}));
window.addEventListener('resize',()=>{if(activeTab==='signal')drawChart();});
function start(api){if(bridge)return;bridge=api;poll();setInterval(poll, STATE_POLL_MS);}
if(window.pywebview?.api)start(window.pywebview.api);else window.addEventListener('pywebviewready',()=>start(window.pywebview.api));
