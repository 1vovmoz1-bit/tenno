<script>
  import {standardRoi,labels,sameRoi,asPercentFields,parsePercentFields,roiMode} from './relic-roi.mjs';
  let {saved,onsave}=$props();
  let draft=$state(null),saving=$state(false),advanced=$state(false),message=$state(''),failed=$state(false);
  const mode=$derived(roiMode(saved));
  const fields=$derived(draft??asPercentFields(saved??standardRoi));
  const parsed=$derived(parsePercentFields(fields));
  const shown=$derived(parsed.roi??saved??standardRoi);
  const standard=$derived(sameRoi(shown,standardRoi));
  const changed=$derived(!!draft && !sameRoi(parsed.roi,saved));
  function edit(index,value){const next=[...fields];next[index]=value;draft=next;message='';failed=false;}
  function reset(){draft=null;message='';failed=false;}
  async function commit(roi,automatic=false){
    if(mode==='unknown'||!roi||saving||(automatic?mode!=='manual':!changed))return;
    saving=true;
    message='';
    failed=false;
    try{
      if(await onsave(roi)){
        draft=null;
        if(sameRoi(roi,standardRoi)){
          advanced=false;
          message='Автоматическое определение области выбрано и сохранено.';
        }else message='Ручная настройка сохранена.';
      }else{
        failed=true;
        message='Не удалось сохранить настройку. Прежний режим не изменён.';
      }
    }catch{
      failed=true;
      message='Не удалось сохранить настройку. Прежний режим не изменён.';
    }finally{saving=false;}
  }
</script>

