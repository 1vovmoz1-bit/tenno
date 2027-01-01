<script>
  import {onMount} from 'svelte';
  import ModDuoCard from '../../ModDuoCard.svelte';
  import {modFramePresentation,modPolarity,modUnverifiedRankTicks} from '../../mod-card-theme.mjs';
  import {states,polarityName,propertyLine,instance,shortId} from './rivens.mjs';
  import RivenEditor from './RivenEditor.svelte';
  import RivenComparison from './RivenComparison.svelte';

  import ExplorerPeers from './ExplorerPeers.svelte';
  import {comparable,sameBase,counts,rollDiff,pastedRoll} from './explorer.mjs';

  let {session, storageError, onImport, busy}=$props();
  let paste=$state(''),pasteError=$state('');
  function insert(){
    try{
      const row=pastedRoll(paste,crypto.randomUUID());
      session.manual.unshift(row);session.selected=row.key;
      session.query='';paste='';pasteError='';
    }catch(e){pasteError=e.message;}
  }
  let editing=$state(''), now=$state(Date.now());
  let rows=$derived([...session.manual,...session.imported.map(row=>session.edits[row.key] ?? instance(row))]);
  let item=$derived(rows.find(row=>row.key===session.selected) ?? rows[0]);
  let fromImport=$derived(item?.key.startsWith('import-'));
  $effect(()=>{
    if(item && session.selected!==item.key)session.selected=item.key;
  });
  let title=$derived(item?.weapon || item?.family || 'Мод Разлома');
  let revealed=$derived(item?.riven_state==='unveiled');
  const shown=$derived(rows.filter(r=>[r.weapon,r.family,...r.attributes.map(a=>a.name)].join(' ').toLowerCase().includes(session.query.trim().toLowerCase())));
  const changes=$derived(rollDiff(session.previous,item));
  let lines=$derived(item?.attributes.length ? item.attributes.map(propertyLine) :
    [revealed?'Нет данных о свойствах':'Свойства скрыты']);

  onMount(()=>{
    const timer=setInterval(()=>now=Date.now(),60000);
    return ()=>clearInterval(timer);
  });

  function save(row) {
    if(editing==='offer') {
      session.offers=[{...row,source:'manual'},...session.offers.filter(o=>o.id!==row.id||o.source==='wfm')];
      now=Date.now();
    } else if(editing==='edit') {
      if(sameBase(item,row))session.previous=instance(item);
      if(fromImport) session.edits[row.key]=row;
      else session.manual=session.manual.map(old=>old.key===row.key?row:old);
    } else {
      session.query='';session.manual.unshift(row);
      session.selected=row.key;
    }
    editing='';
  }
</script>

