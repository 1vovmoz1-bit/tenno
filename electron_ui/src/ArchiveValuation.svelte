<script>
  let {stats,value=stats?.value} = $props();
  const palette = new Map([
    ['mods',['Моды','#d7b979']], ['prime',['Чертежи и части','#829fb2']],
    ['arcanes',['Арканы','#829f91']], ['relics',['Реликвии','#bb8c77']],
    ['requiem',['Реквием','#9b93a5']], ['misc',['Прочее','#879098']], ['other',['Прочее','#879098']]
  ]);
  const number = new Intl.NumberFormat('ru-RU',{maximumFractionDigits:2});
  const percent = new Intl.NumberFormat('ru-RU',{maximumFractionDigits:1,style:'percent'});
  let hovered = $state(null);
  const totalText = $derived(Number.isFinite(value)?number.format(value):'—');

  // Fractions start at noon. Two arcs per edge also cover the single-category case.
  function plate(start, end) {
    const point = (r,t) => [r*Math.sin(t*2*Math.PI),-r*Math.cos(t*2*Math.PI)];
    const middle = (start+end)/2;
    return `M${point(83,start)} A83 83 0 0 1 ${point(83,middle)} 83 83 0 0 1 ${point(83,end)}
      L${point(70,end)} A70 70 0 0 0 ${point(70,middle)} 70 70 0 0 0 ${point(70,start)} Z`;
  }

  const sectors = $derived.by(() => {
    let start = 0;
    const total = Number(stats?.value) || 0;
    const groups = (stats?.byCategory || []).filter(g=>total>0&&Number.isFinite(g.value)&&g.value>0);
    return groups.map((g,index)=>{
      const [label,color]=palette.get(g.category)||[g.category||'Прочее','#879098'];
      const ratio=g.value/total;
      const end=index===groups.length-1 ? 1 : start+ratio;
      const inset=groups.length===1 ? 0 : Math.min(.002,ratio*.08);
      const path=plate(start+inset,end-inset);
      start=end;
      return {label,color,items:g.items,value:g.value,ratio,path};
    });
  });
  const active = $derived(sectors[hovered]);
  const detail = $derived(active ? `${number.format(active.value)} пл. · ${percent.format(active.ratio)}` : '');
