<script>
  import {onDestroy} from 'svelte';
  import {magnitude} from './rivens.mjs';

  let pair=$state(true), texts=$state(['','']), cards=$state([]);
  let busy=$state(false), message=$state('');
  let generation=0;
  const normalized=s=>s?.trim().toLowerCase().replaceAll('ё','е');
  const signature=a=>(a.stat_id || normalized(a.name))+'|'+a.unit;
  const changes=$derived.by(()=>{
    const rows=new Map();
    for(const [i,card] of cards.entries()){
      for(const attr of card.attributes){
        const id=signature(attr);
        if(!rows.has(id))rows.set(id,{name:attr.name,values:['—','—'],bow:false});
        const row=rows.get(id);
        row.values[i]=magnitude(attr);
        row.bow ||= attr.bow_multiplier === 2;
      }
    }
    return [...rows.values()];
  });

  function preview(result){
    cards=result.cards;
    pair=cards.length===2;
    texts=[cards[0].text,cards[1]?.text??''];
    message=cards.some(c=>c.attributes.length<2)?'Мало читаемых свойств. Проверь текст и знаки вручную.':'';
  }
  function invalidate(){
    message='';
    cards=[];
  }
  async function scan(image=false){
    const id=++generation;
    busy=true;
    message='';
    if(!image)cards=[];
    try{
      const result=image?await window.tenno.rivenImage(pair):
        await window.tenno.call('riven_ocr',{texts:texts.slice(0,pair?2:1)});
      if(id!==generation||result?.cancelled)return;
      if(!result?.ok)throw Error(result?.error || 'Нет ответа OCR');
      preview(result.data);
    }catch(error){
      if(id===generation)message=error.message+' Можно ввести текст вручную.';
    }finally{
      if(id===generation)busy=false;
    }
  }
  onDestroy(()=>generation++);
</script>

<details>
  <summary>Сравнение роллов · OCR RU / EN</summary>
  <p>Ручной локальный предпросмотр без сохранения. Автоматический захват отключён до проверки реальных кадров. Сверь значения с игрой. Знак свойства сам по себе не определяет пользу.</p>
  <label><input type="checkbox" disabled={busy} bind:checked={pair} onchange={invalidate}/> Две карты рядом · старая слева</label>
  <button type="button" disabled={busy} onclick={()=>scan(true)}>Выбрать снимок PNG до 8 МБ</button>
  <div class="cards">
    {#each (pair?['Старый ролл','Новый ролл']:['Карта']) as title,i}
      <label>{title}
        <textarea disabled={busy} rows="6" maxlength="2400" bind:value={texts[i]} oninput={invalidate}
          placeholder={'Оружие: …\nРанг: …\nЦиклы: …\n+…% Урон\n−…% Отдача'}></textarea>
        {#if cards[i]}
          <b>{cards[i].weapon || 'Оружие не определено'}</b>
          <span>Ранг {cards[i].rank??'—'} · Циклы {cards[i].cycles??'—'}</span>
        {/if}
      </label>
    {/each}
  </div>
  <button disabled={busy || !texts[0].trim() || (pair && !texts[1].trim())} onclick={()=>scan()}>{busy?'Чтение…':'Разобрать текст'}</button>
  {#if message}<p role="status">{message}</p>{/if}
  {#if cards.length===2 && (!cards[0].weapon || !cards[1].weapon || normalized(cards[0].weapon)!==normalized(cards[1].weapon)
    || cards[0].rank==null || cards[0].rank!==cards[1].rank)}
    <p>Совпадение оружия и ранга не подтверждено. Проверь обе карты.</p>
  {/if}
  {#each changes as row}
    <div class="line"><span>{row.name}{#if row.bow}<small> · ×2 для луков (не применено)</small>{/if}</span><b>{row.values.slice(0,cards.length).join(' → ')}</b></div>
  {/each}
</details>

<style>
  details{min-width:0;background:var(--tt-panel);border:1px solid var(--tt-line);padding:12px 16px;color:var(--tt-muted);font:500 13px/1.5 var(--tt-ui)}
  summary,b{color:var(--tt-gold)}
  summary,button{cursor:pointer}
  .cards,.line{display:flex;flex-wrap:wrap;gap:8px;justify-content:space-between;margin-top:8px}
  .cards label{display:grid;flex:1 1 190px;min-width:0}
  label{display:block;margin:6px 0}
  input,textarea,button{max-width:100%;font:inherit;color:var(--tt-heading)}
  textarea,button{padding:7px;background:var(--tt-well);border:1px solid var(--tt-line);border-radius:8px}
  textarea{resize:vertical;min-width:0}
  button{margin-top:7px;color:var(--tt-gold)}
  button:disabled{opacity:.55}
</style>
