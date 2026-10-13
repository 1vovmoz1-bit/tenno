'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const ui=path.resolve(__dirname,'..');
const app=fs.readFileSync(path.join(ui,'src','App.svelte'),'utf8');
const css=fs.readFileSync(path.join(ui,'src','theme.css'),'utf8');
const timers=app.slice(app.indexOf('class="command-panel cycles-preview"'),app.indexOf("{:else if page==='Инвентарь'}"));
test('four transparent high-resolution cycle icons are bundled',()=>{
  const expected=['earth','cetus','vallis','cambion'];
  for(const key of expected){
    const data=fs.readFileSync(path.join(ui,'public','wukong','cycle-icons',`${key}.png`));
    assert.deepEqual([...data.subarray(0,8)],[137,80,78,71,13,10,26,10],key);
    assert.ok(data.length>1000,`${key} image is not empty`);
  }
  assert.match(app,/const cycleLocations=mainCycleNames;/);
  assert.match(fs.readFileSync(path.join(ui,'src','worldstate-view.mjs'),'utf8'),/key:'cetus',name:'Цетус'/);
  assert.match(app,/icon:`\.\/wukong\/cycle-icons\/\$\{location\.key\}\.png`/);
});
test('cycle icon layout uses real world state and retains timer updates',()=>{
  assert.match(timers,/each overviewCycles as cycle/);
  assert.match(timers,/class="cycle-icon" src=\{cycle.icon\}/);
  assert.match(timers,/cycleRemaining\(cycle\.expiry\)/);
  assert.match(timers,/worldStatus\(world,clockNow\)/);
  assert.match(css,/\.cycles-preview \.cycle-icon/);
  assert.match(app,/const secondTicker=setInterval\(\(\)=>\{clockNow=Math\.floor\(Date\.now\(\)\/1000\);\},1000\)/);
});
