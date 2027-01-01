<script>
  import {call} from '../planning-bridge.mjs';
  const tiers={Lith:'Лит',Meso:'Мезо',Neo:'Нео',Axi:'Акси',Requiem:'Реквием'};
  const grades={Intact:'Нетронутая',Exceptional:'Исключительная',Flawless:'Безупречная',Radiant:'Сияющая'};
  let tier=$state('Lith'),code=$state(''),grade=$state('Intact'),action=$state('selected');
  let busy=$state(false),fail=$state(''),rows=$state.raw(null),limit=$state(5);
  async function load(save=false){
    if(busy)return;
    busy=true;fail='';
    try{
      const normalized=code.trim().toUpperCase();
      const name=['ETERNA','ЭТЕРНА'].includes(normalized)?'Eterna':normalized;
      rows=await call('relic_notes',save?{tier,code:name,grade:name==='Eterna'?'Unrefinable':grade,action,key:crypto.randomUUID()}:{});
      if(save)code='';
    }catch(e){fail=e.message;}
    finally{busy=false;}
  }
</script>

<details ontoggle={e=>{if(e.currentTarget.open&&!rows)void load();}}>
  <summary>Выбор и расход реликвий · вручную</summary>
  <p>Запись в журнале не меняет остатки. Полученную награду подтверди отдельно.</p>
  <form onsubmit={e=>{e.preventDefault();void load(true);}}>
    <select aria-label="Действие" bind:value={action}><option value="selected">Выбрал</option><option value="spent">Израсходовал</option></select>
    <select aria-label="Эра" bind:value={tier}>{#each Object.entries(tiers) as [id,title]}<option value={id}>{title}</option>{/each}</select>
    <input required maxlength="8" aria-label="Код реликвии" placeholder={tier==='Requiem'?'I–IV, Этерна':'A13'} bind:value={code}/>
    {#if !/^(eterna|этерна)$/i.test(code.trim())}
      <select aria-label="Улучшение реликвии" bind:value={grade}>{#each Object.entries(grades) as [id,title]}<option value={id}>{title}</option>{/each}</select>
    {/if}
    <button disabled={busy||!code.trim()}>Подтвердить</button>
  </form>
  {#if fail}<p role="alert">{fail}</p>{/if}
  {#each (rows??[]).slice(0,limit) as row}
    <p>{new Date(row.observed*1000).toLocaleString('ru-RU')} · {row.action==='spent'?'Израсходована':'Выбрана'} · {row.name} · {row.grade}</p>
  {/each}
  {#if rows?.length>limit}<button onclick={()=>limit+=10}>Показать ещё</button>{/if}
</details>
<style>
  details{background:var(--tt-panel);padding:12px 16px;margin-block:12px;color:inherit;font-size:14px}
  summary{cursor:pointer;color:var(--tt-gold);font-weight:500}
  p{margin:8px 0;color:var(--tt-muted)}
  form{display:flex;flex-wrap:wrap;gap:8px}
  select,input,button{color:inherit;background:#13272b;border:1px solid #aa956863;border-radius:4px;padding:7px 10px;font:inherit}
  input{width:9em}button{cursor:pointer}button:disabled{opacity:.55}
</style>
