<script>
  import {relicArt, runeArt} from '../../relic-art.mjs';
  import {createRelicPlanner, gradeLabel, legacyRequiem} from './planner.mjs';
  import {masteryTargets} from './advice.mjs';
  import {advise, chooseOption, estimate, filterStock, format, goals, gradeEffect, groupStock, percent, rewardFocus} from './decisions.mjs';

  let {snapshot, initialSquad = [], onwanted, onrefresh, onselect, sourceState = {}} = $props();
  let query = $state(''), rotation = $state('all'), mode = $state('platinum'), identical = $state(false);
  let chosen = $state(''), origin = $state(''), target = $state(''), limit = $state(35);
  let inspecting = $state(0), rosterOpen = $state(false);
  let initialWanted = $derived(snapshot?.wanted);
  let wanted = $derived(Array.isArray(initialWanted) ? [...new Set(initialWanted)] : []);
  let slots = $derived(initialSquad.slice(0,3)), size = $derived(1 + Math.min(3,initialSquad.length));
  let squad = $derived(Array.from({length:size-1}, (_,i) => slots[i]));
  const soloPlanner = createRelicPlanner(), squadPlanner = createRelicPlanner(), nobody = [];
  let tick = $state(0);
  let goal = $derived(mode === 'mastery' ? 'wanted' : mode);
  let mastery = $derived(masteryTargets(snapshot?.context));
  let targets = $derived(mode === 'mastery' ? mastery : wanted);
  let data = $derived({...snapshot, wanted:targets});
  let shared = $derived(identical && size > 1);
  let groupData = $derived(shared ? {...data, identical:size} : data);
  let solo = $derived(soloPlanner(data,nobody,Math.max(tick,Date.now()/1000)));
  let team = $derived(size === 1 ? solo : squadPlanner(groupData,shared ? nobody : squad,Math.max(tick,Date.now()/1000)));
  $effect(() => {
    const next = [solo.nextExpiry,team.nextExpiry].filter(n => n != null);
    if (!next.length) return;
    const timer = setTimeout(() => {tick = Date.now()/1000;}, Math.min(2147483647,Math.max(1,Math.ceil(Math.min(...next)*1000-Date.now()))));
    return () => clearTimeout(timer);
  });
  let all = $derived(groupStock(solo,team,goal));
  let visible = $derived(filterStock(all,query,rotation));
  let card = $derived(visible.find(g => g.id === chosen) ?? visible[0]);
  let own = $derived(chooseOption(card, card?.id === chosen ? origin : '', card?.id === chosen ? target : ''));
  let busy = $derived(!!own && sourceState.id === own.id && sourceState.busy);
  let error = $derived(own && sourceState.id === own.id ? sourceState.error : '');
  let variants = $derived(card?.rows.filter(v => v.from === own?.from) ?? []);
  let effect = $derived(gradeEffect(variants.find(v => !v.cost)?.table,own?.table));
  let scored = $derived(own && team.options.find(o => o.key === own.key));
  let complete = $derived(shared || squad.every(a => !!a?.id && !!a?.state));
  let sameFamily = $derived(shared || !own || squad.every(a => !a || a.id.startsWith('Requiem ') === own.id.startsWith('Requiem ')));
  let action = $derived(own && mode === 'mastery' && !targets.length
    ? {title:'Нет подтверждённых недостающих деталей',why:'Проверь состав наборов, запасы и отметки мастерства в коллекции.'}
    : own && advise({row:own,scored,goal,size,wantedCount:targets.length,traces:solo.traces,complete,sameFamily,best:card.best}));
  let opened = $derived(own ? [own.table,...(complete && sameFamily ? team.allies : [])] : []);
  let viewed = $derived(opened[inspecting] ?? opened[0]);
  let focus = $derived(viewed && rewardFocus(viewed,goal));
  let issues = $derived([...new Set([...team.issues,...((scored ?? own)?.issues ?? [])])]);
  let rewardNames = $derived(new Map(solo.tables.flatMap(t => t.rewards.map(r => [r.id,r.name]))));
  const priceTime = new Intl.DateTimeFormat('ru-RU', {day:'2-digit',month:'2-digit',year:'numeric',hour:'2-digit',minute:'2-digit',timeZone:'UTC'});
  const describePrice = q => !q ? 'Нет цены с подтверждённым источником' : q.source + ' · ' +
      (q.checked == null ? 'время неизвестно' : priceTime.format(q.checked * 1000) + ' UTC') +
      (q.future ? ' · дата в будущем' : q.stale === true ? ' · устарела' : q.stale === false ? ' · свежая' : ' · актуальность неизвестна');
  const labelPlayer = i => i ? 'Союзник ' + i : 'Моя реликвия';
  function pick(item) {
    chosen = item.id; origin = ''; target = ''; inspecting = 0;
    onselect?.(item.id,item.defaultRow.table.rewards.length ? null : 'table');
  }
  function selectGrade(row) { chosen = card.id; origin = row.from; target = row.state; inspecting = 0; onselect?.(row.id,row.table.rewards.length ? null : 'table'); }
  function search() { limit = 35; inspecting = 0; }
  function ally(i,value) {
    const t = solo.tables.find(t => t.key === value);
    const next = slots.slice(); next[i] = t ? {id:t.id,state:t.state} : undefined; slots = next;
    inspecting = 0;
  }
  function toggle(id) {
    if (card) { chosen = card.id; origin = own.from; target = own.state; }
    wanted = wanted.includes(id) ? wanted.filter(r => r !== id) : [...wanted,id];
    onwanted?.(wanted);
  }
  function refreshSelected() {
    if (!own || busy) return;
    chosen = own.id; origin = own.from; target = own.state;
    onselect?.(own.id, own.table.rewards.length ? 'prices' : 'table');
  }
