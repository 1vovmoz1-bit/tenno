<script module>
  // This is a local Vite chunk, not another catalog IPC or remote request.
  // Cache it only once the editor has a selected piece of equipment.
  let factsPromise;
  const readFacts=()=>factsPromise??=(import('./stat-catalog.json').then(m=>m.default).catch(e=>{factsPromise=null;throw e;}));
</script>
<script>
  import { tick } from 'svelte';
  import { compatible } from './model.mjs';
  import { equipmentStats, loadoutCoverage, labels, format, delta } from './statistics.mjs';
  import { collectionName } from '../collection-crafting/labels.mjs';
  let {equipment,catalog,group=0}=$props();
  let modal=$state(), open=$state(false), tab=$state(0), facts=$state.raw(null), loadError=$state(false);
  let generation=0,request;
  let attackById=$state({});
  const slots=$derived(equipment.reduce((n,g)=>n+g.slots.filter(s=>s.id).length,0));
  const selected=$derived(facts&&equipment[group]&&catalog.has(equipment[group].id)?equipmentStats(equipment[group],catalog,facts,compatible,attackById[equipment[group].id]):null);
  const result=$derived(open&&facts&&equipment[tab]?(tab===group&&selected?selected:equipmentStats(equipment[tab],catalog,facts,compatible,attackById[equipment[tab].id])):null);
  const reports=$derived(open&&tab===-1&&facts?equipment.map((g,i)=>i===group&&selected?selected:
    equipmentStats(g,catalog,facts,compatible,attackById[g.id])):[]);
  const counted=$derived(loadoutCoverage(reports));
  const groups=$derived(result?[...new Set(result.rows.map(r=>r.group))]:[]);
  const names={
    health:'Здоровье',shields:'Щиты',armor:'Броня',energy:'Энергия',sprint:'Спринт',
    strength:'Сила',duration:'Длительность',radius:'Зона',efficiency:'Эффективность',
    dmg:'Урон попадания',shot:'Выстрел без крита',meanShot:'Средний выстрел',crit:'Крит. шанс',critMult:'Крит. множ.',status:'Статус',multi:'Мультивыстрел',
    speed:'Скорость',reload:'Перезарядка',reach:'Дальность',combo:'Комбо',mag:'Магазин'
  };
  const art={
    health:'M12 2v20M2 12h20M12 5l7 7-7 7-7-7Z',shields:'M12 2 3 6v8q2 6 9 8 7-2 9-8V6Z M12 6v12',
    armor:'M12 2 3 7l2 13h14l2-13Z M7 9h10M7 14h10',
    strength:'M12 1 4 14h7l-1 9 10-14h-8Z',radius:'M12 3 21 12l-9 9-9-9Z M1 12h22M12 1v22',
    efficiency:'M12 2q-7 8-7 13a7 7 0 0 0 14 0q0-5-7-13Z M9 15h6',
    duration:'M6 2h12M6 22h12M7 3q0 5 5 9-5 4-5 9M17 3q0 5-5 9 5 4 5 9',
    shot:'M2 7h11m-9 5h16M2 17h11M16 5l6 7-6 7',meanShot:'M2 18h20M4 14l5-5 4 3 6-7',
    dmg:'M3 20 18 5m-6-2 9-1-1 9M2 13l9 9',
    crit:'M12 2 15 9l7 3-7 3-3 7-3-7-7-3 7-3Z',status:'M12 2v6m0 8v6M2 12h6m8 0h6M5 5l4 4m6 6 4 4M19 5l-4 4m-6 6-4 4',
    multi:'M5 3 7 20M12 2v20M19 3l-2 17',speed:'M4 19 12 4l8 15M8 19l4-8 4 8',
    reload:'M4 12a8 8 0 1 1 3 6m-3 3v-6h6'
  };
  const mood=r=>r.after==null||r.base==null?'unknown':Math.abs(r.base-r.after)>0.00001?'changed':'steady';
  function highlights(report,compact){
    if(!report)return [];
    const pick=report.isBody?(compact?['health','strength','shields','armor','radius','efficiency','sprint']:
      ['health','shields','armor','strength','radius','efficiency','duration','energy','sprint']):
      (compact?['meanShot','dmg','crit','multi','status','speed','reach','critMult']:
      ['dmg','shot','meanShot','crit','multi','status','speed','reload','reach','critMult','combo']);
    const rows=pick.map(k=>report.rows.find(r=>r.key===k)).filter(Boolean);
    return rows.slice(0,compact?4:6);
  }
  function coverage(r){
    const partial=r.mods.filter(m=>m.terms.length&&m.state!=='Учтено').length;
    return 'Числовой вклад '+r.known+'/'+r.mods.length+(partial?' · '+partial+' частично':'');
  }
  async function ensureFacts(){
    if(facts)return;
    if(request)return request;
    loadError=false;
    request=readFacts().then(data=>{facts=data}).catch(()=>{loadError=true}).finally(()=>{request=null});
    return request;
  }
  $effect(()=>{
    if(equipment[group]&&catalog.has(equipment[group].id)&&!facts&&!loadError)void ensureFacts();
  });
  async function reveal(key){
    await tick();
    const row=modal?.querySelector('[data-stat="'+key+'"]');
    if(!row)return;
    const section=row.closest('.stat-group');
    if(section)section.open=true;
    row.open=true;
    await tick();
    row.querySelector('summary')?.focus({preventScroll:true});
    row.scrollIntoView({block:'nearest'});
  }
  async function show(key){
    if(!equipment.length)return;
    const token=++generation;tab=typeof key==='string'?Math.min(group,equipment.length-1):-1;loadError=false;open=true;
    await tick();if(token!==generation||!modal)return;
    if(!modal.open)modal.showModal();
    await ensureFacts();
    if(open&&token===generation&&typeof key==='string')await reveal(key);
  }
  function close(){generation++;open=false}
  const slotName=(idx,gear)=>idx<8?'Слот '+(idx+1):({normal:'Слот '+(idx+1),aura:'Аура',stance:'Стойка',exilus:'Эксилус'})[catalog.get(gear.id)?.sockets?.[idx-8]]||'Слот '+(idx+1);
