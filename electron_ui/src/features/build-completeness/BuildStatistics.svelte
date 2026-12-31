<script>
  import { tick } from 'svelte';
  import { compatible } from './model.mjs';
  import { equipmentStats, labels, format, delta } from './statistics.mjs';
  import { collectionName } from '../collection-crafting/labels.mjs';
  let {equipment,catalog,group=0}=$props();
  let modal=$state(), open=$state(false), tab=$state(0), facts=$state.raw(null), loadError=$state(false);
  let generation=0;
  const slots=$derived(equipment.reduce((n,g)=>n+g.slots.filter(s=>s.id).length,0));
  const result=$derived(open&&facts&&equipment[tab]?equipmentStats(equipment[tab],catalog,facts,compatible):null);
  const groups=$derived(result?[...new Set(result.rows.map(r=>r.group))]:[]);
  async function show(){
    if(!equipment.length)return;
    const token=++generation;tab=Math.min(group,equipment.length-1);loadError=false;open=true;
    await tick();if(token!==generation||!modal)return;
    if(!modal.open)modal.showModal();
    try {const data=(await import('./stat-catalog.json')).default;if(open&&token===generation)facts=data}
    catch {if(open&&token===generation)loadError=true}
  }
  function close(){generation++;open=false;facts=null}
  const slotName=(idx,gear)=>idx<8?'Слот '+(idx+1):({normal:'Слот '+(idx+1),aura:'Аура',stance:'Стойка',exilus:'Эксилус'})[catalog.get(gear.id)?.sockets?.[idx-8]]||'Слот '+(idx+1);
</script>

<button class="launcher" onclick={show} disabled={!equipment.length} aria-haspopup="dialog">
  <span aria-hidden="true" class="glyph">◇</span><span><b>Характеристики билда</b><small>Снаряжение: {equipment.length} · моды: {slots}</small></span><i aria-hidden="true">›</i>