<section class="roi-settings" aria-labelledby="roi-heading" data-roi-mode={mode}>
  <div class="mode-card" class:manual={mode==='manual'}>
    <svg viewBox="0 0 56 56" class="optic" aria-hidden="true" fill="none" stroke="currentColor">
      <path d="M22 5H5v17m29-17h17v17M5 34v17h17m29-17v17H34" stroke-width="1.5"/>
      <circle cx="28" cy="28" r="13" stroke-width="1.5"/><path d="m18 28 7 7 13-14" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"/>
      <circle cx="28" cy="28" r="20" stroke-opacity=".35" stroke-dasharray="2 4"/>
    </svg>
    <div class="mode-copy">
      <small>ОБЛАСТЬ РАСПОЗНАВАНИЯ</small>
      <h3 id="roi-heading">{mode==='auto'?'Автоматически':mode==='manual'?'Ручная настройка':'Режим пока неизвестен'}</h3>
      {#if mode==='auto'}
        <p>Tenno Trade сам находит карточки и названия наград на экране выбора. Выбирать область или вводить координаты не нужно.</p>
      {:else if mode==='manual'}
        <p>Используется ранее сохранённая ручная настройка. Рекомендуем автоматический поиск по расположению карточек наград.</p>
      {:else}
        <p>Не удалось получить текущую настройку. Режим не изменён.</p>
      {/if}
    </div>
    {#if mode==='auto'}
      <span class="mode-badge">Рекомендуемый режим</span>
    {:else if mode==='manual'}
      <button class="primary" data-roi-auto onclick={()=>commit(standardRoi,true)} disabled={saving}>{saving?'Сохраняю…':'Вернуть автоматический поиск'}</button>
    {/if}
  </div>
  {#if message}
    <p class="feedback" class:issue={failed} role={failed?'alert':'status'}>{message}</p>
  {/if}
  <details bind:open={advanced} class="advanced">
    <summary>Дополнительно: ручная калибровка</summary>
    {#if advanced}
      <p class="warning">Только если распознавание не справляется с игровым интерфейсом. Изменения вступят в силу после сохранения.</p>
      <section class="calibration" aria-labelledby="roi-manual-heading">
        <div class="scheme">
          <svg viewBox="0 0 160 90" role="img" aria-label="Схема ручной области, не результат распознавания">
            <defs><pattern id="roi-grid" width="10" height="10" patternUnits="userSpaceOnUse"><path d="M10 0H0V10" fill="none" stroke="#90b5ad" stroke-opacity=".23" stroke-width=".28"/></pattern></defs>
            <rect x=".5" y=".5" width="159" height="89" rx="3" fill="#101e23" stroke="#867453" stroke-width=".65"/>
            <rect x="1" y="1" width="158" height="88" rx="3" fill="url(#roi-grid)"/>
            <path d="M80 5v80M5 45h150" fill="none" stroke="#96b9ac" stroke-width=".4" stroke-dasharray="2 2" opacity=".65"/>
            {#if !standard}
              <rect data-roi-preview x={shown[0]*160} y={shown[1]*90} width={(shown[2]-shown[0])*160} height={(shown[3]-shown[1])*90}
                fill="#609e86" fill-opacity=".4" stroke="#f1ca81" stroke-width=".9"/>
            {/if}
          </svg>
          <small>{standard?'Автопоиск: область не фиксирована':'Схема ручной области, не игровой кадр'}</small>
        </div>
        <div class="controls">
          <h4 id="roi-manual-heading">Границы в процентах</h4>
          <p>Отсчёт от левого верхнего угла. В автоматическом режиме эти значения служат примером, а не найденной областью.</p>
          <div class="bounds">
            {#each labels as label,i}
              <label><span>{label}</span><span class="entry"><input type="text" inputmode="decimal" maxlength="16" value={fields[i]}
                oninput={e=>edit(i,e.currentTarget.value)} disabled={saving||mode==='unknown'} aria-label={label+', %'} aria-describedby="roi-hint"/><span aria-hidden="true">%</span></span></label>
            {/each}
          </div>
          <p id="roi-hint" class:issue={!!parsed.error} class="hint" aria-live="polite">{mode==='unknown'?'Не удалось получить настройку.':parsed.error || (changed?(standard?'Сохранение вернёт автоматический поиск.':'Изменения не сохранены.'):mode==='auto'?'Автоматический поиск уже выбран.':'Сохранена ручная настройка.')}</p>
          <div class="actions">
            <button class="primary" onclick={()=>commit(parsed.roi)} disabled={mode==='unknown'||saving||!changed||!parsed.roi}>{saving?'Сохраняю…':'Сохранить область'}</button>
            <button onclick={reset} disabled={mode==='unknown'||saving||!draft}>Отменить изменения</button>
          </div>
        </div>
      </section>
    {/if}
  </details>
</section>
<style>
  .roi-settings{margin:13px 0 17px;max-width:970px}
  .mode-card{display:flex;align-items:center;gap:15px;flex-wrap:wrap;border:1px solid #6a937a80;border-left:3px solid #82ad91;background:#3c776116;padding:15px}
  .mode-card.manual{border-color:#b398676e;border-left-color:#c8ab70;background:#9f854910}
  .optic{width:53px;height:53px;flex:none;color:#b1ceac}
  .manual .optic{color:#d8b77c}
  .mode-copy{flex:1;min-width:220px}
  .mode-copy small{color:#b3cab9;font-size:10px;letter-spacing:.08em}
  .manual .mode-copy small{color:#d8c29a}
  .mode-copy h3{margin:3px 0 4px;color:#ead6a7;font-size:19px}
  .mode-copy p{margin:0;color:#e0e5db;font-size:13px;line-height:1.55}
  .mode-badge{align-self:flex-start;border:1px solid #698c777a;color:#c4dfc5;background:#3d6c502a;padding:6px 9px;font-size:12px}
  .advanced{margin-top:11px;border-top:1px solid #82725370;padding-top:10px}
  .advanced summary{cursor:pointer;color:#d9c699;padding:8px 0;font-size:13px;font-weight:600}
  .advanced summary:hover,.advanced summary:focus-visible{color:#ffe8b7}
  p.warning{font-size:13px;color:#d7c6a9;margin:6px 0}
  .feedback{color:#c1dfc4;font-size:13px;line-height:1.45;margin:8px 0}
  .feedback.issue{color:#f3be85}
  .calibration{display:grid;grid-template-columns:minmax(205px,.66fr) minmax(330px,1.34fr);gap:clamp(16px,2.4vw,36px);padding-top:10px;align-items:center}
  .scheme svg{display:block;width:100%;height:auto}.scheme small,.controls p{color:#bdc9c4}.scheme small{display:block;font-size:12px;margin-top:5px;text-align:center}.controls h4{margin:0;color:#ead6a7;font-size:16px}.controls p{line-height:1.45;margin:5px 0 10px;font-size:13px}
  .bounds{display:grid;grid-template-columns:repeat(4,minmax(60px,1fr));gap:8px;max-width:480px}.bounds label{display:grid;gap:3px;color:#d9dfd6;font-size:12px}.entry{display:flex;align-items:center;gap:3px;color:#bbd9cc}.bounds .entry input{width:100%;min-width:0;padding:5px 6px;font-size:14px;font-variant-numeric:tabular-nums}
  .controls .hint{color:#b4cfbf;min-height:1.4em;margin-bottom:8px}.controls .hint.issue{color:#f3be85}.actions{display:flex;gap:8px;flex-wrap:wrap}
  @media(max-width:850px){.calibration{grid-template-columns:1fr}.scheme{max-width:270px}}
</style>
