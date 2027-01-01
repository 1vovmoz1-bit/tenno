// Offline ID/socket mapping: Arsenyx ea1ab1f00e868a3c2caf80af66dbee54186e15f6. See THIRD_PARTY_NOTICES.
import ids from './overframe-ids.json' with {type:'json'};
import {indexIds,resolveId} from './model.mjs';
const mapped={0:'none',1:'madurai',2:'vazarin',3:'naramon',4:'zenurik',5:'penjaga',8:'umbra',9:'universal'};
const fail=()=>{throw Error('Не удалось однозначно восстановить слоты из ссылки Copy Overframe. Черновик не изменён.');};
const whole=(v,max)=>Number.isInteger(v)&&v>=0&&v<=max;
export function fromCopy(raw,catalog){
  if(typeof raw!=='string'||raw.length>65536)fail();
  const {copy,title,formas=null}=JSON.parse(raw);
  if(typeof copy!=='string'||copy.length>16384||typeof title!=='string'||title.length>200||
    (formas!==null&&!whole(formas,999)))fail();
  const m=copy.match(/^https:\/\/(?:www\.)?overframe\.gg\/build\/new\/([1-9]\d{0,11})(?:\/[\w-]+)?\/?\?bs=([^&#\s]+)$/i);
  if(!m)fail();
  const encoded=decodeURIComponent(m[2]);
  if(!/^[A-Za-z0-9+/_-]+={0,2}$/.test(encoded))fail();
  const payload=JSON.parse(atob(encoded.replaceAll('-','+').replaceAll('_','/')));
  if(!Array.isArray(payload)||payload.length<5||payload.length>6)fail();
  const [v,ref,rank,boost,rows,ability]=payload;
  const id=Object.hasOwn(ids,ref)?ids[ref]:null;
  const gear=catalog.get(id)??(id&&catalog.get(resolveId(id,indexIds(catalog.values()))));
  if(v!==1||!whole(ref,999999999)||ref!==Number(m[1])||!whole(rank,40)||!whole(boost,1)||
    gear?.kind!=='equipment'||!Array.isArray(gear.sockets)||!Array.isArray(rows))fail();
  const special=gear.sockets;
  const normal=Array.from({length:8},(_,i)=>'normal-'+i);
  // Only layouts whose ordering is known. Do not silently drop extra sockets.
  const layout=special.join(',')==='normal,normal'?[...normal,'normal-8','normal-9'].reverse():
    ['aura,exilus','exilus','stance,exilus'].includes(special.join(','))?[...normal.reverse(),...special]:null;
  if(!layout||rows.length<layout.length||rows.length>layout.length+2)fail();
  const slots=[],notes=[];
  rows.forEach((tuple,i)=>{
    if(!Array.isArray(tuple)||tuple.length!==3)fail();
    const [mod,r,p]=tuple;
    if(!whole(mod,999999999)||!whole(r,15)||!whole(p,255)||(!mod&&r!==0))fail();
    const asset=mod&&Object.hasOwn(ids,mod)?ids[mod]:'';
    if(i>=layout.length){
      if(mod)notes.push('Мистификатор '+(i-layout.length+1)+' · '+(asset||'Overframe #'+mod)+' · ранг '+r);
      return;
    }
    if(mod&&!asset)throw Error('Нет локального соответствия моду Overframe #'+mod+'. Черновик не изменён.');
    const known=Object.hasOwn(mapped,p);
    if(!known)notes.push('Ячейка '+layout[i]+' · полярность Overframe #'+p+' не подтверждена.');
    slots.push({slot:layout[i],id:asset,rank:r,p:known?mapped[p]:null});
  });
  if(ability!=null){
    if(!Array.isArray(ability)||ability.length!==2||!whole(ability[0],3)||!whole(ability[1],999999999))fail();
    notes.push('Helminth · ячейка '+(ability[0]+1)+' · Overframe #'+ability[1]);
  }
  if(formas!==null)notes.push('Форм в опубликованном билде: '+formas+'. Личные формы не подтверждены.');
  return {id:gear.id,name:title||gear.name_ru||gear.name_en,slots,rank,boosted:boost===1,forma:null,notes};
}