</script>

<section class="rp" aria-label="Планировщик реликвий">
  <header class="ledger-top">
    <div><span class="overline">АРХИВ БЕЗДНЫ</span><h2>Какую реликвию открыть?</h2></div>
    <div class="balance" title="Запас для улучшения одной твоей реликвии"><span>Отголоски Бездны</span><strong>{format(solo.traces)}</strong></div>
  </header>
  {#if !all.length}
    <div class="plate blank"><h3>В снимке нет реликвий для открытия</h3>
      <p>Синхронизируй инвентарь. Для расчёта нужны количество и текущее улучшение каждой реликвии.</p>
      {#if onrefresh}<button class="op" disabled={busy} onclick={() => onrefresh()}>Перечитать инвентарь планировщика</button>{/if}
      {#if issues.length}<details><summary>Что известно о снимке</summary>{#each issues as issue}<p>{issue}</p>{/each}</details>{/if}
    </div>
  {:else}
    <div class="decision-goals" role="group" aria-label="Цель открытия"><span>Что ищешь?</span>
      {#each Object.entries({...goals,mastery:'Мастерство'}) as [key,label]}
        <button class="goal" type="button" aria-pressed={mode === key} onclick={() => {mode=key; chosen=''; origin='';target='';inspecting=0;}}>
          {#if key === 'platinum' || key === 'ducats'}<img alt="" width="17" height="17" src={'./wukong/ui/'+key+'.png'}/>{:else}<span aria-hidden="true">{key === 'wanted' ? '☆' : '◇'}</span>{/if}{label}
        </button>
      {/each}
    </div>
    {#if mode === 'mastery'}<p class="annotation">Шанс получить недостающую деталь для неосвоенного снаряжения. Учитываются подтверждённые наборы, запас и отметки коллекции. Мастерство даёт прокачка.</p>{/if}
    <div class="decision-panes">
      <section class="relic-library plate" aria-label="Реликвии в инвентаре">
        <header><span class="overline">01 · ИНВЕНТАРЬ</span><h3>Мои реликвии <small>{all.length}</small></h3></header>
        <label class="find"><span>Найти реликвию или награду</span><input type="search" bind:value={query} oninput={search} placeholder="Лит Z1, Этерна, название детали…"/></label>
        <details class="filter"><summary>Фильтр ротации{rotation !== 'all' ? ' · включён' : ''}</summary>
          <label>Доступность в ротации<select bind:value={rotation} onchange={search}>
            <option value="all">Любая</option><option value="false">В ротации</option><option value="true">Вне ротации</option><option value="null">Статус неизвестен</option>
          </select></label>
        </details>
        <div class="choices">
          {#each visible.slice(0,limit) as item (item.id)}
            <button type="button" class="result" aria-pressed={card?.id === item.id} onclick={() => pick(item)}>
              <img src={relicArt(item) || './wukong/navigation/relics.png'} width="42" height="42" alt=""/>
              <span><b>{item.name}</b><small>{item.best ? estimate(item.best,goal) + (goal === 'wanted' ? ' · шанс' : ' в среднем') :
                !item.known ? 'Награды не загружены' : goal === 'platinum' ? (item.defaultRow.priceWarnings.join(' · ') || 'Нет оценки открытия') : 'Нет оценки открытия'}</small></span>
              <strong title="Количество в инвентаре">×{item.quantity}</strong>
            </button>
          {:else}
            <p class="quiet">Ничего не найдено. По награде можно искать, когда её список уже загружен.</p>
            <button class="op" onclick={() => {query='';rotation='all';search();}}>Сбросить поиск и фильтр</button>
          {/each}
          {#if visible.length > limit}<button class="op" onclick={() => limit += 35}>Показать ещё · {visible.length-limit}</button>{/if}
        </div>
      </section>
      {#if card && own}
        <section class="decision-detail plate" aria-label="Выбранное открытие">
          <header class="relic-hero">
            <div class="seal"><img width="74" height="74" alt="" src={relicArt(own.table) || './wukong/navigation/relics.png'}/></div>
            <div><span class="overline">02 · ВЫБРАННАЯ РЕЛИКВИЯ</span><h3>{card.name}</h3>
              <p>{gradeLabel(own.from)} · в наличии {own.quantity} шт.{legacyRequiem(card.id) ? ' · у Палладино' : ''}</p>
            </div>
          </header>
          {#if card.stock.length > 1}
            <label class="stock-select">Какой запас использовать
              <select value={own.from} onchange={e => selectGrade(card.stock.find(s => s.from === e.currentTarget.value))}>
                {#each card.stock as s}<option value={s.from}>{gradeLabel(s.from)} · {s.quantity} шт.</option>{/each}
              </select>
            </label>
          {/if}
          <div class="refine">
            {#if own.state === 'Unrefinable'}<p>Этерна открывается без улучшения: отголоски не нужны.</p>
            {:else}
              <span class="field-title">Улучшение перед открытием</span>
              <div class="grades" role="group" aria-label="Предварительный выбор улучшения">
                {#each variants as v (v.key)}
                  <button type="button" aria-pressed={own.key === v.key} onclick={() => selectGrade(v)}>
                    <b>{gradeLabel(v.state)}</b><small>{v.cost ? v.cost + ' отг.' : 'Как есть · 0 отг.'}</small>
                  </button>
                {/each}
              </div>
              {#if effect}<p class="effect">{effect.name}: {format(effect.from)} % → <b>{format(effect.to)} %</b> с одной реликвии.</p>{/if}
            {/if}
          </div>
          <details class="roster" bind:open={rosterOpen}>
            <summary><b>{size === 1 ? 'Играю соло' : 'Отряд · ' + size + ' игрока'}</b><span>Настроить отряд</span></summary>
            <p>Укажи число игроков с реликвиями, включая себя. Каждый вскрывает одну; ты выбираешь одну награду из выпавших.</p>
            <div class="party" role="group" aria-label="Игроков с реликвиями">{#each [1,2,3,4] as n}
              <button type="button" aria-pressed={size === n} onclick={() => {size=n;inspecting=0;origin='';target='';}}>{n === 1 ? 'Соло' : n + ' игрока'}</button>
            {/each}</div>
            {#if size > 1}
              <button type="button" class="op" aria-pressed={identical} onclick={() => {identical=!identical; inspecting=0; origin=''; target='';}}>
                {identical ? '✓ ' : ''}У всех такая же реликвия и качество
              </button>
              {#if shared}<p>Сравниваем {size} одинаковых реликвии. Отголоски считаются только для тебя.</p>{/if}
            {/if}
            {#each (shared ? [] : squad) as a,i}
              <label>{labelPlayer(i+1)} · реликвия и улучшение
                <select value={a ? JSON.stringify([a.id,a.state]) : ''} onchange={e => ally(i,e.currentTarget.value)}>
                  <option value="">Выбери реликвию союзника</option>
                  {#if a && !solo.tables.some(t => t.id === a.id && t.state === a.state)}
                    <option value={JSON.stringify([a.id,a.state])}>Таблица не загружена</option>
                  {/if}
                  {#each solo.tables as t (t.key)}<option value={t.key}>{t.label}</option>{/each}
                </select>
              </label>
            {/each}
          </details>
          <section class="instruction" aria-live="polite">
            <span class="overline">СЛЕДУЮЩИЙ ШАГ{action.best ? ' · ЛУЧШИЙ РАСЧЁТ ДЛЯ ЭТОЙ РЕЛИКВИИ' : ''}</span>
            <h4>{action.title}</h4><p>{action.why}</p>
            {#if onselect && (!own.table.rewards.length || (goal === 'platinum' && scored?.priceWarnings?.length))}
              <button class="op main-op" onclick={refreshSelected} disabled={busy}>{busy ? 'Загружаю…' : own.table.rewards.length ? 'Проверить цены этой реликвии' : 'Загрузить награды'} · {card.name}</button>
            {/if}
            {#if error}<p class="load-error" role="status">{error} Можно повторить запрос или выбрать другую реликвию.</p>{/if}
          </section>
          {#if own.table.rewards.length}
            <section class="rewards">
              <div class="rewards-heading"><h4>Что может выпасть</h4>
                {#if opened.length > 1}<label>Чья реликвия<select bind:value={inspecting}>{#each opened as t,i}<option value={i}>{labelPlayer(i)} · {t.name}</option>{/each}</select></label>{/if}
              </div>
              <p class="annotation">Шанс для одной реликвии · {gradeLabel(viewed.state)}. Звезда отмечает нужный предмет.</p>
              {#each viewed.rewards as reward, i (i)}
                <div class="drop" class:valuable={focus === reward}>
                  <button type="button" class="wish" aria-label={'Желанная награда: '+reward.name} aria-pressed={wanted.includes(reward.id)}
                    title={reward.unmapped ? 'Нет точного соответствия предмету' : wanted.includes(reward.id) ? 'Убрать из желанных' : 'Отметить как желанную'}
                    disabled={reward.unmapped && !wanted.includes(reward.id)} onclick={() => toggle(reward.id)}>{wanted.includes(reward.id) ? '★' : '☆'}</button>
                  {#if runeArt(reward)}<img width="23" height="23" alt="" src={runeArt(reward)}/>{/if}
                  <div class="drop-name"><b>{reward.name}</b>
                    {#if snapshot?.context?.[reward.id]?.owned != null}<small>В наличии {snapshot.context[reward.id].owned}</small>{/if}
                    {#if mode === 'mastery' && reward.wanted}<small>Для мастерства</small>
                    {:else if focus === reward}<small>{goal === 'wanted' ? 'Нужная награда' : goal === 'platinum' ? 'Лучшая цена в реликвии' : 'Больше всего дукатов'}</small>{/if}
                  </div>
                  <span class="chance">{format(reward.chance)} %</span>
                  <span class="value" title={goal === 'platinum' ? describePrice(reward.quote) : ''}>
                    {#if goal === 'ducats'}{reward.ducats == null ? 'Нет оценки' : format(reward.ducats) + ' дук.'}
                    {:else if goal === 'platinum'}{reward.platinum == null ? 'Нет цены' : format(reward.platinum) + ' пл.'}{#if reward.quote?.stale}<small>устарела</small>{/if}{/if}
                  </span>
                </div>
              {/each}
            </section>
          {/if}
          <details class="fineprint source">
            <summary>Подробности: данные, цены и желанные награды</summary>
            {#if onselect && own.table.rewards.length}<button class="op" onclick={refreshSelected} disabled={busy}>{busy ? 'Обновляю…' : 'Обновить награды и цены'} · {card.name}</button>{/if}
            <p>Улучшения и отряд здесь только сравниваются: реликвии и отголоски не расходуются.</p>
            {#if viewed?.rewards.length}<p>Шансы: {viewed.id.startsWith('Requiem ') ? 'справочник Реквием' : 'таблица выпадения WFCD'}. Оценка в платине не гарантирует продажу.</p>
              {#each viewed.rewards as r,i (i)}<p>{r.name} · {describePrice(r.quote)}</p>{/each}{/if}
            {#each issues as issue}<p>{issue}</p>{/each}
            <p>Желанные награды: {wanted.length}</p>
            {#each wanted as id}<button class="op" onclick={() => toggle(id)} aria-label={'Убрать из желанных: '+(rewardNames.get(id) ?? 'Неизвестный предмет')}>★ {rewardNames.get(id) ?? 'Неизвестный предмет'} · убрать</button>{/each}
          </details>
        </section>
      {/if}
    </div>
  {/if}
</section>

<style>
  .rp{--gold:var(--tt-gold,#f3cb85);--jade:var(--tt-jade,#8ddabe);--ink:var(--tt-paper,#e7e8d9);--dim:var(--tt-muted,#b3c2c3);--edge:#92805a8c;container-type:inline-size;min-width:0;color:var(--ink);font:14px/1.35 var(--tt-ui,'Segoe UI',sans-serif);font-variant-numeric:tabular-nums;color-scheme:dark}
  .rp *{box-sizing:border-box;min-width:0}
  .rp :is(h2,h3,h4,p){margin:0}.rp :is(h2,h3,h4){color:var(--tt-heading,#f6dfaf);font:500 22px/1.13 var(--tt-serif,Georgia,serif);text-transform:none;letter-spacing:normal}
  .rp :is(button,input,select){min-height:0;border-radius:3px;font:inherit;letter-spacing:normal;text-transform:none;color:inherit;box-shadow:none}
  .rp :is(button,summary){cursor:pointer}.rp :is(button,input,select,summary):focus-visible{outline:2px solid var(--jade);outline-offset:-2px}
  .rp button:disabled{opacity:.55;cursor:default}
  .rp :is(input,select){width:100%;border:1px solid #6e807c;background:#0b1c22;color:var(--ink);padding:7px 8px}
  .ledger-top,.decision-goals,.roster summary,.rewards-heading,.balance,.party,.grades{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
  .ledger-top{justify-content:space-between;padding:1px 5px 8px;border-bottom:1px solid var(--edge)}
  .overline{color:var(--jade);font:600 10px/1.3 var(--tt-ui,'Segoe UI',sans-serif);letter-spacing:.13em}
  .ledger-top h2{font-size:clamp(22px,2.1cqw,31px);margin-top:2px}
  .balance{color:var(--dim);font-size:12px}.balance strong{color:var(--jade);font-size:19px}
  .decision-goals{margin:8px 0 11px}.decision-goals>span,.field-title{font-size:12px;color:var(--dim);font-weight:600}
  .goal,.grades button,.party button,.op{border:1px solid #697b716e;background:linear-gradient(140deg,#19323a,#10222a);padding:6px 11px}
  .goal{display:inline-flex;align-items:center;gap:5px}.goal>span{color:var(--gold);line-height:1;font-size:19px}
  .rp button[aria-pressed=true]:not(.wish){color:var(--gold);border-color:#c3a366;background:linear-gradient(115deg,#344741,#172d31);box-shadow:inset 0 -2px #cba663}
  .decision-panes{display:grid;grid-template-columns:minmax(200px,.68fr) minmax(0,1.58fr);gap:clamp(8px,1vw,16px);align-items:start}
  .plate{border:1px solid var(--edge);border-radius:4px;background:var(--plan-metal,linear-gradient(120deg,#1b333b,#0d1d25));box-shadow:var(--plan-rim,inset 0 1px #dac68b44,0 3px 8px #0006);overflow:hidden}
  .relic-library>header,.find,.filter{display:block;margin:11px 12px}.relic-library h3 small{color:var(--dim);font:12px var(--tt-ui);vertical-align:middle}
  .find span,.roster label,.filter label,.stock-select,.rewards-heading label{display:block;color:var(--dim);font-size:12px}.find input,.filter select,.roster select,.stock-select select{margin-top:3px}
  .filter{font-size:12px;color:var(--dim)}.choices{overflow-y:auto;max-height:clamp(232px,52vh,560px);padding:0 6px 6px;scrollbar-width:thin}
  .rp .result{width:100%;display:grid;grid-template-columns:42px minmax(0,1fr) max-content;gap:8px;align-items:center;text-align:left;background:transparent;border:0;border-top:1px solid #88a09c40;padding:7px 8px;color:var(--ink)}
  .result b,.result small,.grades small,.drop small{display:block}.result b{font-size:15px}.result strong{color:var(--jade);font-weight:500}.result small,.grades small,.annotation,.quiet,.relic-hero p,.fineprint p{color:var(--dim);font-size:12px}
  .rp .result:not([aria-pressed=true]):hover,.op:hover,.grades button:hover,.party button:hover,.goal:hover{background:#294644}
  .relic-hero{display:flex;gap:12px;align-items:center;padding:11px 15px;border-bottom:1px solid var(--edge);background:url('/wukong/archive/diadem.svg') top -6px right 12px/110px no-repeat,linear-gradient(105deg,#254442,#10262d 70%)}
  .seal{width:75px;flex:none;display:grid;place-items:center;background:url('/wukong/archive/aureole.svg') center/contain no-repeat}.seal img{width:65px;height:60px;object-fit:contain;filter:drop-shadow(0 1px 6px #ddb87255)}
  .relic-hero h3{font-size:clamp(23px,2.3cqw,32px);margin:2px 0}
  .refine,.stock-select,.roster,.instruction,.rewards,.fineprint{padding:9px 14px}
  .refine .effect{font-size:12px;color:var(--dim);margin-top:5px}.effect b{color:var(--jade)}.refine p,.roster p,.instruction p,.fineprint{font-size:13px}.refine .grades{margin-top:4px;gap:5px}.grades button{padding:4px 8px;text-align:left}.grades b{font-weight:500;font-size:12px}.grades small{font-size:10px}
  .roster,.fineprint{border-top:1px solid #85958a4d;color:var(--dim)}.roster summary{display:list-item}.roster summary>b{color:var(--ink);font-weight:550;margin-right:8px}.roster summary>span{font-size:12px;color:var(--gold)}
  .roster p,.party,.roster label,.fineprint p,.fineprint .op{margin-top:7px}.party button{font-size:12px;padding:4px 8px}
  .instruction{margin:0 10px 5px;padding:10px 13px;background:linear-gradient(100deg,#25443d,#142b2e);border:1px solid #acca9958;border-left:3px solid var(--jade)}
  .instruction h4,.rewards h4,.blank h3{font-size:19px;margin:3px 0}.instruction .load-error{color:#ffd7a0;margin-top:6px}.instruction p{line-height:1.45;color:#dce7dc}.op{color:var(--gold);font-size:12px}.main-op{margin-top:7px;border-color:#bc995a}
  .rewards{padding-top:5px}.rewards-heading{justify-content:space-between}.rewards-heading label{display:flex;align-items:center;gap:6px}.rewards-heading select{width:auto;max-width:180px;padding:4px}
  .annotation{margin:3px 0 6px!important}
  .drop{display:flex;align-items:center;gap:6px;min-height:35px;padding:4px 5px;border-top:1px solid #8a9b8338}
  .drop-name{flex:1;overflow-wrap:anywhere}.drop-name b{font-weight:500;font-size:13px}.drop small{color:var(--gold);font-size:10px}
  .valuable{background:linear-gradient(90deg,#72673a36,transparent)}.chance,.value{flex:none;font-size:12px;text-align:right}.chance{color:var(--jade)}.value:not(:empty){width:68px;color:var(--gold)}
  .wish{padding:0;background:transparent;border:0;color:var(--dim);min-width:24px!important;font:20px/1.3 sans-serif!important}.wish[aria-pressed=true]{color:var(--gold)}
  .fineprint{font-size:12px;overflow-wrap:anywhere}.blank,.quiet{padding:12px}.blank p,.blank details,.blank button{margin-top:8px}
  @container(max-width:820px){.decision-panes{grid-template-columns:minmax(180px,.57fr) minmax(0,1.4fr)}.relic-hero{padding:7px 10px;gap:6px}.seal{width:53px}.seal img{width:50px;height:47px}.grades button{padding:3px 6px}.refine,.stock-select,.roster,.rewards,.fineprint{padding:6px 9px}.instruction{padding:7px 9px}.rp .result{grid-template-columns:31px minmax(0,1fr) max-content;gap:4px;padding:6px 3px}.result img{width:30px;height:30px}.decision-goals{margin-block:5px}.chance,.value{font-size:11px}}
  @container(max-width:605px){.decision-panes{grid-template-columns:1fr}.choices{max-height:165px}.ledger-top{gap:4px}.balance{font-size:11px}.goal{padding:4px 7px}.relic-library>header,.filter,.find{margin:6px 10px}}
</style>
