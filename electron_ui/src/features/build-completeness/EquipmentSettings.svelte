<script>
  import {collectionName} from '../collection-crafting/labels.mjs';
  import PolarityPicker from './PolarityPicker.svelte';
  import {catalogImage} from '../../catalog-search.mjs';
  import {socketAt} from './model.mjs';
  import {rankLimit,unlockedRank,formaPlan,cellStatus} from './equipment.mjs';

  let {gear,item,part,catalog,onsetup,onpolarity}=$props();
  let dialog, body, forms=$state(false);
  const limit=$derived(rankLimit(item));
  const cap=$derived(unlockedRank(gear,item));
  const plan=$derived(formaPlan(gear));
  const booster=$derived(['Warframes','Companions'].includes(item?.group)?'Реактор Орокин':'Катализатор Орокин');
  const bonus=$derived(part.bonus ?? (gear.slots.some(s=>s.id)?null:0));
  const total=$derived(gear.capacity!=null && bonus!=null?gear.capacity+bonus:null);
  const slots=$derived(8+(item?.sockets?.length ?? 0));
  const image=$derived(catalogImage(item?.image));
  const types={aura:'Аура',stance:'Стойка',exilus:'Эксилус',normal:'Доп. слот'};
  const results={empty:['—','Свободно'],unknown:['?','Недостаточно данных'],match:['✓','Совпадает'],change:['+1','Одна Форма']};
  const fields=[['original','Сейчас'],['polarity','В билде']];
  export function show(editForms) {
    forms=editForms;
    dialog.showModal();
    body.scrollTop=0;
  }
</script>

