import test from 'node:test';
import assert from 'node:assert/strict';
import {previewController,previewTarget,popupPosition,previewArtwork} from '../../electron_ui/src/features/build-completeness/mod-preview.mjs';

function fixture(){
  let time=0,id=0;const jobs=new Map(),values=[];
  const ctl=previewController(v=>values.push(v?.name??null),(cb,ms)=>{jobs.set(++id,{cb,at:time+ms});return id;},n=>jobs.delete(n));
  const advance=ms=>{time+=ms;for(const [k,v] of jobs)if(v.at<=time){jobs.delete(k);v.cb();}};
  const button=(name,keyboard=false)=>{
    const node=new EventTarget();node.isConnected=true;node.matches=()=>keyboard;
    const target=previewTarget(ctl)(node,{key:name,read:()=>({name})});
    return {send:t=>node.dispatchEvent(new Event(t)),...target,node};
  };
  return {advance,values,button,ctl};
}

test('only the current hovered card opens after 1000ms; leaving hides immediately without changing selection',()=>{
  const {advance,values,button}=fixture(),a=button('A'),b=button('B');
  a.send('pointerenter');advance(700);a.send('pointerleave');b.send('pointerenter');advance(999);
  assert.deepEqual(values,[]);advance(1);assert.deepEqual(values,['B']);a.send('pointerleave');b.send('pointerleave');
  assert.deepEqual(values,['B',null]);advance(2000);assert.deepEqual(values,['B',null]);
});
test('drag, cancellation, removed card and changed slot cancel pending previews',()=>{
  const {advance,values,button}=fixture(),a=button('A');
  for(const name of ['dragstart','pointercancel','pointerdown','blur']){
    a.send('pointerenter');advance(500);a.send(name);advance(501);assert.deepEqual(values,[]);
  }
  a.send('pointerenter');a.update({key:'B',read:()=>({name:'B'})});advance(1500);assert.deepEqual(values,[]);
  a.send('pointerenter');a.destroy();advance(1500);assert.deepEqual(values,[]);
});
test('keyboard focus shows description, blur and Escape controller dismissal release it',()=>{
  const {advance,values,button,ctl}=fixture(),a=button('A',true);
  a.send('focus');assert.deepEqual(values,['A']);ctl.clear();assert.deepEqual(values,['A',null]);
  a.send('focus');a.send('blur');advance(1000);assert.deepEqual(values,['A',null,'A',null]);
});
test('preview stays inside corners and off the trigger when there is room',()=>{
  for(const [x,y] of [[0,0],[1040,640],[540,330],[5,610]]){
    const a={left:x,right:x+30,top:y,height:32},p=popupPosition(a,410,320,1080,680);
    assert.ok(p.left>=7&&p.left+410<=1073&&p.top>=7&&p.top+320<=673);
    assert.ok(p.left>=a.right||p.left+410<=a.left);
  }
});

test('reuse the loaded source bitmap, accept a late load, and detach on popup close',()=>{
  const image=new EventTarget();
  image.naturalWidth=image.naturalHeight=0;
  let draws=[];
  const canvas={hidden:false,width:300,height:150,getContext:()=>({drawImage:(...a)=>draws.push(a)})};
  const action=previewArtwork(canvas,image);
  assert.equal(canvas.hidden,true);
  assert.deepEqual(draws,[]);
  Object.assign(image,{naturalWidth:512,naturalHeight:256});
  image.dispatchEvent(new Event('load'));
  assert.equal(canvas.hidden,false);
  assert.deepEqual(draws,[[image,0,0,512,256]]);
  image.dispatchEvent(new Event('error'));
  assert.equal(canvas.hidden,true);
  action.destroy();
  assert.equal(canvas.width,1);
  image.dispatchEvent(new Event('load'));
  assert.equal(draws.length,1);
});
