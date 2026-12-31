import test from 'node:test';
import assert from 'node:assert/strict';
import {acquisitionPreview as paths, firstStep} from '../../electron_ui/src/features/farm-routes/preview.mjs';
import {goalFor} from '../../electron_ui/src/features/farm-routes/planner.mjs';

test('fish preview is independent of targets; purchasing needs positive evidence', () => {
  const fish={category:'Fish', sources:[{kind:'farm',mode:'Рыбалка'},{kind:'relic'}]};
  assert.deepEqual(paths(fish,'relic').modes.map(m=>m.key),['farm']);
  assert.equal(firstStep('farm', paths(fish).source),'Отправляйся на рыбалку');
  assert.equal(paths({...fish,tradable:true},'buy').picked.key,'buy');
  assert.equal(paths({...fish,market_id:'wfcd-exact'},'buy').picked.key,'buy');
  assert.equal(paths({sources:[]}).picked,undefined);
});

test('direct drop and craft coexist; unknown and expired openings never become instructions to open', () => {
  const goal={category:'Components',sources:[{kind:'farm',mode:'Выживание'},
    {kind:'relic',available:true,expires:10,conditions:[]}],recipe:{ingredients:[{id:'ore'}]}};
  assert.deepEqual(paths(goal).modes.map(m=>m.key),['farm','relic','craft']);
  assert.equal(paths(goal).picked.key,'farm');
  assert.equal(firstStep('relic',paths(goal,'relic').source),'Открой реликвию в разрыве');
  assert.equal(paths(goalFor(goal,1,10),'relic').picked.key,'farm');
  assert.equal(firstStep('relic',{kind:'relic',chance:null,available:null}),'Проверь запас реликвий и активный разрыв');
  assert.equal(paths({...goal,sources:[]},'farm').picked.key,'craft');
});

test('blocked and unknown phases never imply availability; a fresh purchase may be considered first', () => {
  const blocked={kind:'farm',phase:'Ночь',available:false}, possible={...blocked,available:null};
  assert.equal(firstStep('farm',blocked),'Дождись нужной фазы');
  assert.equal(firstStep('farm',possible),'Проверь фазу перед выходом');
  assert.equal(paths({sources:[blocked,possible]},'farm').source,possible);
  assert.equal(paths({sources:[blocked],price:{unit:4,stale:false}}).picked.key,'buy');
  assert.equal(firstStep('buy',null,{price:{stale:true}}),'Проверь цену у продавцов');
});
