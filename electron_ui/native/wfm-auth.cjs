'use strict';
/** Local Electron cookie session for WFM. Tokens never enter renderer or logs. */
const {createHash}=require('node:crypto');
const SIGNIN_URL='https://warframe.market/auth/signin';
const WFM_PARTITION='persist:tenno-wfm-login';
const TRUSTED_HOSTS=new Set(['warframe.market','www.warframe.market','steamcommunity.com','www.steamcommunity.com']);
const COOKIE_HOSTS=new Set(['warframe.market','www.warframe.market']);

function isTrustedLoginUrl(value){
  try{
    const parsed=new URL(value);
    return parsed.protocol==='https:' && TRUSTED_HOSTS.has(parsed.hostname);
  }catch{return false;}
}
function isWfmCookie(cookie){
  if(!cookie || cookie.name!=='JWT' || typeof cookie.value!=='string')return false;
  const host=String(cookie.domain||'').replace(/^\./,'').toLowerCase();
  if(cookie.expirationDate && cookie.expirationDate<=Date.now()/1000)return false;
  return COOKIE_HOSTS.has(host) && !!cookie.value && cookie.value.length<=8192 && !/\s/.test(cookie.value);
}
function findWfmJwt(records){
  const record=Array.isArray(records)?records.find(isWfmCookie):null;
  return record?record.value:null;
}
async function readWfmCookies(cookieStore){
  const [plain,www]=await Promise.all([
    cookieStore.get({url:'https://warframe.market',name:'JWT'}),
    cookieStore.get({url:'https://www.warframe.market',name:'JWT'})
  ]);
  // Use only WFM cookie identities; do not read or forward Steam credentials.
  return [...plain,...www];
}
function isAnonymousResponse(message){return /(?:\bHTTP\s*401\b|не подтвердил вход)/i.test(String(message||''));}

/** No retries for rejected anonymous JWTs until the cookie changes. */
class WfmAuthSession{
  constructor({readCookies,verify}){
    this.readCookies=readCookies;
    this.verify=verify;
    this.accepted='';this.rejected=new Set();this.pending=null;this.generation=0;
    this.lastState=null;
  }
  async connect({force=false}={}){
    // A new signed-in cookie may arrive while the anonymous one is being
    // checked. Always re-read after that check, rather than losing the event.
    if(this.pending){await this.pending;return this.connect({force});}
    const generation=this.generation;
    const work=async()=>{
      let records;
      try{records=await this.readCookies();}
      catch{return {kind:'error',reason:'cookies'};}
      if(generation!==this.generation)return {kind:'cancelled'};
      // Site migrations can leave an anonymous JWT on one WFM host and a
      // signed-in JWT on another. Try each distinct WFM-only token once.
      const tokens=[...new Set((Array.isArray(records)?records:[])
        .filter(isWfmCookie).map(cookie=>cookie.value))].slice(0,3);
      if(!tokens.length)return {kind:'missing'};
      for(const token of tokens){
        const fingerprint=createHash('sha256').update(token).digest('hex');
        if(fingerprint===this.accepted)return {kind:'connected',state:this.lastState,restored:true};
        if(this.rejected.has(fingerprint) && !force)continue;
        try{
          const state=await this.verify(token);
          if(generation!==this.generation)return {kind:'cancelled'};
          if(!state || !state.connected)throw new Error('WFM не подтвердил вход');
          this.accepted=fingerprint;this.rejected.clear();this.lastState=state;
          return {kind:'connected',state,restored:false};
        }catch(error){
          if(generation!==this.generation)return {kind:'cancelled'};
          if(isAnonymousResponse(error?.message)){
            this.rejected.add(fingerprint);
            continue;
          }
          return {kind:'error',reason:'network'};
        }
      }
      return {kind:'waiting'};
    };
    this.pending=work();
    try{return await this.pending;}finally{this.pending=null;}
  }
  async invalidate(){
    this.generation++;
    if(this.pending)await this.pending;
    this.accepted='';this.rejected.clear();this.lastState=null;
  }
}
module.exports={SIGNIN_URL,WFM_PARTITION,isTrustedLoginUrl,isWfmCookie,findWfmJwt,readWfmCookies,isAnonymousResponse,WfmAuthSession};
