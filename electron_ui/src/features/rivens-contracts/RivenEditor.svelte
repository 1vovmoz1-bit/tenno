<script>
  import {onMount} from 'svelte';
  import {states,polarities,instance} from './rivens.mjs';

  let {offer, current, original, onSave, onClose}=$props();
  let dialog;
  let disclosure=$state('unknown'), error=$state('');
  const blank = () => ({name:'', value:'', unit:'%', positive:true});
  let properties=$state([blank()]);
  onMount(()=>{
    if(offer) disclosure='unveiled';
    if(original) {
      disclosure=original.riven_state;
      if(original.attributes.length) properties=original.attributes.map(attr=>({...attr,value:String(attr.value)}));
    }
    dialog.showModal();
  });

  function submit(event) {
    event.preventDefault();
    const data=new FormData(event.currentTarget);
    const get=key=>String(data.get(key)??'').trim();
    const integer=key=>get(key)==='' ? null : Number(get(key));
    const attributes=[];
    if(disclosure==='unveiled') {
      for(const field of properties) {
        const name=field.name.trim(), raw=field.value.trim().replace(',','.');
        if(!name && !raw) continue;
        if(!name || !/^[+-]?(?:\d+\.?\d*|\.\d+)$/.test(raw) || Math.abs(Number(raw))>=1e9) {
          error='Укажите название и числовое значение каждого свойства.';
          return;
        }
        attributes.push({...field,name,value:Number(raw)});
      }
    }
    const item=instance({key:original?.key ?? crypto.randomUUID(),riven_state:disclosure,weapon:get('weapon'),
      family:get('family'),rank:integer('rank'),cycles:integer('cycles'),polarity:get('polarity'),attributes});
    if(!item.weapon && !item.family) {
      error='Укажите оружие или семейство.';
      return;
    }
    if(offer) {
      const updated=new Date(get('updated')).getTime();
      if(!get('id') || !item.weapon || !attributes.length || !(updated>0 && updated<=Date.now())) {
        error='Для сравнения нужны ID, оружие, хотя бы одно свойство и дата обновления не в будущем.';
        return;
      }
      Object.assign(item,{id:get('id'),price:integer('price'),updated});
    }
    onSave(item);
  }
</script>

<dialog bind:this={dialog} onclose={onClose} aria-labelledby="riven-edit-heading">
  <form onsubmit={submit}>
    <h2 id="riven-edit-heading">{offer?'Публичное предложение':original?'Уточнить экземпляр':'Новый экземпляр'}</h2>
    {#if original?.key.startsWith('import-')}
      <p>Уточнения действуют до следующего импорта или синхронизации. Исходный файл не изменится.</p>
    {/if}
    {#if offer}
      <p>Перенесите данные объявления. Повторный ID обновит предложение.</p>
      <div class="fields">
        <label>ID объявления<input name="id" maxlength="100" required/></label>
        <label>Цена, пл.<input name="price" type="number" min="1" max="2147483647" required/></label>
        <label>Обновлено · местное время<input type="datetime-local" name="updated" required/></label>
      </div>
    {:else}
      <label>Состояние раскрытия<select bind:value={disclosure}>
        {#each Object.entries(states) as [key,label]}<option value={key}>{label}</option>{/each}
      </select></label>
    {/if}
    <div class="fields">
      <label>Семейство<input name="family" maxlength="100" value={offer?current.family:original?.family??''} required={disclosure!=='unveiled'}/></label>
      {#if disclosure==='unveiled'}
        <label>Оружие<input name="weapon" maxlength="100" value={offer?current.weapon:original?.weapon??''} required={offer}/></label>
      {/if}
    </div>
    <div class="fields">
      <label>Циклы<input type="number" min="0" max="2147483647" name="cycles" value={original?.cycles??''}/></label>
      <label>Ранг<input type="number" min="0" max="8" name="rank" value={original?.rank??''}/></label>
      <label>Полярность<select name="polarity"><option value="">Неизвестна</option>
        {#if original?.polarity && !Object.hasOwn(polarities,original.polarity.toLowerCase())}
          <option value={original.polarity} selected>{original.polarity}</option>
        {/if}
        {#each Object.entries(polarities) as [key,label]}<option value={key} selected={original?.polarity.toLowerCase()===key}>{label}</option>{/each}
      </select></label>
    </div>
    {#if disclosure==='unveiled'}
      <p>Введите значения со знаком, как на моде. Эффект выбирается отдельно.</p>
      {#each properties as field,i}
        <div class="prop">
          <select aria-label="Эффект" bind:value={field.positive}>
            <option value={true}>Бонус</option><option value={false}>Штраф</option>
          </select>
          <input aria-label="Свойство" placeholder="Название свойства" maxlength="70" bind:value={field.name}/>
          <input aria-label="Значение" placeholder="± число" maxlength="15" bind:value={field.value}/>
          <select aria-label="Единица" bind:value={field.unit}>
            {#each ['%','x','','м','с'] as unit}<option value={unit}>{unit||'ед.'}</option>{/each}
          </select>
          <button type="button" aria-label="Убрать свойство" onclick={()=>properties.splice(i,1)}>×</button>
        </div>
      {/each}
      {#if properties.length<4}<button type="button" onclick={()=>properties.push(blank())}>+ Свойство</button>{/if}
    {:else}
      <p>Оружие и свойства скрыты до подтверждения раскрытия.</p>
    {/if}
    {#if error}<p role="alert">{error}</p>{/if}
    <footer><span>Только на время сеанса</span>
      <button type="button" onclick={()=>dialog.close()}>Отмена</button>
      <button class="primary" type="submit">Сохранить</button>
    </footer>
  </form>
</dialog>

<style>
  dialog{width:min(670px,94vw);max-height:90vh;padding:23px;background:var(--tt-slate),var(--tt-ink);color:var(--tt-paper);border:1px solid var(--tt-bronze)}
  dialog::backdrop{background:#020a10bf}
  form,label{display:grid;gap:12px}
  label{font-size:13px;color:var(--tt-muted);gap:5px;flex:1;min-width:0}
  .fields,footer{display:flex;align-items:end;gap:12px}
  .prop{display:grid;grid-template-columns:110px 1fr 100px 70px 38px;gap:7px}
  form :is(input,select){min-width:0;width:100%;height:38px;background:var(--tt-well);color:var(--tt-paper);border:1px solid var(--tt-line);padding:6px;color-scheme:dark}
  p,footer span{font-size:13px;color:var(--tt-muted);margin:0}
  [role="alert"]{color:var(--tt-red)}
  footer{align-items:center;margin-top:8px}
  footer span{margin-right:auto}
</style>
