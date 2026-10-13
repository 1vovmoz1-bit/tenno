'use strict';
const {spawn} = require('node:child_process');
const {EventEmitter} = require('node:events');
const path = require('node:path');

// Serialize the IPC boundary as ASCII JSON. The packaged Python interpreter
// may choose a different Windows console code page for its redirected stdin.
// JSON.parse decodes escaped Unicode back to the original value.
function asciiJsonStringify(value) {
  return JSON.stringify(value).replace(/[^\x00-\x7F]/g,
    unit => '\\u' + unit.charCodeAt(0).toString(16).padStart(4, '0'));
}

class PythonEngine extends EventEmitter {
  constructor({root=path.resolve(__dirname,'..','..'),python=null,binary=null}={}) {
    super();this.root=root;this.python=python;this.binary=binary;
    this.proc=null;this.seq=0;this.buffer='';this.pending=new Map();this.ready=false;this.stderrTail='';
  }
  start(){
    if(this.proc)return;
    const bin=this.binary||this.python||process.env.TENNO_PYTHON||(process.platform==='win32'?'python':'python3');
    const cmd=process.platform==='win32' && bin==='py'?'py':bin;
    const args=this.binary?[]:cmd==='py'?['-3','-u','electron_bridge.py']:['-u','electron_bridge.py'];
    const p=spawn(cmd,args,{cwd:this.binary?path.dirname(this.binary):this.root,windowsHide:true,env:{...process.env,PYTHONIOENCODING:'utf-8',PYTHONUTF8:'1'},stdio:['pipe','pipe','pipe']});
    this.proc=p;this.stderrTail='';
    p.stdout.setEncoding('utf8');
    p.stdout.on('data',data=>this._read(data));
    // Assemble one useful diagnostic instead of flooding the bottom event pane
    // with each partial line of a Python traceback.
    p.stderr.on('data',chunk=>{this.stderrTail=(this.stderrTail+String(chunk)).slice(-5000);});
    p.on('error',e=>{this.emit('status','Ошибка запуска Python-моста: '+e.message);this._stop('Python не запущен');});
    p.on('exit',(code)=>{
      const last=(this.stderrTail.trim().split(/\r?\n/).filter(Boolean).at(-1)||'').slice(0,240);
      if(code!==0)this.emit('status','Python-мост завершился (код '+code+')'+(last?': '+last:''));
      this._stop(code===0?'Python-мост остановлен':'Python-мост недоступен: '+last);
    });
  }
  _read(data){
    this.buffer+=data;
    if(this.buffer.length>8_000_000){this.buffer='';this.emit('status','Слишком большой ответ моста');return;}
    let idx;
    while((idx=this.buffer.indexOf('\n'))>=0){
      const line=this.buffer.slice(0,idx);this.buffer=this.buffer.slice(idx+1);
      let value;try{value=JSON.parse(line);}catch{this.emit('status','Некорректный ответ Python');continue;}
      if(value.event){
        if(value.event==='ready')this.ready=true;
        this.emit('event',value);
      }else if(Number.isInteger(value.id)){
        const request=this.pending.get(value.id);
        if(!request)continue;
        clearTimeout(request.timer);this.pending.delete(value.id);
        if(value.ok)request.resolve(value.data);
        else request.reject(new Error(String(value.error||'Неизвестная ошибка').slice(0,600)));
      }
    }
  }
  request(command,args={},timeout=120000){
    if(!this.proc||!this.proc.stdin.writable)return Promise.reject(new Error('Python-мост недоступен'));
    if(typeof command!=='string'||command.length>50||typeof args!=='object'||args===null)return Promise.reject(new Error('Неверные параметры'));
    const id=++this.seq;
    return new Promise((resolve,reject)=>{
      const timer=setTimeout(()=>{this.pending.delete(id);reject(new Error('Превышено время ожидания. Перед повтором изменения WFM проверь состояние ордера на сайте.'));},timeout);
      this.pending.set(id,{timer,resolve,reject});
      this.proc.stdin.write(asciiJsonStringify({id,command,args})+'\n',err=>{
        if(err){clearTimeout(timer);this.pending.delete(id);reject(err);}
      });
    });
  }
  _stop(reason){
    this.ready=false;this.proc=null;
    for(const r of this.pending.values()){clearTimeout(r.timer);r.reject(new Error(reason));}
    this.pending.clear();
  }
  stop(){
    if(this.proc){const p=this.proc;this.proc=null;p.stdin.end();
      // This process is owned by Electron and is not allowed to linger.
      setTimeout(()=>{if(p.exitCode===null){try{p.kill();}catch{}}},1600).unref();}
    this._stop('Приложение закрывается');
  }
}
module.exports={PythonEngine,asciiJsonStringify};
