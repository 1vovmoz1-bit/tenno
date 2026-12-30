<script>
  import {catalogImage} from '../../catalog-search.mjs';
  import {collectionName} from '../collection-crafting/labels.mjs';

  import EquipmentSettings from './EquipmentSettings.svelte';
  import {formaPlan} from './equipment.mjs';
  let settings;
  let {gear, part, catalog, group, labels, equipment, onselect, onadd, onremove, onsetup, onpolarity}=$props();
  const item=$derived(catalog.get(gear.id));
  const title=$derived(item?collectionName(item):gear.id.split('/').at(-1));
  const forms=$derived(formaPlan(gear));
  const image=$derived(catalogImage(item?.image));
  const drain=$derived(gear.slots.some(s=>s.id)?part.drain:0);
  const known=$derived(Number.isInteger(gear.capacity) && gear.capacity>=0 && drain!=null);
  const total=$derived(gear.capacity+(part.bonus ?? 0));
  const over=$derived(known && drain>total);
  const fill=$derived(!known ? 0 : total===0 ? (over?100:0) : Math.min(100,100*drain/total));
  const hint=$derived(!known?'Для расчёта укажи исходную ёмкость и полярности занятых слотов.'
    :over?'Не хватает ёмкости · '+(drain-total):'Свободно · '+(total-drain));
</script>