</script>
<div class="tt-chart-grid">
  <figure class="tt-astro" aria-label="Распределение оценочной стоимости по категориям">
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 220 220" aria-hidden="true" focusable="false" class="tt-astro-art">
  <defs>
    <linearGradient id="exa-pearl" x1="0" y1="0" x2=".28" y2="1" gradientUnits="objectBoundingBox">
      <stop stop-color="#f8f3d9"/><stop offset=".18" stop-color="#eae9d9"/><stop offset=".46" stop-color="#b2bdb2"/><stop offset=".72" stop-color="#899a90"/><stop offset="1" stop-color="#515d58"/>
    </linearGradient>
    <linearGradient id="exa-gilt" x1="0" y1="0" x2=".7" y2="1" gradientUnits="objectBoundingBox">
      <stop stop-color="#e5cb91"/><stop offset=".22" stop-color="#94774a"/><stop offset=".45" stop-color="#ecd59b"/><stop offset=".6" stop-color="#a38350"/><stop offset="1" stop-color="#4c402e"/>
    </linearGradient>
    <linearGradient id="exa-iron" x2=".26" y2="1"><stop stop-color="#687673"/><stop offset=".25" stop-color="#323d3e"/><stop offset=".66" stop-color="#131f23"/><stop offset="1" stop-color="#364245"/></linearGradient>
    <radialGradient id="exa-jade" cx=".35" cy=".24" r=".92"><stop stop-color="#e8fdde"/><stop offset=".26" stop-color="#acd9be"/><stop offset=".68" stop-color="#518d79"/><stop offset="1" stop-color="#253f36"/></radialGradient>
    <radialGradient id="exa-bevel" gradientUnits="userSpaceOnUse" cx="0" cy="0" r="83">
      <stop offset=".843" stop-color="#08161e" stop-opacity=".85"/>
      <stop offset=".863" stop-color="#10181e" stop-opacity=".26"/>
      <stop offset=".876" stop-color="#fff5c9" stop-opacity=".48"/>
      <stop offset=".891" stop-color="#fff5c9" stop-opacity="0"/>
      <stop offset=".962" stop-color="#fff5c9" stop-opacity=".04"/>
      <stop offset=".978" stop-color="#fffbe1" stop-opacity=".64"/>
      <stop offset="1" stop-color="#171611" stop-opacity=".76"/>
    </radialGradient>
    <linearGradient id="exa-polish" gradientUnits="userSpaceOnUse" x1="-65" y1="-53" x2="65" y2="53">
      <stop stop-color="#29190d" stop-opacity=".33"/>
      <stop offset=".15" stop-color="#fff5d5" stop-opacity=".4"/>
      <stop offset=".31" stop-color="#fff5d5" stop-opacity=".04"/>
      <stop offset=".53" stop-color="#110e12" stop-opacity=".32"/>
      <stop offset=".76" stop-color="#fffae7" stop-opacity=".36"/>
      <stop offset=".91" stop-color="#fffae7" stop-opacity=".04"/>
      <stop offset="1" stop-color="#1a1010" stop-opacity=".32"/>
    </linearGradient>
    <g id="exa-wing" stroke-linejoin="round">
      <path d="M3-95 C12-95 14-99 18-100 Q27-102 38-97 Q57-88 68-76 L72-74 69-69 Q51-85 30-88 L18-88 Q11-91 3-90Z" fill="#192528" stroke="url(#exa-gilt)" stroke-width="1.1"/>
      <path d="M8-94 Q15-94 21-99 Q28-100 38-96 Q53-90 65-78 Q52-87 39-89 Q29-91 20-91 Q15-94 8-94Z" fill="url(#exa-pearl)" stroke="#d7c89b" stroke-width=".55"/>
      <path d="M21-98 Q29-99 38-95 Q50-91 59-83 Q48-90 37-92 Q28-94 20-93" fill="none" stroke="#fff9de" stroke-opacity=".67" stroke-width=".7"/>
      <path d="M13-92 Q17-92 21-89 L30-90 Q45-89 59-82 Q43-87 32-87 L21-86Z" fill="url(#exa-gilt)"/>
      <path d="M31-89 Q45-88 52-84" fill="none" stroke="#a8d1b3" stroke-width=".75"/>
      <path d="M38-99 Q54-94 70-79 L73-76 Q63-84 56-88" fill="none" stroke="url(#exa-gilt)" stroke-width=".72"/>
    </g>
    <g id="exa-gate" stroke-linejoin="round">
      <use href="#exa-wing"/><use href="#exa-wing" transform="scale(-1 1)"/>
      <path d="M-11-97 Q-6-100-4-104 L0-109 4-104 Q6-100 11-97 L7-94 4-91 0-88-4-91-7-94Z" fill="url(#exa-iron)" stroke="url(#exa-gilt)" stroke-width="1.15"/>
      <path d="M0-106 Q3-101 7-98 Q4-98 2-97 L0-93-2-97 Q-4-98-7-98 Q-3-101 0-106Z" fill="url(#exa-gilt)" stroke="#342e26" stroke-width=".6"/>
      <path d="M0-103.8 C1.4-101.6 2.8-100 3.2-99 Q3-97.6 1.5-97.2 L0-95-1.6-97.2 Q-4.9-98.6-2.4-100.6Z" fill="url(#exa-jade)"/>
      <path d="M-5-95 0-91.1 5-95" fill="none" stroke="#d1bc87" stroke-width=".75"/>
    </g>
    <g id="exa-link" stroke-linejoin="round">
      <path d="M-5.8-99.8 Q-1.8-101 0-103.2 Q1.8-101 5.8-99.8 L4-95.4 Q1.3-93.4 0-89.8 Q-1.3-93.4-4-95.4Z" fill="url(#exa-iron)" stroke="url(#exa-gilt)" stroke-width="1"/>
      <path d="M-3.1-99.6 0-101.1 3.1-99.6 2.7-97.7 0-95.7-2.7-97.7Z" fill="url(#exa-pearl)"/><circle cy="-98.6" r="1.05" fill="#735e3f"/>
    </g>
    <g id="exa-quadrant">
      <use href="#exa-gate"/><use href="#exa-link" transform="rotate(45)"/>
      <path d="M13-65 Q27-64 39-54 M-13-65 Q-27-64-39-54" fill="none" stroke="#b09b71" stroke-width=".7" opacity=".8"/>
    </g>
  </defs>
  <g transform="translate(110 110)" fill="none" pointer-events="none">
    <circle r="99.4" stroke="#665a42" stroke-width=".65"/>
    <circle r="94.9" stroke="#112025" stroke-width="8"/>
    <circle r="93.8" stroke="url(#exa-gilt)" stroke-width="1.1"/>
    <circle r="90" stroke="url(#exa-iron)" stroke-width="4.3"/>
    <circle r="88.5" stroke="url(#exa-gilt)" stroke-width="1.15"/>
    <circle r="80" stroke="#0a151a" stroke-width="20"/>
    <circle r="68.5" stroke="url(#exa-iron)" stroke-width="4.6"/>
    <circle r="68.9" stroke="url(#exa-gilt)" stroke-width=".85"/>
    <circle r="65.1" stroke="#84795c" stroke-opacity=".63" stroke-width=".7"/>
  </g>
  <g transform="translate(110 110)" pointer-events="none">
    {#each Array(100) as _, i}
      <path d={i%5===0 ? 'M0 -87.6V-83.8' : 'M0 -87.2V-85.2'} transform={`rotate(${i*3.6})`}
        stroke={i%5===0 ? '#ffe4a3' : '#ad9f80'} stroke-width={i%5===0 ? 1.15 : .65}/>
    {/each}
  </g>
  <g class="exAstrolabeSectors" transform="translate(110 110)">
    {#each sectors as row, i}
      <g role="presentation" class="tt-plate" class:lit={active===row} onpointerenter={()=>hovered=i} onpointerleave={()=>hovered=null}>
        <path d={row.path} fill={row.color}/>
        <path d={row.path} fill="url(#exa-polish)" pointer-events="none"/>
        <path d={row.path} fill="url(#exa-bevel)" stroke="#ffedbc" stroke-opacity=".68" stroke-width=".58" pointer-events="none"/>
      </g>
    {/each}
  </g>
  <g pointer-events="none" transform="translate(110 110)">
    <use href="#exa-quadrant"/><use href="#exa-quadrant" transform="rotate(90)"/><use href="#exa-quadrant" transform="rotate(180)"/><use href="#exa-quadrant" transform="rotate(270)"/>
  </g>
</svg>

    <figcaption class="tt-astro-value">
      <b style:--digits={totalText.length}>{totalText}</b><span>ПЛАТИНА</span>
      {#if active}
        <strong class="tt-astro-detail" style:--digits={detail.length}>{detail}</strong>
      {/if}
    </figcaption>
  </figure>
  {#if sectors.length}<ul class="tt-legend">
    {#each sectors as g, i}
      <li class:lit={active===g} onpointerenter={()=>hovered=i} onpointerleave={()=>hovered=null}><i style:background={g.color} aria-hidden="true"></i><span>{g.label}<small>{g.items} поз.</small></span><b>{number.format(g.value)} пл.</b><small>{percent.format(g.ratio)}</small></li>
    {/each}
  </ul>{:else}<p class="ux-empty-compact">Нет проверенных цен. Синхронизируй инвентарь и обнови цены WFM.</p>{/if}
</div>