</script>

{#snippet cards(rows,compact,choose)}
  <div class="stat-cards" class:compact>
    {#each rows as r (r.key)}
      <button class="stat-card" data-tone={mood(r)} onclick={()=>choose(r.key)}
          aria-label={r.label+' · база '+format(r.base,r.unit)+' · с модами '+format(r.after,r.unit)+' · показать вклад модов'}
          title={r.label+' · база → с учтёнными модами'}>
        <span class="card-name">
          {#if !compact}<svg viewBox="0 0 24 24" aria-hidden="true"><path d={art[r.key]||'M12 2 22 12 12 22 2 12Z M12 7l5 5-5 5-5-5Z'}/></svg>{/if}
          <span>{compact?(names[r.key]||r.label):r.label}</span>
        </span>
        <span class="value"><span>{format(r.base,r.unit)}</span><i aria-hidden="true">→</i><b>{format(r.after,r.unit)}</b></span>
      </button>
    {/each}
  </div>
{/snippet}
<section class="quick" aria-label="Характеристики выбранного предмета">
  <button class="launcher" onclick={()=>show()} disabled={!equipment.length} aria-haspopup="dialog">
    <span aria-hidden="true" class="glyph">◇</span><span><b>Характеристики билда</b><small>Снаряжение: {equipment.length} · моды: {slots}</small></span><i aria-hidden="true">›</i>
  </button>
  {#if selected}
    <div class="quick-head"><span>{selected.label}</span><small>база → с модами</small></div>
    {#if selected.attacks.length}<small class="quick-mode">{selected.attacks[selected.attackIndex]}{selected.referenceOnly?' · только база':''}</small>{/if}
    {@render cards(highlights(selected,true),true,show)}
    <small class="quick-note" title={selected.notes.join('\n')}>{coverage(selected)}{selected.missing?' · нет базы':''}{selected.isBody&&equipment[group]?.setup?.rank==null?' · ранг 30*':''}{selected.rows.some(r=>r.key==='meanShot')?' · до защиты цели':!selected.isBody&&selected.rows.some(r=>r.key==='dmg')?' · без крита':''}</small>
  {:else if equipment.length}
    <small class="quick-note">{loadError?'Справочник недоступен. Открой обзор для повтора.':'Читаю характеристики…'}</small>
  {/if}
</section>
<dialog bind:this={modal} onclose={close} aria-labelledby="build-stats-heading">
  {#if open}
    <div class="top">
      <div><small>АРСЕНАЛ · ОБЗОР КОМПЛЕКТА</small><h2 id="build-stats-heading">Характеристики билда</h2></div>
      <button onclick={()=>modal.close()} aria-label="Закрыть характеристики">Закрыть</button>
    </div>
    <div class="inner">
      <nav aria-label="Снаряжение в билде">
        <button aria-pressed={tab===-1} onclick={()=>tab=-1}>Весь комплект</button>
        {#each equipment as g,i}
          <button aria-pressed={i===tab} onclick={()=>tab=i}>{collectionName(catalog.get(g.id))}</button>
        {/each}
      </nav>
      {#if loadError}<p role="status">Не удалось прочитать локальный справочник. <button onclick={ensureFacts}>Повторить</button></p>
      {:else if tab===-1&&facts}
        <section class="loadout" aria-label="Обзор всего комплекта">
          <div class="title"><h3>Весь комплект</h3><span>Предметов: {reports.length} · занято слотов: {counted.total}</span></div>
          <div class="coverage-strip" aria-label="Покрытие модов"><span>Учтено <b>{counted.full}</b></span><span>Частично <b>{counted.partial}</b></span><span>Вне расчёта <b>{counted.unmodeled}</b></span></div>
          <p class="scope">Показатели каждого предмета рассчитаны отдельно для выбранного режима. Нажми на предмет, чтобы увидеть вклад по слотам.</p>
          <div class="gear-list">
            {#each reports as r,i}
              {@const choices=highlights(r,false)}
              {@const preview=choices.find(v=>mood(v)==='changed'&&v.key==='meanShot')||choices.find(v=>mood(v)==='changed')||choices.find(v=>v.key==='meanShot')||choices[0]}
              <button class="gear-card" onclick={()=>tab=i}>
                <span class="gear-head"><strong>{collectionName(catalog.get(equipment[i].id))}</strong><i aria-hidden="true">›</i></span>
                <small>{r.isBody?'Живучесть и движение':r.attacks[r.attackIndex]||'Нет профиля атаки'}</small>
                {#if preview}<span class="gear-stat" data-tone={mood(preview)}>{preview.label}<b>{format(preview.base,preview.unit)} → {format(preview.after,preview.unit)}</b></span>
                {:else}<span class="gear-stat">Нет подтверждённых базовых значений</span>{/if}
                <small>{r.referenceOnly&&!r.missing?'Только справочная база · ':''}{coverage(r)}</small>
              </button>
            {/each}
          </div>
          <p class="rank">Общего DPS у комплекта нет: урон оружия не складывается с характеристиками варфрейма. Ауры других предметов, пассивы и эффекты по условию не активированы.</p>
        </section>
      {:else if !result}<p role="status">Загрузка характеристик…</p>
      {:else}
        <div class="title"><h3>{result.label}</h3><span>{coverage(result)}</span></div>
        {#if result.attacks.length>1}
          <label class="mode-picker">Режим атаки
            <select aria-label="Режим атаки" value={result.attackIndex} onchange={e=>attackById[result.id]=Number(e.currentTarget.value)}>
              {#each result.attacks as attack,i}<option value={i}>{attack}</option>{/each}
            </select>
          </label>
        {:else if result.attacks.length}<p class="rank">{result.attacks[0]}</p>{/if}
        {#if result.referenceOnly && !result.missing}
          <p class="warn">Только справочная база. Для этого режима расчёт с модами не подтверждён: вместо результата показано «—».</p>
        {/if}
        <p class="scope">База → с учтёнными модами. Выбери характеристику, чтобы увидеть, какой слот её меняет. Ауры других предметов, внешние усиления и эффекты по условию не прибавлены.</p>
        {#if result.missing}<p class="warn">Базовые характеристики этого точного варианта отсутствуют в справочнике. Эффекты модов доступны ниже.</p>{/if}
        {#if result.isBody && result.notes.length}<p class="rank">{result.notes.find(s=>s.startsWith('Ранг')||s.startsWith('База соответствует'))}</p>{/if}
        {@render cards(highlights(result,false),false,reveal)}
        {#if result.notes.some(s=>s.startsWith('Множители'))}
          <p class="rank">Способности: вклад от нейтральных 100%, без пассивов и индивидуальных параметров умений.</p>
        {/if}
        {#if !result.isBody && result.rows.some(r=>r.key==='dmg')}
          {#if result.rows.some(r=>r.key==='shot')}
            <p class="rank">Попадание: один снаряд. Выстрел: все снаряды попали в корпус до падения урона. Среднее учитывает шанс крита, но не статусы и защиту цели. Не DPS.</p>
          {:else}<p class="rank">Урон одного попадания выбранного режима, до критов и мультивыстрела. Попадание и взрыв не суммируются. Не DPS.</p>{/if}
        {/if}
        {#key result.id}
        <div class="panels">
          {#each groups as section}
            <details class="stat-group">
              <summary class="group-head"><span class="group-symbol" aria-hidden="true">◇</span><span>{section}</span><small>{result.rows.filter(r=>r.group===section).length} хар.</small></summary>
              {#each result.rows.filter(r=>r.group===section) as r}
                <details class="stat-row" data-stat={r.key} data-tone={mood(r)}>
                  <summary aria-label={r.label+' · база '+format(r.base,r.unit)+' · с модами '+format(r.after,r.unit)}>
                    <span>{r.label}</span><span class="row-values"><small>{format(r.base,r.unit)}</small><i aria-hidden="true">→</i><b>{format(r.after,r.unit)}</b></span>
                  </summary>
                  <div class="terms">
                    {#if r.note}<small>{r.note}</small>{/if}
                    {#if !r.terms.length}Учтённых модификаторов нет.
                    {:else}{#each r.terms as t}<div>{slotName(t.i,equipment[tab])} · {t.label}: {delta(t.key,t.value)} {labels[t.key][0].toLowerCase()}</div>{/each}{/if}
                  </div>
                </details>
              {/each}
            </details>
          {/each}
        </div>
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
        {/key}
        {#if result.notes.length}
          <details class="model-limits"><summary>Условия и границы расчёта</summary>
            <ul class="notes">{#each result.notes.filter(s=>!s.startsWith('Ранг')&&!s.startsWith('База соответствует')) as n}<li>{n}</li>{/each}</ul>
          </details>
        {/if}
        <footer>Локальный снимок WFCD {facts.revision.slice(0,7)} · значения ранга 30 из Арсенала Digital Extremes. Наличие модов и котировки WFM на характеристики не влияют.</footer>
      {/if}
    </div>
  {/if}
</dialog>
<style>
  .coverage-strip{display:flex;flex-wrap:wrap;gap:6px;margin:10px 0}.coverage-strip span{display:inline-flex;align-items:center;gap:8px;padding:4px 8px;border:1px solid #718a7663;border-radius:4px;color:#afd7c4;font-size:12px}.coverage-strip span:nth-child(2){color:#e0c58f}.coverage-strip span:last-child{color:#bdc6c3}
  .gear-list{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,205px),1fr));gap:7px;margin:9px 0}
  .gear-card{display:flex;gap:4px;flex-direction:column;text-align:left;min-width:0;padding:10px;border:1px solid #8a795358;border-radius:4px;background:linear-gradient(130deg,#213936,#142527);color:#e8d4a9;cursor:pointer}.gear-card:hover{border-color:#b6a070}.gear-head,.gear-stat{display:flex;align-items:baseline;justify-content:space-between;flex-wrap:wrap;gap:4px}.gear-head i{font:18px/1 serif}.gear-card small,.gear-stat{font-size:11px;color:#b5c9bf}.gear-stat{margin:4px 0}.gear-stat b{color:#b4d7c6;white-space:nowrap}.gear-stat[data-tone=changed] b{color:#edc77e}.gear-stat[data-tone=unknown] b{color:#abb2ad}
  .quick{flex:none;min-width:0;padding:5px;border:1px solid #ac92565e;border-radius:4px;background:linear-gradient(145deg,#172e30f5,#0b1c20d9)}
  .quick-mode{display:block;color:#d9c18d;font-size:10px;overflow-wrap:anywhere;margin:2px 1px 5px}.mode-picker{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:8px 0;color:#d6c197;font-size:12px}.mode-picker select{min-width:0;max-width:100%;padding:5px 8px;color:#d4ede0;background:#192e30;border:1px solid #827350;border-radius:4px}
  .launcher{display:flex;align-items:center;text-align:left;gap:6px;width:100%;padding:2px 3px 4px;border:0;background:transparent;color:#e5cea0;cursor:pointer}
  .launcher:disabled{opacity:.55;cursor:default}.launcher .glyph{color:#9ed3bd;font-size:21px}.launcher b,.launcher small{display:block}.launcher b{font:650 13px/1.26 "Segoe UI",sans-serif}.launcher small{color:#b4c8c0;font-size:10px}.launcher i{margin-left:auto;font:23px/1 serif}
  .quick-head{display:flex;gap:3px;align-items:baseline;justify-content:space-between;margin:3px 1px 5px;color:#d7e6db;line-height:1.2;font-size:10px}.quick-head>span{min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.quick-head small{color:#9cb7ab;font-size:9px;white-space:nowrap}
  .quick-note{display:block;margin:4px 1px 0;color:#a6c1b6;font-size:10px;line-height:1.2;overflow-wrap:anywhere}
  .stat-cards{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:7px;margin:9px 0 7px}.stat-cards.compact{grid-template-columns:repeat(2,minmax(0,1fr));gap:4px;margin:0}
  .stat-card{position:relative;display:flex;flex-direction:column;justify-content:center;gap:7px;min-width:0;text-align:left;cursor:pointer;padding:9px 11px 8px;outline:none;border:1px solid #64887b75;border-radius:4px;background:linear-gradient(145deg,#233e3cce,#102123);color:#eceddf;box-shadow:inset 0 1px #89b3a31b}
  .stat-card::after{content:'';position:absolute;top:3px;right:3px;width:8px;height:8px;border-top:1px solid #ad9867;border-right:1px solid #ad9867;pointer-events:none}
  .stat-card:hover{border-color:#d3bb80;background:linear-gradient(135deg,#314a43,#162a2c)}
  .card-name{display:flex;align-items:center;gap:6px;min-height:22px;font:600 12px/1.2 "Segoe UI",sans-serif;overflow-wrap:anywhere}.card-name svg{flex:none;width:20px;height:20px;fill:none;stroke:#9ed2b9;stroke-width:1.25;stroke-linecap:round;stroke-linejoin:round}
  .value{display:flex;gap:6px;align-items:baseline;flex-wrap:wrap;font-variant-numeric:tabular-nums;font:500 15px/1.2 "Segoe UI",sans-serif}.value>span{color:#abbdb6}.value i,.row-values i{font-style:normal;color:#809b8e}.value b{font-size:20px;font-weight:650;color:#a9d8c0}
  [data-tone=changed].stat-card{border-color:#ae905969;background:linear-gradient(145deg,#393d2cbd,#172b2c)}[data-tone=changed] .value b,[data-tone=changed] .row-values b{color:#f0c77f}[data-tone=unknown] .value b,[data-tone=unknown] .row-values b{color:#a7afad}
  .compact .stat-card{gap:2px;padding:4px 5px;min-height:36px}.compact .card-name{min-height:0;font:500 9px/1.2 "Segoe UI",sans-serif;color:#c5d2c6}.compact .value{gap:3px;font:500 10px/1.15 "Segoe UI",sans-serif}.compact .value b{font-size:11px}.compact .stat-card::after{width:5px;height:5px}
  dialog{width:min(820px,93vw);max-width:95vw;max-height:min(83vh,820px);margin:auto;padding:0;overflow:auto;box-sizing:border-box;color:#ebeddf;background:linear-gradient(130deg,#142c2e,#101d24 58%,#152627);border:1px solid #a48a58;border-radius:6px;box-shadow:0 12px 64px #010909c9}
  dialog::backdrop{background:#030b0ed4}.top{position:sticky;z-index:2;top:0;background:#14282c;display:flex;align-items:center;justify-content:space-between;padding:12px 18px;border-bottom:1px solid #a78c5260;gap:12px}.top small{color:#a7caba;font-size:10px;letter-spacing:1.6px}.top h2{color:#f0d7a4;margin:2px 0;font:650 20px/1.2 "Segoe UI",sans-serif}
  button:focus-visible,summary:focus-visible{outline:2px solid #9de3c5;outline-offset:-2px}.top button,nav button,.inner p button{color:#e5d2af;background:#1a3033;border:1px solid #78694c;border-radius:4px;padding:5px 10px;cursor:pointer}
  .inner{padding:10px 18px 18px}nav{display:flex;gap:5px;flex-wrap:wrap;margin:0 0 12px}nav button[aria-pressed=true]{color:#ccf0de;border-color:#94baa6;background:#264543}
  .title{display:flex;align-items:baseline;justify-content:space-between;gap:6px;flex-wrap:wrap}.title h3{margin:0;color:#e9d4a9;font-size:18px}.title span{font-size:12px;color:#b1d6c6}.scope,.rank,.warn,.notes,footer,.ledger p{font-size:12px;line-height:1.4;color:#b9c9c4}.scope,.rank{margin:6px 0}.warn{color:#e2c48a}
  .panels{display:flex;flex-direction:column;gap:5px;margin:12px 0}.stat-group,.ledger,.model-limits{background:#0b1c21ae;border:1px solid #82724c68;border-radius:4px;overflow:hidden}
  h4{margin:0;padding:7px 10px;color:#e6cc97;font:650 13px/1.2 "Segoe UI",sans-serif;border-bottom:1px solid #85734660}.group-head{display:flex;align-items:center;gap:8px;padding:7px 10px;color:#e6cc97;font:600 13px/1.2 "Segoe UI",sans-serif;cursor:pointer;list-style:none;background:#21373476}.group-head small{margin-left:auto;color:#adc4b7;font-size:10px}.group-symbol{font-size:16px;color:#c1ae7b}.stat-group>summary::after{content:'›';font:22px/1 serif;color:#b8c7b5}.stat-group[open]>summary::after{content:'⌄'}
  .stat-row{scroll-margin-top:85px}.stat-row summary{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:6px 10px;font-size:12px;cursor:pointer;list-style:none;border-top:1px solid #b2c2b511}.stat-row summary span:first-child::before{content:'› ';color:#9c906f}.stat-row[open] summary span:first-child::before{content:'⌄ '}.row-values{display:flex;flex:none;gap:6px;align-items:baseline;font-variant-numeric:tabular-nums}.row-values small{font-size:11px;color:#9eb4ab}.row-values b{color:#adcec0;font-size:13px}.terms{background:#1b303272;color:#bcd3c9;padding:5px 12px;font-size:12px;line-height:1.45;overflow-wrap:anywhere;white-space:pre-line}.terms small{display:block}
  .notes{margin:8px 0 12px;padding-left:28px}.ledger summary{display:flex;justify-content:space-between;align-items:center;gap:10px;padding:6px 10px;border-bottom:1px solid #87998522;cursor:pointer;font-size:13px}.ledger small{display:block;font-size:10px;color:#aab8ad}.ledger summary b{font-size:11px;color:#d4be91;text-align:right}.ledger summary b.counted{color:#a0d4b8}.ledger p{margin:4px 10px}.ledger .terms p{margin:3px 0}.model-limits{margin-top:8px}.model-limits summary{cursor:pointer;padding:7px 10px;color:#d3c09c;font-size:12px}footer{margin-top:12px;font-size:10px}
  @media(max-width:620px){.stat-cards{grid-template-columns:repeat(2,minmax(0,1fr))}}
</style>