<section class="passport" aria-label="Снаряжение и ёмкость">
  <div class="frame" aria-hidden="true">
    <div class="bezel">
      <div class="portrait" class:warframe={item?.category==='Warframes'}>
        {#key image}
          {#if image}<img src={image} alt="" onerror={e=>e.currentTarget.hidden=true}/>{/if}
          <span>◇</span>
        {/key}
      </div>
    </div>
    <svg viewBox="0 0 90 84" preserveAspectRatio="none">
      <path d="M7 25 7 15 16 6H31 M83 25V15L74 6H59 M7 57V69L16 78H31 M83 57V69L74 78H59"/>
      <path d="m1 42 4-8 3 8-3 8ZM89 42l-4-8-3 8 3 8Z" fill="#584632"/>
      <path d="M24 79h11l10-6 10 6h11l-10 2H34Z" fill="#332b1f"/>
      <path d="m45 74 5 5-5 4-5-4Z" fill="#8de5cc"/>
    </svg>
  </div>
  <div class="profile">
    <div class="top">
      <div class="picker" title={title+' · Выбрать снаряжение'}>
        <select aria-label="Снаряжение билда" value={group} onchange={e=>onselect(e.currentTarget.selectedIndex)}>
          {#each equipment as row,i}
            <option value={i}>{catalog.has(row.id)?collectionName(catalog.get(row.id)):'Исправить · '+row.id.split('/').at(-1)}</option>
          {/each}
        </select>
        <svg viewBox="0 0 16 16" aria-hidden="true"><path d="m2 5 6 6 6-6"/></svg>
      </div>
      <button class="add" onclick={onadd} title="Добавить снаряжение из библиотеки" aria-label="Добавить снаряжение">
        <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M10 4v12M4 10h12"/></svg>
        Снаряжение
      </button>
      <button class="remove" aria-label="Убрать снаряжение" title="Убрать снаряжение" onclick={onremove}>
        <svg viewBox="0 0 18 18" aria-hidden="true"><path d="m4 4 10 10M14 4 4 14"/></svg>
      </button>
    </div>
    <div class="condition" data-state={part.status}>
      <svg viewBox="0 0 18 18" aria-hidden="true">
        <path d="M9 1 17 9 9 17 1 9Z" fill="currentColor" fill-opacity=".12"/>
        {#if part.status==='ready'}<path d="m5.5 9 2.4 2.4 4.7-5"/>
        {:else}<path d="M9 5.5V10m0 2.4v.1"/>{/if}
      </svg>
      <span>{part.status==='ready' ? (item?.category==='Warframes'?'Варфрейм в наличии':'Снаряжение в наличии') : labels[part.status]}{#if part.stale} · цена устарела{:else if part.status==='missing'} · {part.platinum==null?'нет цены':part.platinum+' пл.'}{/if}</span>
      <span aria-hidden="true" class="engraving"></span>
    </div>
    <div class="capacity" class:over>
      <button class="adjust" aria-label="Настроить ёмкость" title={hint} onclick={()=>settings.show(false)}>
        Ёмкость <strong>{drain ?? '?'}</strong> /
        <b>{gear.capacity==null || (part.bonus==null && gear.slots.some(s=>s.id))?'?':total}</b>
      </button>
      <span class="meter" class:unknown={!known} role="img" aria-label={known?'Занято '+drain+' из '+total:'Ёмкость неизвестна'} title={hint}>
        <span class="charge" style:width={fill+'%'}></span>
      </span>
      <button class="forma adjust" aria-label="Настроить формы" title="Сравнить полярности и рассчитать Формы" onclick={()=>settings.show(true)}>
        <svg viewBox="0 0 20 20" aria-hidden="true">
          <path d="m10 1 8 4.5v9L10 19l-8-4.5v-9Z M2 5.5l8 4.6 8-4.6M10 10v9M6 3.3l8 4.6"/>
        </svg>
        Формы <b>{forms.total ?? '?'}</b>
      </button>
    </div>
  </div>
</section>
<EquipmentSettings bind:this={settings} {gear} {item} {part} {catalog} {onsetup} {onpolarity}/>

<style>
  .passport {
    /* Keep the same total height as the equipment row, gap and capacity editor. */
    flex:0 0 90.6px;min-width:0;margin-inline:-4px;box-sizing:border-box;
    display:grid;grid-template-columns:89px minmax(0,1fr);align-items:stretch;gap:14px;
    position:relative;isolation:isolate;padding:3px 13px 3px 4px;
    background:linear-gradient(108deg,#73604144,transparent 27%,#0b141934 65%,#263a3a80),
      linear-gradient(#1b3133c9,#0d2023ae 65%,#091619cb);
    border-block:1px solid #a68c59;border-inline:1px solid #675b41;border-radius:4px;
    box-shadow:inset 0 1px #e8d4a638,inset 0 -2px #030a0c,inset 0 0 0 3px #0e1a1bd9,inset 0 0 0 4px #aa915334;
  }
  .passport::before,.passport::after {
    content:"";position:absolute;inset:-1px 5px auto auto;width:64px;height:4px;pointer-events:none;
    background:linear-gradient(90deg,transparent,#a38a59 55%,#f6dda3 88%,#736041);
    clip-path:polygon(0 0,100% 0,92% 100%,38% 40%,24% 100%);
  }
  .passport::after {top:auto;bottom:-1px;transform:scaleY(-1)}
  .frame {position:relative;min-width:0;filter:drop-shadow(1px 2px 3px #000b)}
  .bezel,.portrait {
    position:absolute;inset:1px;clip-path:polygon(14% 0,86% 0,100% 15%,100% 84%,86% 100%,14% 100%,0 84%,0 15%);
  }
  .bezel {
    background:linear-gradient(132deg,#766039 4%,#ffe4a0 18%,#86653c 35%,#3d3326 48%,#debf80 69%,#665333 78%,#f7d596);
  }
  .portrait {inset:3px;overflow:clip;display:grid;place-items:center;
    background:radial-gradient(ellipse at 60% 48%,#45736b,#16302f 58%,#071314 88%);color:var(--gold);font-size:30px}
  .portrait img {position:absolute;width:100%;height:100%;inset:0;object-fit:contain;filter:drop-shadow(0 2px 3px #020909)}
  .portrait.warframe img {transform-origin:50% 0;transform:translate(-5%,-3%) scale(1.47)}
  .portrait img:not([hidden])+span {display:none}
  .portrait::after {content:"";position:absolute;inset:0;box-shadow:inset 0 0 9px #000b,inset 0 0 0 2px #091212ab}
  .frame svg {position:absolute;inset:0;width:100%;height:100%;stroke:#ead296;stroke-width:.8;fill:none}
  .profile {display:grid;grid-template-rows:32px 19px 27px;align-content:center;min-width:0}
  .top,.condition,.capacity,.adjust,.forma,button,.picker {display:flex;align-items:center}
  .profile svg {width:16px;height:16px;flex:none;fill:none;stroke:currentColor;stroke-width:1.55;stroke-linecap:round;stroke-linejoin:round}
  .top {gap:8px;min-width:0}
  .picker {max-width:100%;min-width:0;position:relative;gap:8px;margin-right:auto;color:#f2d394}
  .picker select,.profile button {
    border:0;background:transparent;box-shadow:none;padding:0;margin:0;
    font:inherit;min-width:0;min-height:0;color:inherit;border-radius:0;
  }
  .profile .picker select {appearance:none;display:block;cursor:pointer;min-width:0;max-width:100%;
    padding:1px 24px 2px 0;font:normal clamp(19px,4cqw,25px)/1.14 Georgia,"Times New Roman",serif;
    color:#f4d395;text-shadow:0 2px 4px #000b;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .picker select:hover {color:#ffeac0}
  .picker option {background:#102527;color:var(--paper);font:14px Manrope,"Segoe UI",sans-serif;text-shadow:none}
  .picker svg {position:absolute;right:2px;pointer-events:none;color:#d9b677}
  .profile :focus-visible {outline:1px solid var(--jade);outline-offset:1px}
  .profile .add,.profile .remove {cursor:pointer;flex:none;justify-content:center;height:27px;color:var(--gold)}
  .profile .add {gap:4px;padding:0 10px 0 7px;border:1px solid #a48753aa;font-size:12px;
    border-radius:2px 8px 2px 8px;background:linear-gradient(#ad915421,#4f452815);box-shadow:inset 0 1px #ffe3b426,0 1px 2px #0008}
  .profile .remove {width:22px;color:#c1b399}
  .profile .add:hover {background:#ad94533b;color:#ffebbe}
  .profile .remove:hover {color:#ffb598}
  .condition {gap:6px;color:var(--dim);font-size:12px;font-weight:600;white-space:nowrap}
  .condition[data-state=ready] {color:var(--jade)}
  .condition[data-state=missing] {color:#ffa98a}
  .condition svg {width:14px;height:14px}
  .engraving {position:relative;flex:1;margin:0 6px 0 5px;height:1px;
    background:linear-gradient(90deg,#d4b7757a,#99825a66 70%,#dec58f96);box-shadow:0 1px #010707}
  .engraving::after {content:"";position:absolute;right:0;top:-2px;width:5px;height:5px;transform:rotate(45deg);
    box-shadow:0 0 0 1px #b69a60;background:#21483e}
  .capacity {gap:11px;white-space:nowrap;color:var(--dim);font-size:12px;font-variant-numeric:tabular-nums}
  .adjust,.forma {gap:5px}
  strong {color:var(--jade);font-size:14px}
  .capacity .adjust {color:var(--paper);font:inherit;white-space:nowrap;border:1px solid #a48d5d69;border-radius:3px 6px;
    background:#091b1e;padding:2px 6px;min-height:23px;cursor:pointer}
  .capacity .adjust:hover {border-color:var(--jade)}
  .meter {position:relative;height:9px;min-width:12px;flex:1;box-sizing:border-box;
    padding:1px;border-radius:2px;background:#030a0c;box-shadow:0 1px #d2bf8555,0 -1px #030709,inset 0 0 0 1px #182f30}
  .charge {display:block;height:100%;background:linear-gradient(#99e6cc,#53b699 45%,#328677);box-shadow:0 0 6px #55c5a955}
  .meter::after {content:"";position:absolute;inset:1px;background:repeating-linear-gradient(90deg,transparent 0 calc(10% - 1px),#082128ac calc(10% - 1px) 10%)}
  .meter.unknown {background:repeating-linear-gradient(120deg,#101f22 0 4px,#36494b 4px 5px)}
  .over strong {color:#ffa88c}
  .over .charge {background:linear-gradient(#ffc8a7,#b35436);box-shadow:0 0 4px #e1705266}
  .forma b,.forma svg {color:var(--gold)}
  @supports (appearance:base-select) {
    .profile .picker select,.picker select::picker(select) {appearance:base-select}
    .picker select::picker-icon {display:none}
    .picker select::picker(select) {width:max-content;max-width: min(460px,85vw);padding:4px;border:1px solid #a48854;
      border-radius:3px;color:var(--paper);background:#102527;box-shadow:0 8px 20px #000a}
    .picker option {padding:8px 12px;overflow-wrap:anywhere;white-space:normal}
    .picker option:checked {color:var(--jade)}
    .picker option:hover,.picker option:focus {background:#26443f}
  }
  @container (max-width:510px) {
    .passport {flex-basis:89px;grid-template-columns:79px minmax(0,1fr);gap:9px;padding-right:9px}
    .top,.capacity {gap:5px}
    .profile .add {padding:0 6px 0 4px;font-size:11px;gap:1px}
    .profile .remove {width:18px}
    .profile .picker select {padding-right:18px;font-size:19px}
    .picker svg {width:13px}
    .capacity {font-size:11.5px}
    .adjust,.forma {gap:4px}
    .capacity .adjust {padding:1px 3px}
    .forma svg {width:14px}
  }
</style>
