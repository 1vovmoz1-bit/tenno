'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const os=require('node:os');
const path=require('node:path');
const logs=require('./worldstate-logs.cjs');

test('worldstate logs share the Python LOCALAPPDATA path',()=>{
  assert.equal(logs.location(logs.folder({LOCALAPPDATA:'C:\\Users\\Sample\\AppData\\Local'},'win32')),
    path.join('C:\\Users\\Sample\\AppData\\Local','TennoTrade','logs','worldstate.txt'));
});
test('safe event log is readable without leaking unapproved data',()=>{
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'tt-worldlog-'));
  try{
    const file=logs.location(dir);
    logs.append('world_ipc',{result:'failed',error_type:'timeout',token:'DANGEROUS\nTOKEN'},file);
    const text=logs.allText(file);
    assert.match(text,/electron_world_ipc/);
    assert.match(text,/result=failed/);
    assert.doesNotMatch(text,/DANGEROUS|token=/);
  }finally{fs.rmSync(dir,{recursive:true,force:true});}
});
test('UI diagnostic controls are exposed through narrowly-scoped IPC',()=>{
  const app=fs.readFileSync(path.join(__dirname,'../src/App.svelte'),'utf8');
  const preload=fs.readFileSync(path.join(__dirname,'preload.cjs'),'utf8');
  const main=fs.readFileSync(path.join(__dirname,'main.cjs'),'utf8');
  for(const name of ['copy','save','open']){
    assert.match(preload,new RegExp('diagnostics-'+name));
    assert.match(main,new RegExp("ipcMain.handle\\('diagnostics-"+name));
  }
  for(const button of ['Скопировать лог','Сохранить TXT','Открыть папку с логом'])assert.ok(app.includes(button));
  assert.match(app,/worldstate\.txt/);
});
