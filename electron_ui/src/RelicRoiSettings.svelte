<script>
  import {standardRoi,labels,sameRoi,asPercentFields,parsePercentFields} from './relic-roi.mjs';
  let {saved,onsave}=$props();
  let draft=$state(null),saving=$state(false),message=$state('');
  const fields=$derived(draft??asPercentFields(saved??standardRoi));
  const parsed=$derived(parsePercentFields(fields));
  const shown=$derived(parsed.roi??saved??standardRoi);
  const changed=$derived(!!draft && !sameRoi(parsed.roi,saved));
  function edit(index,value){const next=[...fields];next[index]=value;draft=next;message='';}
  function reset(){draft=asPercentFields(standardRoi);message='';}
  async function commit(){
    if(!saved||!parsed.roi||saving||!changed)return;
    saving=true;
    try{
      if(await onsave(parsed.roi)){draft=null;message='Область сохранена. Она останется после перезапуска.';}
      else message='Не удалось сохранить область. Твои изменения остались в полях.';
    }finally{saving=false;}
  }
</script>

<section class="calibration" aria-labelledby="roi-heading">
  <div class="scheme">
    <svg viewBox="0 0 160 90" role="img" aria-label="Схема области распознавания на экране">
      <defs><pattern id="roi-grid" width="10" height="10" patternUnits="userSpaceOnUse"><path d="M10 0H0V10" fill="none" stroke="#90b5ad" stroke-opacity=".23" stroke-width=".28"/></pattern></defs>
      <rect x=".5" y=".5" width="159" height="89" rx="3" fill="#101e23" stroke="#867453" stroke-width=".65"/>
      <rect x="1" y="1" width="158" height="88" rx="3" fill="url(#roi-grid)"/>
      <path d="M80 5v80M5 45h150" fill="none" stroke="#96b9ac" stroke-width=".4" stroke-dasharray="2 2" opacity=".65"/>
      <rect data-roi-preview x={shown[0]*160} y={shown[1]*90} width={(shown[2]-shown[0])*160} height={(shown[3]-shown[1])*90}
        fill="#609e86" fill-opacity=".4" stroke="#f1ca81" stroke-width=".9"/>
    </svg>
    <small>Схема экрана · без захвата игры</small>
  </div>
  <div class="controls">
    <h3 id="roi-heading">Область названий наград</h3>
    <p>Положение четырёх границ в процентах от ширины и высоты экрана. Отсчёт от верхнего левого угла.</p>
    <div class="bounds">
      {#each labels as label,i}
        <label><span>{label}</span><span class="entry"><input type="text" inputmode="decimal" maxlength="16" value={fields[i]}
          oninput={e=>edit(i,e.currentTarget.value)} disabled={saving||!saved} aria-label={label+', %'} aria-describedby="roi-hint"/><span aria-hidden="true">%</span></span></label>
      {/each}
    </div>
    <p id="roi-hint" class:issue={!!parsed.error} class="hint" aria-live="polite">{!saved?'Не удалось получить сохранённую область.':parsed.error || message || (changed?'Изменения не сохранены.':sameRoi(shown,standardRoi)?'Стандартная область: автопоиск подписей включён.':'Сохранена ручная область распознавания.')}</p>
    <div class="actions">
      <button class="primary" onclick={commit} disabled={!saved||saving||!changed||!parsed.roi}>{saving?'Сохраняю…':'Сохранить область'}</button>
      <button onclick={reset} disabled={!saved||saving||sameRoi(parsed.roi,standardRoi)}>Вернуть стандартную</button>
    </div>
  </div>
</section>
<style>
  .calibration{display:grid;grid-template-columns:minmax(205px,.66fr) minmax(330px,1.34fr);gap:clamp(16px,2.4vw,36px);max-width:970px;margin:16px 0 12px;border-top:1px solid #82725370;padding-top:16px;align-items:center}
  .scheme svg{display:block;width:100%;height:auto}.scheme small,.controls p{color:#bdc9c4}.scheme small{display:block;font-size:12px;margin-top:5px;text-align:center}.controls h3{margin:0;color:#ead6a7;font-size:18px}.controls p{line-height:1.45;margin:5px 0 10px;font-size:13px}
  .bounds{display:grid;grid-template-columns:repeat(4,minmax(60px,1fr));gap:8px;max-width:480px}.bounds label{display:grid;gap:3px;color:#d9dfd6;font-size:12px}.entry{display:flex;align-items:center;gap:3px;color:#bbd9cc}.bounds .entry input{width:100%;min-width:0;padding:5px 6px;font-size:14px;font-variant-numeric:tabular-nums}
  .controls .hint{color:#b4cfbf;min-height:1.4em;margin-bottom:8px}.controls .hint.issue{color:#f3be85}.actions{display:flex;gap:8px;flex-wrap:wrap}
  @media(max-width:850px){.calibration{grid-template-columns:1fr}.scheme{max-width:270px}}
</style>
