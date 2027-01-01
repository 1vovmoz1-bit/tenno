'use strict';
/** Read-only EE.log watcher. Never sends chat text to disk or over network. */
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {EventEmitter} = require('node:events');

const EE_LOG = path.join(process.env.LOCALAPPDATA || path.join(os.homedir(),'AppData','Local'), 'Warframe', 'EE.log');
const FROM = /@From\s+\[?([A-Za-z0-9_.#-]{2,40})\]?[\ue000-\uf8ff]*\s*(?:\[[^\]\n]{1,24}\]\s*)?:/i;
const TRADE = /\bwant\s+to\s+(?:buy|sell)\s*:?\s*(.+?)\s+for\s+(\d{1,7})\s+platinum\b/i;
const TRADE_RU = /(?:хочу\s+купить|хочу\s+продать)\s*:\s*(.+?)\s+за\s+(\d{1,7})\s+платин(?:ы|у)?/i;
const IRC_FROM = /\bIRC\s+in:\s*\[?([A-Za-z0-9_.#-]{2,40})\]?\s*:/i;
const MARKER = '(warframe.market)';
const ENTRY = /^\s*(?:\d{2,}(?:\.\d+)?\s+|\[\d{2}:\d{2}:\d{2}|IRC\s+(?:out|in):|@(?:From|To)\b)/i;

function incoming(line) {
  if (!line.toLowerCase().includes(MARKER) || /\bIRC\s+out:|@To\s|ChatRedux::AddTab:/i.test(line)) return null;
  if (line.match(/@From\s|\bIRC\s+in:/gi)?.length !== 1) return null;
  const from = FROM.exec(line) || IRC_FROM.exec(line);
  if (!from || /^(?:region|recruiting|trade|clan|alliance|squad|general|friends|private|global|council|relay)$/i.test(from[1])) return null;
  const body = line.slice(from.index + from[0].length);
  if (!body.toLowerCase().includes(MARKER)) return null;
  const offer = body.slice(0,body.toLowerCase().indexOf(MARKER));
  const detail = TRADE.exec(offer) || TRADE_RU.exec(offer);
  return {sender:from[1], item:detail ? detail[1].replace(/^[\s"'\[]+|[\s"'\]]+$/g,'').slice(0,140):null,
          price:detail ? Number(detail[2]):null, timestamp:new Date().toISOString()};
}

class TradeLogWatcher extends EventEmitter {
  constructor(file=EE_LOG, {interval=1200, clock=()=>Date.now()}={}) {
    super();this.file=file;this.interval=interval;this.clock=clock;
    this.position=null;this.fileId='';this.partial='';this.pending='';this.cooldowns=new Map();
    this.timer=null;this.busy=false;this.lastStatus='Проверка EE.log не запускалась';
    this.counts={lines:0, wfm:0, incoming:0};
  }
  status() {return {file:this.file,exists:fs.existsSync(this.file), state:this.lastStatus, ...this.counts};}
  start() {
    if (this.timer) return;
    this.poll();
    this.timer=setInterval(()=>this.poll(),this.interval);
    this.timer.unref?.();
  }
  stop(){if(this.timer){clearInterval(this.timer);this.timer=null;}}
  _status(state){if(this.lastStatus!==state){this.lastStatus=state;this.emit('status',this.status());}}
  poll(){
    if (this.busy) return;
    this.busy=true;
    try{
      let st;
      try{st=fs.statSync(this.file);}catch{this.position=null;this.partial='';this.pending='';this._status('EE.log не найден');return;}
      const id=`${st.dev}:${st.ino}`;
      if(this.position===null || this.fileId!==id || st.size<this.position){
        this.fileId=id;this.position=st.size;this.partial='';this.pending='';this._status('EE.log найден. Ждём новые сообщения');return;
      }
      if(st.size===this.position) return;
      const fd=fs.openSync(this.file,'r');
      try {
        // At most 1MB per tick; read further on the next tick.
        const n=Math.min(st.size-this.position,1024*1024);
        const buf=Buffer.alloc(n);
        const got=fs.readSync(fd,buf,0,n,this.position);
        this.position+=got;
        this._feed(this.partial + buf.subarray(0,got).toString('utf8'));
      }finally{fs.closeSync(fd);}
    }catch{this._status('Ошибка чтения EE.log');}
    finally{this.busy=false;}
  }
  _feed(data){
    const rows=data.split('\n');this.partial=rows.pop().slice(-10000);
    for(const raw of rows){
      const line=raw.replace(/\r$/,'');this.counts.lines++;
      if (/\bIRC\s+out:|@To\s|ChatRedux::AddTab:/i.test(line)){this.pending='';continue;}
      if(FROM.test(line)||IRC_FROM.test(line))this.pending=line.trim().slice(0,1400);
      else if(this.pending && !ENTRY.test(line))this.pending=(this.pending+' '+line.trim()).slice(0,1400);
      else this.pending='';
      if(line.toLowerCase().includes(MARKER))this.counts.wfm++;
      if(!this.pending || !this.pending.toLowerCase().includes(MARKER))continue;
      const value=incoming(this.pending);this.pending='';
      if(!value)continue;
      const key=`${value.sender.toLowerCase()}|${(value.item||'').toLowerCase()}|${value.price||0}`;
      const now=this.clock();
      if(now-(this.cooldowns.get(key)??-Infinity)<12000)continue;
      this.cooldowns.set(key,now);this.counts.incoming++;
      this.emit('trade',value);
    }
    if (rows.length) this._status(`EE.log читается · WFM-сообщений: ${this.counts.incoming}`);
  }
}
module.exports={EE_LOG, incoming,TradeLogWatcher};