{#snippet number(label,key,max)}
  <label>{label}
    <select value={gear.setup?.[key] ?? ''} onchange={e=>onsetup(key,e.currentTarget.value===''?null:Number(e.currentTarget.value))}>
      <option value="">Не указан</option>
      {#each Array(max+1) as _,n}
        <option value={n}>{key==='mastery' && n>30 ? 'Легендарный '+(n-30) : n}</option>
      {/each}
    </select>
  </label>
{/snippet}

<!-- svelte-ignore a11y_no_redundant_roles (workspace wheel routing) -->
<dialog bind:this={dialog} role="dialog" aria-label="Настройки снаряжения">
  <div class="mast">
    <div class="portrait" class:frame={item?.category==='Warframes'}>
      {#key image}
        {#if image}<img src={image} alt="" onerror={e=>e.currentTarget.hidden=true}/>{/if}
        <span>◇</span>
      {/key}
    </div>
    <h2>{collectionName(item)}</h2>
    <div class="tabs">
      <button aria-pressed={!forms} onclick={()=>forms=false}>Ёмкость</button>
      <button aria-pressed={forms} onclick={()=>forms=true}>Формы</button>
    </div>
  </div>
  <div class="body" bind:this={body}>
  {#if !limit}
    <p>Замени неизвестное снаряжение, чтобы настроить слоты и ёмкость.</p>
  {:else if forms}
    <div class="row heading" aria-hidden="true">
      <span>Ячейка и мод</span><span>Сейчас</span><span>→</span><span>В билде</span><span>Формы</span>
    </div>
    {#each Array(slots) as _,i}
      {@const slot=gear.slots[i]}
      {@const type=i>=8 ? types[socketAt(item,i)] ?? 'Доп. слот' : ''}
      {@const label=type ? type+' · '+(i+1) : 'Ячейка '+(i+1)}
      {@const name=slot?.id ? collectionName(catalog.get(slot.id)) : 'Свободно'}
      {@const status=cellStatus(slot)}
      <div class="row" data-status={status} class:special={i>=8} class:first={i===8}>
        <div class="mod">
          <b>{String(i+1).padStart(2,'0')}</b>
          {#if type}<em>{type}</em>{/if}
          <span class:free={!slot?.id} title={name}>{name}</span>
        </div>
        {#each fields as [key,title]}
          {#if key==='polarity'}<span aria-hidden="true">→</span>{/if}
          <PolarityPicker above={i>=slots/2} label={title+' · '+label} value={slot?.[key]} onchange={value=>onpolarity(i,key,value)}/>
        {/each}
        <strong aria-label={results[status][1]}>{results[status][0]}</strong>
      </div>
    {/each}
    <p>Смена полярности стоит одну Форму. Для Умбры и универсальной полярности нужны специальные Формы.</p>
    {#if part.forma>0}<p>Для устранения перегруза изменений полярности потребуется ещё как минимум {part.forma}.</p>{/if}
  {:else}
    <div class="settings">
      {@render number('Ранг снаряжения','rank',limit)}
      {@render number('Ранг мастерства','mastery',40)}
      <label>{booster}
        <select value={gear.setup?.boosted==null?'':String(gear.setup.boosted)}
          onchange={e=>onsetup('boosted',e.currentTarget.value===''?null:e.currentTarget.value==='true')}>
          <option value="">Не указано</option><option value="false">Нет</option><option value="true">Установлен</option>
        </select>
      </label>
      <label>Уже установлено Форм
        <input type="number" min="0" max="999" step="1" placeholder="Не указано" value={gear.setup?.forma ?? ''}
          oninput={e=>onsetup('forma',e.currentTarget.value===''?null:e.currentTarget.valueAsNumber)}/>
      </label>
    </div>
    {#if !gear.setup && gear.capacity!=null}
      <p>В старом билде задана только базовая ёмкость ({gear.capacity}). При изменении настроек она будет пересчитана.</p>
    {/if}
    <p>Стартовая ёмкость — 15 и ещё 1 за каждые два ранга мастерства до 30. Если ранг снаряжения выше, учитывается он. {booster} удваивает базу.</p>
    {#if limit===40}
      <p>Каждая Форма открывает ещё два ранга до 40. Доступный предел с учётом плана — {cap ?? '?'}. После 30 каждый легендарный ранг даёт единицу стартовой ёмкости в пределах открытого ранга.</p>
    {/if}
    {#if gear.capacity==null}<p>Проверь ранг и усиление. Для неполного ранга может потребоваться мастерство{limit===40?' и число Форм':''}.</p>{/if}
    <div class="equation">База <strong>{gear.capacity ?? '?'}</strong> + ауры и стойки <strong>{bonus ?? '?'}</strong> = <strong>{total ?? '?'}</strong></div>
  {/if}
  </div>
  <footer>
    <span>Занято <strong>{part.drain ?? (gear.slots.some(s=>s.id)?'?':0)} / {total ?? '?'}</strong></span>
    <span class="confirmed">Подтверждено изменений <strong>{plan.changes}</strong></span>
    <span class="missing">Ячеек без полных данных <strong>{plan.unknown}</strong></span>
    <button onclick={()=>dialog.close()}>Готово</button>
  </footer>
</dialog>
<style>
  dialog {
    width:min(770px,93vw);max-height:94vh;box-sizing:border-box;overflow:hidden;margin:auto;padding:0 22px;
    color:var(--paper);border:1px solid #c6a567;box-shadow:inset 0 0 0 4px #08161a,inset 0 0 0 5px #ad8b5659,0 16px 70px #000c;
    background:url('/wukong/inventory/treasury-corner.svg') top left/62px no-repeat,
      linear-gradient(110deg,#10292cd9,#09171df5),url('/wukong/hero/banner-atmosphere.webp') center top/cover,#0c2123;
    font:13px/1.4 Manrope,"Segoe UI",sans-serif
  }
  dialog[open] {display:flex;flex-direction:column}
  dialog::backdrop {background:#020909bc}
  .body {overflow:auto;overscroll-behavior:contain;scrollbar-width:thin}
  .mast,footer,.tabs,.mod,.equation {display:flex;align-items:center}
  .mast,footer {position:relative;gap:16px;flex-shrink:0;padding:16px 4px}
  .mast::after,footer::before {content:'';position:absolute;inset:auto 0 0;height:3px;
    background:linear-gradient(90deg,transparent,#9e7543 6%,#ffe4a3 34%,#936939 46%,#f1cc82 50%,#936939 54%,#ffe4a3 66%,#9e7543 94%,transparent);
    box-shadow:0 1px #000}
  footer::before {inset:0 0 auto}
  .mast::before {content:'';position:absolute;left:50%;bottom:-3px;z-index:1;transform:rotate(45deg);
    width:8px;height:8px;background:#93e5c7;border:1px solid #f1ce85;box-shadow:0 0 0 3px #302b21}
  .portrait {position:relative;overflow:hidden;flex:none;width:60px;height:60px;display:grid;place-items:center;
    border:1px solid var(--gold);border-radius:14px 3px;background:radial-gradient(#47716a,#06161a);color:var(--gold);font-size:30px}
  img {position:absolute;width:100%;height:100%;object-fit:contain}
  .frame img {transform-origin:50% 0;transform:translate(-5%,-3%) scale(1.47)}
  img:not([hidden])+span {display:none}
  h2 {margin:0;font:24px/1.14 Georgia;color:var(--gold);overflow-wrap:anywhere}
  button,select,input {min-width:0;font:inherit;color:var(--paper);background:#091c20;border:1px solid #957c50;cursor:pointer;border-radius:3px;padding:8px 12px}
  button:hover,option:hover {background:#3e3827}
  .tabs {margin-left:auto;gap:4px}
  .tabs button {min-width:104px;font-weight:700}
  .tabs [aria-pressed=true],option:checked {color:var(--jade);border-color:#67a598;background:#183c38}
  p {color:var(--dim);margin:10px 4px}
  .row {display:grid;grid-template-columns:minmax(0,1fr) 90px 22px 90px 76px;align-items:center;
    text-align:center;min-height:40px;border-bottom:1px solid #839a952b;--tone:#acb6bd;color:var(--tone)}
  .heading {position:sticky;top:0;background:#102527;color:var(--gold);font-size:12px;font-weight:700;z-index:1}
  .heading span:first-child {text-align:left;padding-left:12px}
  [data-status=change] {--tone:#ffd383;background:linear-gradient(90deg,#c9943514,#c9943526)}
  [data-status=match] {--tone:var(--jade)}
  .row strong {font-size:16px;color:inherit}
  .mod {gap:12px;min-width:0;text-align:left;color:var(--paper);font-size:15px;font-weight:600}
  .mod b {color:var(--tone);font-size:12px;width:40px;text-align:center;border-right:1px solid #a088555e;flex:none}
  .mod span {overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
  .mod .free {font-size:13px;color:#a8b4b8;font-weight:400}
  .special {box-shadow:inset 3px 0 #c6a567;background-color:#99763812}
  .first {border-top:2px solid #ac8b55;margin-top:5px}
  em {color:var(--gold);font:700 12px Manrope,"Segoe UI",sans-serif;min-width:72px}
  .settings {display:grid;grid-template-columns:1fr 1fr;margin:20px 4px;gap:16px 22px}
  label {display:grid;gap:6px;color:var(--gold)}
  select,select::picker(select) {appearance:base-select}
  select::picker(select) {max-height:40vh;background:#0b2123;color:var(--paper);border:1px solid var(--gold)}
  option {padding:5px 8px}
  strong {color:var(--jade);font-variant-numeric:tabular-nums;font-size:16px}
  .equation {justify-content:center;gap:12px;padding:12px;background:#07171a88;border-block:1px solid var(--rim);margin:16px 4px}
  .equation strong:last-child {font-size:22px}
  footer {margin:0;color:var(--paper);justify-content:space-between;font-size:12px;font-weight:600}
  footer strong {margin-left:4px}
  .confirmed strong {color:var(--gold)}
  .missing,.missing strong {color:#b6c0c6}
  footer button {background:linear-gradient(#f4daa4,#c1995d);color:#112220;font-size:14px;font-weight:700;padding-inline:22px}
  footer button:hover {background:#ffe5ac}
  @media(max-height:760px) {
    .mast,footer {padding-block:11px}
    .portrait {width:48px;height:48px}
    .row {min-height:34px}
    p {font-size:12px;margin-block:7px}
  }
</style>
