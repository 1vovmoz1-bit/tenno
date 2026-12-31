<script>
  import {legacyProfile, metric, modeName, damageName} from './catalog-combat.mjs';
  let {item, stale=false}=$props();
  let selected=$state(0), chooser=$state();
  let profile=$derived(item.combat ?? legacyProfile(item));
  let modes=$derived(profile?.modes || []);
  let mode=$derived(modes[selected]);
  let damage=$derived(Object.entries(mode?.damage || {}).sort((a,b)=>b[1]-a[1]));
  let frame=$derived(profile?.kind==='frame');
  let melee=$derived(profile?.kind==='melee');
  let pellets=$derived(mode?.name==='Normal Attack' && profile?.multishot>1);
  let frameRows=$derived([['Здоровье',profile?.health,''],['Щиты',profile?.shield,''],['Броня',profile?.armor,''],['Энергия',profile?.power,''],['Скорость бега',profile?.sprintSpeed,'']]);
  let combatRows=$derived([['Шанс крита',mode?.crit_chance,'%'],['Крит. множитель',mode?.crit_mult,'×'],['Шанс статуса',mode?.status_chance,'%'],[melee?'Скорость атаки':'Темп огня',mode?.speed,melee?'':' /с']]);
  let baseRows=$derived(melee?[['Дальность',profile?.range,' м'],['Тяжёлый удар',profile?.heavyAttackDamage,''],['Подготовка удара',profile?.windUp,' с'],['Длительность комбо',profile?.comboDuration,' с']]:[['Магазин',profile?.magazineSize,''],['Перезарядка',profile?.reloadTime,' с'],['Мультивыстрел',profile?.multishot,'']]);
  function pick(i){selected=i; chooser.open=false; chooser.querySelector('summary')?.focus();}
</script>

{#snippet readouts(rows)}
  <dl class="readouts">{#each rows as [label,value,unit]}
    <div><dt>{label}</dt><dd class:unknown={value==null}>{metric(value,unit)}</dd></div>
  {/each}</dl>
{/snippet}
{#if profile}
  <section class="combat" aria-label={frame?'Параметры экипировки':'Боевые характеристики'}>
    <header><span aria-hidden="true">❖</span> {frame?'Параметры экипировки':'Боевые характеристики'}</header>
    {#if frame}
      {@render readouts(frameRows)}
    {:else}
      {#if modes.length>1}
        <details class="modes" bind:this={chooser}>
          <summary><span>Атака · {selected+1}/{modes.length}</span><b>{modeName(mode.name,selected)}</b><i aria-hidden="true">⌄</i></summary>
          <div class="choices">{#each modes as opt,i}
            <button type="button" aria-pressed={i===selected} onclick={()=>pick(i)} title={opt.name}>{modeName(opt.name,i)}</button>
          {/each}</div>
        </details>
      {:else if mode}<div class="single">{modeName(mode.name)}</div>{/if}
      <div class="damage">
        <div class="damage-heading"><span>{pellets?'Урон одного снаряда':'Базовый урон атаки'}</span><b class:unknown={mode?.total==null}>{metric(mode?.total)}</b></div>
        {#if damage.length}
          <ul>{#each damage as [key,value]}
            <li><span>{damageName(key)}</span><b>{metric(value)}</b></li>
          {/each}</ul>
        {:else if mode?.total!=null}<small>Состав урона не указан.</small>{/if}
      </div>
      {@render readouts(combatRows)}
      <div class="subhead">Параметры базового оружия</div>
      {@render readouts(baseRows)}
    {/if}
    <footer>WFCD · без модов{stale?' · сохранённая копия':''}</footer>
  </section>
{/if}

<style>
  .combat{color:#f3eee1;padding:13px 0 2px;font:13px/1.35 var(--tt-ui,'Segoe UI',sans-serif);min-width:0}
  header,.subhead{color:#f0d7a9;font-weight:650}header{font:500 17px/1.2 Georgia,serif;display:flex;align-items:center;gap:7px;margin-bottom:8px}header span{font-size:13px;color:#c5a16a}
  .modes,.single{background:linear-gradient(100deg,#123332,#101f27);border-block:1px solid #536963}
  summary,.single{padding:7px 8px}summary{cursor:pointer;display:grid;grid-template-columns:1fr auto;align-items:center;column-gap:5px}
  summary::-webkit-details-marker{display:none}summary span{grid-row:1;grid-column:1;color:#9ebeb5;font-size:11px}summary b{grid-column:1;grid-row:2;color:#dbf8e9}summary i{grid-column:2;grid-row:1/3;font-size:20px;color:#e3c18a}
  .single{color:#c6e8df}.choices{display:flex;flex-wrap:wrap;gap:5px;padding:2px 6px 8px}.choices button{height:auto;min-width:0;white-space:normal;text-align:left;background:#102527;color:#d4e4dd;border:1px solid #4f6966;border-radius:3px;padding:4px 7px;font:inherit;cursor:pointer}
  .choices button[aria-pressed=true]{border-color:#9dd8c2;color:#d3ffee}.choices button:focus-visible,summary:focus-visible{outline:2px solid #e6ca8f;outline-offset:-2px}
  .damage{padding:9px 10px 8px;border-left:2px solid #b89a5c;background:linear-gradient(110deg,#3b3426,#1c292a 84%);margin-top:7px}
  .damage-heading{display:flex;align-items:center;justify-content:space-between;gap:8px;font-size:13px}.damage-heading>b{color:#ffe0a2;font:600 26px/1.1 Georgia,serif;font-variant-numeric:tabular-nums}
  ul{list-style:none;padding:0;margin:6px 0 0;display:flex;gap:3px 12px;flex-wrap:wrap}li{display:flex;gap:4px;align-items:baseline;color:#dddbcb;font-size:12px}li b{color:#f6e8c9;font-variant-numeric:tabular-nums}
  .readouts{margin:0;display:grid;grid-template-columns:repeat(auto-fit,minmax(min(103px,100%),1fr));gap:4px 7px;padding:7px 0 2px}
  .readouts div{padding:3px 0;border-bottom:1px solid #42515285}.readouts dt{color:#adc8c3;font-size:12px}.readouts dd{margin:1px 0 0;color:#e6f4ea;font-size:16px;font-weight:650;font-variant-numeric:tabular-nums}
  .subhead{font-size:12px;margin:9px 0 -4px}.readouts dd.unknown,.damage-heading>b.unknown{font:normal 12px/1.5 var(--tt-ui,'Segoe UI',sans-serif);color:#bfcbc7}
  .combat footer,.damage small{position:static;display:block;margin:6px 0 0;padding:0;background:none;color:#b5c3be;font-size:11px;border:0}
</style>

