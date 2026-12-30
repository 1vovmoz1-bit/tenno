<script>
  import {onMount} from 'svelte';
  let {rows,showWorldOverlay,onOcr}=$props();
  let bindings=$state({}), editing=$state(''), candidate=$state(''), busy=$state('');
  let errors=$state({}), positions=$state({});
  const display=key=>key?.replace('Control','Ctrl');
  const keys=[...'ABCDEFGHIJKLMNOPQRSTUVWXYZ',...Array.from({length:12},(_,i)=>'F'+(i+1))];
  function cancel(){
    if(editing){
      errors[editing]='';
      void window.tenno.recordHotkey(false).catch(()=>{});
    }
    editing='';
    candidate='';
  }
  onMount(()=>{
    if(!window.tenno?.onHotkeyCandidate)return;
    const unsubscribe=window.tenno.onHotkeyCandidate(key=>{
      if(!editing||busy)return;
      if(key===null){cancel();return;}
      candidate=key;
      errors[editing]=key?'':'Нажми Ctrl+Shift и букву или F1–F12. Можно добавить Alt.';
    });
    for(const {id} of rows){
      window.tenno[id+'HotkeyGet']().then(result=>{
        bindings[id]=result;
        errors[id]=result.error||(!result.active?'Сочетание недоступно':'');
      }).catch(()=>errors[id]='Не удалось прочитать сочетание');
    }
    return ()=>{unsubscribe();cancel();};
  });
  async function begin(id){
    editing=id;
    candidate='';
    errors[id]='';
    try{if(await window.tenno.recordHotkey(true))return;}catch{}
    if(editing===id){cancel();errors[id]='Не удалось начать запись. Вернись в окно настроек.';}
  }
  async function save(row,value){
    const id=row.id;
    busy=id;
    try{
      const result=await row.save(value);
      if(!result.ok){errors[id]=result.error;return;}
      bindings[id]={...bindings[id],hotkey:result.hotkey,active:true,error:''};
      if(id==='ocr')onOcr(display(result.hotkey));
      errors[id]='';
      cancel();
    }catch{errors[id]='Не удалось сохранить сочетание';}
    finally{busy='';}
  }
  async function resetPosition(id){
    try{
      const result=await window.tenno.resetOverlayPosition(id);
      positions[id]=result.ok?'Позиция сброшена':result.error;
    }catch{positions[id]='Не удалось сбросить позицию';}
  }
</script>

<svelte:window onblur={cancel}/>
{#each rows as row (row.id)}
  {@const id=row.id}
  {@const binding=bindings[id]}
  <div class="tt-pref-row">
    <div>
      <strong>{row.title}</strong>
      <p>{row.hint}</p>
      {#if id==='overlay'}
        <button class="tt-action-link" disabled={!!editing} onclick={showWorldOverlay}>Показать оверлей на 5 секунд</button>
      {:else if id==='guide'||id==='desk'}
        <button class="tt-action-link" disabled={!!editing} onclick={()=>resetPosition(id)}>Сбросить позицию</button>
        <small role="status">{positions[id]||''}</small>
      {/if}
    </div>
    <div class="key-actions">
      {#if editing===id}
        <kbd aria-live="polite">{display(candidate)||'Нажми сочетание'}</kbd>
        <button class="primary" disabled={!candidate||!!busy} onclick={()=>save(row,candidate)}>Сохранить</button>
        <button disabled={!!busy} onclick={cancel}>Отмена</button>
      {:else}
        <kbd>{display(binding?.hotkey)||'—'}</kbd>
        <button disabled={!!editing||!!busy||!binding} onclick={()=>begin(id)}>Изменить</button>
        <button class="tt-action-link" title={display(binding?.defaultKey)}
          disabled={!!editing||!!busy||!binding||(binding.active&&binding.hotkey===binding.defaultKey)}
          onclick={()=>save(row,binding.defaultKey)}>По умолчанию</button>
      {/if}
    </div>
    {#if editing===id}
      <div class="record-help">
        Ctrl+Shift и буква или F1–F12 · Alt по желанию · Esc для отмены
        <select aria-label="Выбрать сочетание, если нажатие перехвачено другой программой" value={candidate}
          onchange={e=>{candidate=e.currentTarget.value;errors[id]='';}}>
          <option value="">Не записывается?</option>
          {#each ['Control+Shift+','Control+Alt+Shift+'] as prefix}
            {#each keys as key}<option value={prefix+key}>{display(prefix+key)}</option>{/each}
          {/each}
        </select>
      </div>
    {/if}
    {#if errors[id]||(!editing&&binding?.error)}
      <div class="key-error" role="alert">{errors[id]||binding.error}</div>
    {/if}
  </div>
{/each}
<style>
  .key-actions,.record-help{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
  kbd{color:#ebcc99;font:600 13px Consolas,monospace}
  .key-error,.record-help{grid-column:1/-1;font-size:13px}
  .key-error{color:#ffb69e}
  small{margin-left:8px}
</style>
