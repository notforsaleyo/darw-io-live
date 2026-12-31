'use strict';
const $ = id => document.getElementById(id);
const frame = $('editor'), out = $('status');
const origin = 'https://embed.diagrams.net';
let view = '', filename = '', dirty = false, saving = false, saveRequested = false;
let revision = '', current = '', pending = '', busy = false, ready = false;
let applying = null, stopped = false, waitTimer, initial = true, offline = false;
let rendering = null;

function status(text, ok=false) {
  out.textContent = text;
  out.dataset.ok = String(ok);
}
const send = data => frame.contentWindow.postMessage(JSON.stringify(data), origin);

async function api(action, params = {}) {
  const res = await fetch('/api', {
    method:'POST', headers:{'X-Canvas':'1','Content-Type':'application/json'},
    body:JSON.stringify({action, ...params}), signal:AbortSignal.timeout(10000)
  });
  const result = await res.json();
  if (!res.ok) throw Object.assign(new Error(result.error), {code:res.status});
  return result;
}

function reflect(result) {
  filename = result.filename || '';
  dirty = result.dirty;
  $('name').textContent = filename || '제목 없음';
  document.title = $('name').textContent+' · draw.io Live';
  $('save').disabled = !filename;
  status(dirty ? '동기화됨 · 저장 전' : '동기화됨',true);
}

function pause(reason) {
  stopped = true;
  clearTimeout(waitTimer);
  $('warning').hidden = false;
  $('reason').textContent = reason;
  status('동기화 일시 정지');
}

function apply(result) {
  applying = result;
  status('그림 반영 중');
  const load = {action:'load',xml:result.xml,autosave:1,modified:0,fit:1,maxFitScale:1.2};
  send(view && view === result.view ? {action:'merge',xml:result.xml} : load);
  waitTimer = setTimeout(() => pause('편집기 응답을 받지 못했습니다.'), 18000);
}

function finish() {
  clearTimeout(waitTimer);
  revision = applying.revision;
  current = pending || applying.xml;
  view = applying.view;
  reflect(applying);
  applying = null;
  $('download').disabled = false;
  if (initial) initial = false;
  else send({action:'status',message:'',modified:false});
  sync();
}

function requestImage(key) {
  rendering = {key, revision};
  send({action:'export',format:'png',currentPage:true,border:15,grid:false,
        width:1400,background:'#ffffff',liveKey:key});
  setTimeout(() => { if (rendering?.key === key) rendering = null; }, 8500);
}

async function sync() {
  if (busy || !ready || applying || stopped || saving) return;
  busy = true;
  const xml = pending;
  try {
    if (xml) {
      const saved = await api('update', {revision,xml});
      revision = saved.revision;
      if (pending === xml) {
        pending = '';
        reflect(saved);
        send({action:'status',message:'',modified:false});
      }
    } else if (saveRequested && filename) {
      saveRequested = false;
      saving = true;
      try {
        const saved = await api('save', {revision});
        revision = saved.revision;
        reflect(saved);
        status('저장됨',true);
      } finally { saving = false; }
    } else {
      const state = await api('poll', {revision});
      if (!pending) {
        if (state.xml) apply(state);
        else {
          if (offline || filename !== (state.filename || '') || dirty !== state.dirty) reflect(state);
          if (state.preview && !rendering) requestImage(state.preview);
        }
      }
    }
    offline = false;
  } catch (e) {
    if (e.code === 409) {
      pause('다른 변경과 겹쳤습니다. 현재 수정본을 다운로드한 뒤 다시 열 수 있습니다.');
    } else if (e.code === 400 || e.code === 403) {
      pause('저장할 수 없습니다. ' + e.message);
    } else {
      offline = true;
      status('호스트 연결 재시도 중');
    }
  } finally {
    busy = false;
    if (saveRequested && !offline && !stopped && !applying && filename) sync();
  }
}

window.addEventListener('message', e => {
  if (e.origin !== origin || e.source !== frame.contentWindow) return;
  let msg;
  try { msg = typeof e.data === 'string' ? JSON.parse(e.data) : e.data; } catch { return; }
  if (!msg) return;
  if (msg.event === 'init') {
    if (pending) return pause('편집기가 다시 시작되어 저장되지 않은 수정본이 있습니다.');
    ready = true;
    revision = '';
    sync();
  } else if (applying && ['load','merge'].includes(msg.event)) {
    if (msg.error) return pause('그림을 반영할 수 없습니다. 최신본을 다시 열어 주세요.');
    finish();
  } else if ((msg.event === 'autosave' || msg.event === 'save') && msg.xml) {
    current = pending = msg.xml;
    $('download').disabled = false;
    if (applying) return pause('다른 수정을 반영하는 중에 편집이 겹쳤습니다.');
    if (msg.event === 'save' && filename) saveRequested = true;
    if (!stopped) { status('동기화 중'); sync(); }
  } else if (msg.event === 'export' && rendering && msg.message?.liveKey === rendering.key) {
    const job = rendering;
    rendering = null;
    if (!pending && !applying && revision === job.revision) {
      const png = msg.data?.startsWith('data:image/png;base64,') ? msg.data.split(',')[1] : '';
      api('supply', {revision,preview:job.key,png}).catch(() => {});
    }
  }
});

$('save').onclick = () => { if (filename) {saveRequested=true;sync();} };
$('reload').onclick = () => location.reload();
$('download').onclick = () => {
  const a = document.createElement('a');
  a.download = filename || 'drawing.drawio';
  a.href = URL.createObjectURL(new Blob([current],{type:'application/xml'}));
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href),5000);
};
window.addEventListener('beforeunload',e=>{ if (pending || saving || saveRequested) {e.preventDefault();e.returnValue='';} });
frame.src = origin+'/?embed=1&proto=json&spin=1&libraries=1&noExitBtn=1&noSaveBtn=1&saveAndExit=0&lang=ko&dark=auto&stealth=1';
setInterval(sync,600);
setTimeout(()=>{if(!ready)status('draw.io 연결을 확인해 주세요');},18000);
