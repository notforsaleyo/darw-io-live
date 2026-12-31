// Drive the browser message handlers with synthetic draw.io events. No browser control.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const sent = [], events = {}, fields = {};
const frame = {contentWindow:{postMessage:msg=>sent.push(JSON.parse(msg))}};
let clock, doc='empty', rev='1', want='', supplied='';
const ctx = {
  crypto:{randomUUID:()=>'tab'}, location:{search:''}, URLSearchParams,AbortSignal,Option:class{},
  document:{getElementById:id=>id==='editor'?frame:(fields[id]??={dataset:{},replaceChildren(){}})},
  window:{addEventListener:(e,fn)=>events[e]=fn},
  setTimeout(){},clearTimeout(){},setInterval:fn=>clock=fn,
  fetch: async (url,opt)=>{
    const req=JSON.parse(opt.body);
    assert.equal(opt.headers['X-Canvas'],'1');
    const response=(data,status=200)=>Response.json(data,{status});
    switch(req.action){

      case 'poll':return response(req.revision===rev?{revision:rev,view:"one",filename:"test.drawio",preview:want}:{revision:rev,view:"one",filename:"test.drawio",xml:doc});
      case 'save':return response({revision:rev,view:"one",filename:"test.drawio",filename:'test.drawio',view:'one',dirty:false});
      case 'update':
        if(req.revision!==rev)return response({error:'conflict'},409);
        doc=req.xml;rev=String(Number(rev)+1);return response({revision:rev,view:'one',filename:'test.drawio',dirty:true});
      case 'supply':supplied=req.png;return response({ok:true});
      default:throw new Error('unexpected action');
    }
  }
};
vm.runInNewContext(fs.readFileSync('drawio_live/sync.js','utf8'),ctx);
async function message(event,params={},origin='https://embed.diagrams.net'){
  events.message({origin,source:frame.contentWindow,data:JSON.stringify({event,...params})});
  await new Promise(setImmediate);
}
(async()=>{
  await message('init',{},'https://invalid.example');
  assert.equal(sent.length,0);
  await message('init');
  assert.equal(sent[0].action,'load');
  assert.equal(sent[0].autosave,1);
  await message('load');
  await message('autosave',{xml:'browser'});
  assert.equal(doc,'browser');
  doc='browser + agent';rev='3';
  await clock();
  assert.equal(sent.at(-1).action,'merge');
  assert.equal(sent.at(-1).xml,doc);
  await message('merge',{error:null});
  assert.equal(fields.status.dataset.ok,'true');
  want='request';await clock();
  assert.equal(sent.at(-1).action,'export');
  await message('export',{message:sent.at(-1),data:'data:image/png;base64,iVBORw=='});
  assert.equal(supplied,'iVBORw==');
  rev='4';await message('autosave',{xml:'unmerged'});
  assert.equal(doc,'browser + agent');
  assert.equal(fields.warning.hidden,false);
  console.log('PASS: origin checks, load, autosave, remote merge, preview and conflict handling');
})().catch(e=>{console.error(e);process.exitCode=1});