</button>
<dialog bind:this={modal} onclose={close} aria-labelledby="build-stats-heading">
  {#if open}
    <div class="top">
      <div><small>АРСЕНАЛ · ОБЗОР КОМПЛЕКТА</small><h2 id="build-stats-heading">Характеристики билда</h2></div>
      <button onclick={()=>modal.close()} aria-label="Закрыть характеристики">Закрыть</button>
    </div>
    <div class="inner">
      <nav aria-label="Снаряжение в билде">
        {#each equipment as g,i}
          <button aria-pressed={i===tab} onclick={()=>tab=i}>{collectionName(catalog.get(g.id))}</button>
        {/each}
      </nav>
      {#if loadError}<p role="status">Не удалось прочитать локальный справочник. <button onclick={show}>Повторить</button></p>
      {:else if !result}<p role="status">Загрузка характеристик…</p>
      {:else}
        <div class="title"><h3>{result.label}</h3><span>Числовой вклад: {result.known} из {result.mods.length} модов</span></div>
        <p class="scope">База → с учтёнными модами. Выбери характеристику, чтобы увидеть, какой слот её меняет. Ауры других предметов, внешние усиления и эффекты по условию не прибавлены.</p>
        {#if result.missing}<p class="warn">Базовые характеристики этого точного варианта отсутствуют в справочнике. Эффекты модов доступны ниже.</p>{/if}
        {#if result.isBody && result.notes.length}<p class="rank">{result.notes.find(s=>s.startsWith('Ранг')||s.startsWith('База соответствует'))}</p>{/if}
        <div class="panels">
          {#each groups as section}
            <section><h4>{section}</h4>
              <div class="colnames"><span>Параметр</span><span>База</span><span>С модами</span></div>
              {#each result.rows.filter(r=>r.group===section) as r}
                <details class:changed={r.after!=null&&r.base!=null&&Math.abs(r.base-r.after)>0.00001}>
                  <summary aria-label={r.label+' · база '+format(r.base,r.unit)+' · с модами '+format(r.after,r.unit)}>
                    <span>{r.label}</span><span>{format(r.base,r.unit)}</span><b>{format(r.after,r.unit)}</b>
                  </summary>
                  <div class="terms">
                    {#if r.note}<small>{r.note}</small>{/if}
                    {#if !r.terms.length}Учтённых модификаторов нет.
                    {:else}{#each r.terms as t}<div>{slotName(t.i,equipment[tab])} · {t.label}: {delta(t.key,t.value)} {labels[t.key][0].toLowerCase()}</div>{/each}{/if}
                  </div>
                </details>
              {/each}
            </section>
          {/each}
        </div>
        {#if result.notes.length}
          <ul class="notes">{#each result.notes.filter(s=>!s.startsWith('Ранг')&&!s.startsWith('База соответствует')) as n}<li>{n}</li>{/each}</ul>
        {/if}
        <section class="ledger"><h4>Что даёт каждый слот</h4>
          {#if !result.mods.length}<p>Моды не установлены.</p>{/if}
          {#each result.mods as m}
            <details>
              <summary><span><small>{slotName(m.i,equipment[tab])} · ранг {m.rank??'?'}</small>{m.label}</span><b class:counted={m.state==='Учтено'}>{m.state}</b></summary>
              <div class="terms">
                {#each m.terms as t}<div>{labels[t.key][0]}: {delta(t.key,t.value)}</div>{/each}
                {#each m.text as line}<p>{line}</p>{/each}
                {#if !m.terms.length&&!m.text.length}Нет подтверждённых эффектов для этого ранга.{/if}
              </div>
            </details>
          {/each}
        </section>
        <footer>Локальный снимок WFCD {facts.revision.slice(0,7)} · значения ранга 30 из Арсенала Digital Extremes. Наличие модов и котировки WFM на характеристики не влияют.</footer>
      {/if}
    </div>
  {/if}
</dialog>
<style>
  .launcher{display:flex;align-items:center;text-align:left;gap:8px;width:100%;padding:7px 9px;border:1px solid #ac92566b;border-radius:4px;background:linear-gradient(110deg,#223d3d,#122427);color:#e5cea0;cursor:pointer}
  .launcher:disabled{opacity:.55;cursor:default}.launcher .glyph{color:#9ed3bd;font-size:23px}.launcher b,.launcher small{display:block}.launcher b{font:650 13px/1.3 "Segoe UI",sans-serif}.launcher small{color:#b4c8c0;font-size:10px}.launcher i{margin-left:auto;font:24px/1 serif}
  dialog{width:min(820px,93vw);max-width:95vw;max-height:min(83vh,820px);margin:auto;padding:0;overflow:auto;box-sizing:border-box;color:#ebeddf;background:linear-gradient(130deg,#142c2e,#101d24 58%,#152627);border:1px solid #a48a58;border-radius:6px;box-shadow:0 12px 64px #010909c9}
  dialog::backdrop{background:#030b0ed4}.top{position:sticky;z-index:2;top:0;background:#14282c;display:flex;align-items:center;justify-content:space-between;padding:12px 18px;border-bottom:1px solid #a78c5260;gap:12px}.top small{color:#a7caba;font-size:10px;letter-spacing:1.6px}.top h2{color:#f0d7a4;margin:2px 0;font:650 20px/1.2 "Segoe UI",sans-serif}
  button:focus-visible,summary:focus-visible{outline:2px solid #9de3c5;outline-offset:-2px}.top button,nav button,.inner p button{color:#e5d2af;background:#1a3033;border:1px solid #78694c;border-radius:4px;padding:5px 10px;cursor:pointer}
  .inner{padding:10px 18px 18px}nav{display:flex;gap:5px;flex-wrap:wrap;margin:0 0 12px}nav button[aria-pressed=true]{color:#ccf0de;border-color:#94baa6;background:#264543}
  .title{display:flex;align-items:baseline;justify-content:space-between;gap:6px;flex-wrap:wrap}.title h3{margin:0;color:#e9d4a9;font-size:18px}.title span{font-size:12px;color:#b1d6c6}.scope,.rank,.warn,.notes,footer,.ledger p{font-size:12px;line-height:1.4;color:#b9c9c4}.scope,.rank{margin:6px 0}.warn{color:#e2c48a}
  .panels{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,290px),1fr));align-items:start;gap:9px;margin:10px 0}.panels section,.ledger{background:#0b1c21ae;border:1px solid #82724c68;border-radius:4px;overflow:hidden}
  h4{margin:0;padding:7px 10px;color:#e6cc97;font:650 13px/1.2 "Segoe UI",sans-serif;border-bottom:1px solid #85734660}.colnames,.panels summary{display:grid;grid-template-columns:minmax(0,1fr) minmax(46px,auto) minmax(60px,auto);align-items:center;gap:5px;padding:5px 9px}.colnames{font-size:10px;color:#9eb4ab}.panels summary{font-size:12px;cursor:pointer;list-style:none;border-top:1px solid #b2c2b511}.panels summary span:first-child::before{content:'› ';color:#9c906f}.panels details[open] summary span:first-child::before{content:'⌄ '}.panels summary>*:not(:first-child),.colnames>*:not(:first-child){text-align:right;font-variant-numeric:tabular-nums}.panels summary b{color:#adcec0}.panels .changed summary b{color:#f0c77f}.terms{background:#1b303272;color:#bcd3c9;padding:5px 12px;font-size:12px;line-height:1.45;overflow-wrap:anywhere;white-space:pre-line}.terms small{display:block}
  .notes{margin:8px 0 12px;padding-left:17px}.ledger summary{display:flex;justify-content:space-between;align-items:center;gap:10px;padding:6px 10px;border-bottom:1px solid #87998522;cursor:pointer;font-size:13px}.ledger small{display:block;font-size:10px;color:#aab8ad}.ledger summary b{font-size:11px;color:#d4be91;text-align:right}.ledger summary b.counted{color:#a0d4b8}.ledger p{margin:4px 10px}.ledger .terms p{margin:3px 0}footer{margin-top:12px;font-size:10px}
</style>