<section class="rivens" aria-label="Моды Разлома и контракты">
  <div class="rail">
    <div class="bar"><h2>Экземпляры</h2><strong>{rows.length}</strong></div>
    <button class="primary" onclick={()=>editing='item'}>+ Ввести вручную</button>
    {#if window.tenno?.chooseInventory}
      <button onclick={onImport} disabled={busy} title="Заменить текущий инвентарь проверенным файлом JSON">Импорт инвентаря</button>
    {/if}
    <details>
      <summary>Вставить ролл</summary>
      <p>Каждое поле с новой строки. Эффект укажи отдельно от знака.</p>
      <textarea aria-label="Данные ролла" rows="8" maxlength="1600" bind:value={paste} placeholder={'Оружие: …\nТип: …\nРанг: …\nЦиклы: …\nБонус +…% Урон\nБонус +…% Мультивыстрел\nШтраф −…% Магазин'}></textarea>
      <button disabled={!paste.trim()} onclick={insert}>Добавить вручную</button>
      {#if pasteError}<p class="warn" role="alert">{pasteError}</p>{/if}
    </details>
    <input type="search" aria-label="Поиск модов Разлома" placeholder="Оружие, тип, свойство" bind:value={session.query}/>
    <div class="list">
      {#each shown as row,i (row.key)}
        <button class:chosen={row.key===item.key} aria-pressed={row.key===item.key} onclick={()=>session.selected=row.key}>
          <span><b>{row.weapon || row.family || 'Мод Разлома'}</b><small>{row.uncertain?'Запись №'+(i+1):shortId(row)}</small></span>
          <small>{states[row.riven_state]}{row.cycles===null?'':' · циклы '+row.cycles}</small>
          {#if row.uncertain}<small class="warn">Нет точного ID {row.count>1?'· ×'+row.count:''}</small>{/if}
        </button>
      {/each}
    </div>
    {#if storageError}<p class="warn" role="alert">Локальное сохранение недоступно. Изменения могут потеряться.</p>
    {:else}<p>Ручные записи сохраняются на этом устройстве. Моды из инвентаря видны только после подтверждённого импорта в текущем сеансе.</p>{/if}
  </div>
  <div class="body">
    <RivenComparison/>
    {#if session.alert}<div class="peers" role="status"><strong>{session.alert}</strong><button onclick={()=>session.alert=''}>Понятно</button></div>{/if}
    {#if item}
      <div class="details">
        <div class="tenno-item-dialog frame">
          <ModDuoCard {item} {title} image="" {lines} version={item.key}
            presentation={modFramePresentation(item)} fusion={[]} rankFallback={modUnverifiedRankTicks(item)}
            rankStage="unknown" polarity={modPolarity(item)} drain={null}/>
        </div>
        <div class="data">
          <div class="bar"><small>{fromImport?(session.edits[item.key]?'ИМПОРТ + РУЧНОЙ ВВОД':'ИМПОРТ'):'РУЧНОЙ ВВОД'}
            {item.uncertain?'':' · '+shortId(item)}</small>
            {#if !item.uncertain}<button onclick={()=>editing='edit'}>{fromImport?'Уточнить':'Изменить'}</button>{/if}
            {#if !fromImport}
              <button onclick={()=>session.manual=session.manual.filter(r=>r.key!==item.key)}>Удалить</button>
            {:else if session.edits[item.key]}
              <button onclick={()=>delete session.edits[item.key]}>Сбросить</button>
            {/if}
          </div>
          <h2>{title}</h2>
          <div class="state">{states[item.riven_state]}</div>
          {#if item.uncertain}<p class="warn">Источник не позволяет однозначно различить экземпляры. При повторном импорте сопоставление невозможно.</p>{/if}
          <dl>
            <div><dt>Оружие</dt><dd>{item.weapon || '—'}</dd></div>
            <div><dt>Семейство</dt><dd>{item.family || '—'}</dd></div>
            <div><dt>Полярность</dt><dd>{polarityName(item.polarity)}</dd></div>
            <div><dt>Циклы</dt><dd>{item.cycles??'—'}</dd></div>
            <div><dt>Ранг</dt><dd>{item.rank??'—'}</dd></div>
            <div><dt>В записи</dt><dd>{item.count} шт.</dd></div>
          </dl>
          {#each item.attributes as attr}
            <div class="effect" class:negative={!attr.positive}><small>{attr.positive?'Бонус':'Штраф'}</small>{propertyLine(attr)}</div>
          {:else}
            <p>{revealed?'В источнике нет готовых значений свойств.':'Свойства доступны только после подтверждения раскрытия.'}</p>
          {/each}
        </div>
      </div>
      {#if comparable(item)}
        <section class="peers">
          <div class="bar"><h2>До и после</h2><button onclick={()=>session.previous=instance(item)}>Запомнить как старый</button></div>
          {#if changes.length}
            <p>Старый · {shortId(session.previous)} · {counts(session.previous)} · циклы {session.previous.cycles} → новый · {shortId(item)} · {counts(item)} · циклы {item.cycles}</p>
            {#each changes as change}
              <div class="bar"><span>{change.positive?'Бонус':'Штраф'} · {change.name}</span><strong>{change.before} → {change.after}</strong></div>
            {/each}
          {:else}
            <p>Запомни старый ролл и выбери или введи новый с тем же оружием, типом и рангом.</p>
          {/if}
        </section>
      {/if}
      <section class="peers">
        <ExplorerPeers {item} {session} {now} onManual={()=>editing='offer'}/>
      </section>
    {:else}
      <div class="empty-state"><h2>Моды Разлома</h2>
        <p>Нет данных об экземплярах. Синхронизируйте инвентарь или введите мод вручную.</p>
        <p>Из импорта используются только проверенные снимки. Ручные записи хранятся отдельно.</p>
      </div>
    {/if}
  </div>
</section>
{#if editing}
  <RivenEditor offer={editing==='offer'} original={editing==='edit'?item:null} current={item} onSave={save} onClose={()=>editing=''}/>
{/if}

<style>
  .rivens{display:grid;grid-template-columns:clamp(195px,19vw,286px) minmax(0,1fr);gap:14px;align-items:start;padding:4px 0 24px;overflow-wrap:anywhere}
  .rail,.details,.peers,.empty-state{background:var(--tt-panel);box-shadow:var(--tt-panel-shadow);border:1px solid var(--tt-line);padding:16px}
  .rail,.body,.list{display:grid;min-width:0;gap:12px}
  .rail{gap:9px}
  .list{max-height:54vh;overflow-y:auto;gap:4px}
  .bar,.list button span{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}
  .list button{height:auto;min-width:0;display:grid;gap:4px;text-align:left;justify-content:stretch;white-space:normal;padding:11px;background:var(--tt-well)}
  .list button.chosen{background:var(--tt-select);border-color:var(--tt-gold);box-shadow:inset 3px 0 var(--tt-gold)}
  .rivens h2,.rivens p,dl,dd{margin:0}
  .rivens :is(small,p,dt){font:500 13px/1.5 var(--tt-ui);color:var(--tt-muted)}
  .rivens .warn,.negative,.negative small{color:var(--tt-red)}
  .details{display:grid;grid-template-columns:248px minmax(0,1fr);align-items:center;gap:clamp(12px,2vw,34px);padding:14px 22px}
  .rivens .frame{width:100%;height:auto;max-height:none;overflow:visible;background:none;border:none;padding:0;box-shadow:none;animation:none}
  .frame :global(.tenno-duo-card[data-mod-family="riven"] .tenno-duo-art){
    background:url('/wukong/archive/aureole.svg') center/95% auto no-repeat,radial-gradient(ellipse,#61417c,#181b32 76%)}
  .data h2,.empty-state h2{color:var(--tt-heading);font:26px/1.3 var(--tt-serif);margin:10px 0 4px}
  .state{color:#dfbaff;font-size:15px}
  dl{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;border-block:1px solid var(--tt-line);padding:16px 0;margin:16px 0}
  dd{font-size:16px;font-weight:600;margin-top:3px}
  .effect{display:flex;align-items:baseline;gap:14px;margin:7px 0;font-size:15px}
  .effect small{min-width:50px}
  .effect:not(.negative),.effect:not(.negative) small{color:var(--tt-jade)}
  .peers,.empty-state{display:grid;gap:10px}
  .peers strong,.rail strong{color:var(--tt-gold)}
  details{padding:9px 0 0;border-top:1px solid var(--tt-line);font-size:14px}
  summary{cursor:pointer;color:var(--tt-heading)}
  details p{margin-top:7px}
  .rail input,.rail textarea{box-sizing:border-box;width:100%;min-width:0;margin:6px 0}
  .rail textarea{resize:vertical;color:var(--tt-heading);background:var(--tt-well);padding:7px;border:1px solid var(--tt-line)}
  .empty-state{padding:36px 24px}
  @media(max-width:1180px){
    .rivens{gap:9px}.details{padding:10px;grid-template-columns:232px minmax(0,1fr)}
    .rail{padding:10px}dl{grid-template-columns:repeat(2,1fr);gap:8px}
  }
  @media(max-width:980px){
    .rivens{grid-template-columns:minmax(0,1fr)}
    .list{grid-template-columns:repeat(auto-fit,minmax(170px,1fr));max-height:170px}
  }
</style>
