<script>
  import {collectionName} from '../collection-crafting/labels.mjs';
  import {polarities,socketAt} from './model.mjs';
  import {rankLimit,unlockedRank,formaPlan} from './equipment.mjs';

  let {gear,item,part,catalog,onsetup,onpolarity}=$props();
  let dialog, forms=$state(false);
  const limit=$derived(rankLimit(item));
  const cap=$derived(unlockedRank(gear,item));
  const plan=$derived(formaPlan(gear));
  const booster=$derived(['Warframes','Companions'].includes(item?.group)?'Реактор Орокин':'Катализатор Орокин');
  const bonus=$derived(part.bonus ?? (gear.slots.some(s=>s.id)?null:0));
  const total=$derived(gear.capacity!=null && bonus!=null?gear.capacity+bonus:null);
  const slots=$derived(8+(item?.sockets?.length ?? 0));
  const fields=[['original','Сейчас'],['polarity','В билде']];
  export function show(editForms) {
    forms=editForms;
    dialog.showModal();
    dialog.scrollTop=0;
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
  <h2>{collectionName(item)}</h2>
  <div class="tabs">
    <button aria-pressed={!forms} onclick={()=>forms=false}>Ёмкость</button>
    <button aria-pressed={forms} onclick={()=>forms=true}>Формы</button>
  </div>
  {#if !limit}
    <p>Замени неизвестное снаряжение, чтобы настроить слоты и ёмкость.</p>
  {:else if forms}
    <p>Сравни полярности в каждой ячейке. Одно изменение стоит одну Форму. «Без полярности» означает, что символа в ячейке нет.</p>
    <div class="cells">
      <b>Ячейка</b><b>Сейчас</b><b>В билде</b><b>Формы</b>
      {#each Array(slots) as _,i}
        {@const slot=gear.slots[i]}
        {@const type=socketAt(item,i)}
        {@const label=(i+1)+' · '+({aura:'Аура',stance:'Стойка',exilus:'Эксилус'}[type] ?? 'Обычная')}
        <div>{label}
          {#if slot?.id}<small title={collectionName(catalog.get(slot.id))}>{collectionName(catalog.get(slot.id))}</small>{/if}
        </div>
        {#each fields as [key,title]}
          <select aria-label={title+' · '+label} value={slot?.[key] ?? ''}
            onchange={e=>onpolarity(i,key,e.currentTarget.value || null)}>
            <option value="">Неизвестна</option>
            {#each Object.entries(polarities) as [id,name]}<option value={id}>{name}</option>{/each}
          </select>
        {/each}
        <strong>{slot?.original && slot?.polarity ? Number(slot.original!==slot.polarity) : slot?.original || slot?.polarity || slot?.id ? '?' : '—'}</strong>
      {/each}
    </div>
    <p>Расчёт для фиксированных ячеек. Для Умбры и универсальной полярности нужны специальные Формы.</p>
    {#if plan.unknown}<p>Не хватает данных по ячейкам · {plan.unknown}. Подтверждено изменений · {plan.changes}.</p>{/if}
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
  <footer>
    <span>Занято <strong>{part.drain ?? (gear.slots.some(s=>s.id)?'?':0)} / {total ?? '?'}</strong></span>
    <span>Нужно Форм <strong>{plan.total ?? '?'}</strong></span>
    <button onclick={()=>dialog.close()}>Готово</button>
  </footer>
</dialog>
<style>
  dialog {width:min(590px,90vw);max-height:88vh;overflow:auto;overscroll-behavior:contain;margin:auto;padding:20px 22px 0;
    color:var(--paper);border:1px solid #c6a567;background:linear-gradient(145deg,#193537,#09161c);box-shadow:0 12px 48px #000b}
  dialog::backdrop {background:#020909ab}
  h2 {margin:0 0 12px;font:24px Georgia;color:var(--gold)}
  p {color:var(--dim);margin:10px 0}
  .tabs,footer {display:flex;gap:14px;align-items:center}
  dialog button,dialog select,dialog input {min-width:0;font:inherit;color:var(--paper);background:#091c20;border:1px solid #957c50;cursor:pointer;border-radius:3px;padding:5px 8px}
  select,select::picker(select) {appearance:base-select}
  select::picker(select) {max-height:40vh;background:#0b2123;color:var(--paper);border:1px solid var(--gold)}
  option {padding:5px 8px}
  option:checked {background:#1b4843;color:var(--jade)}
  option:hover,button:hover {background:#3e3827}
  .tabs button {flex:1}
  .tabs [aria-pressed=true] {color:var(--jade);border-color:#67a598;background:#183c38}
  .settings,.cells {display:grid;align-items:center;gap:5px 10px}
  .settings {grid-template-columns:1fr 1fr;margin:18px 0;gap:13px}
  label {display:grid;gap:4px;color:var(--dim)}
  .cells {grid-template-columns:minmax(0,1fr) 154px 154px auto;font-size:12px}
  .cells small {display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;color:var(--dim)}
  .cells b {color:var(--gold)}
  .cells strong {text-align:center}
  strong {color:var(--jade);font-variant-numeric:tabular-nums}
  .equation {padding:12px 0}
  footer {font:600 13px/1.3 Manrope,"Segoe UI",sans-serif;color:var(--paper);position:sticky;bottom:0;padding:12px 0;background:#0e2022;border-top:1px solid var(--rim);margin-top:10px}
  footer button {margin-left:auto;background:#dec084;color:#112220;font-weight:700;padding-inline:22px}
</style>
