<script>
  import {polarities} from './model.mjs';
  let {value, label, above, onchange}=$props();
  const menu=$props.id();
  const textures={
    madurai:'Triangle', vazarin:'Point', naramon:'Circle', zenurik:'Mark',
    unairu:'Ward', penjaga:'Precept', umbra:'Umbra', universal:'Universal'
  };
  const names={unknown:'Неизвестна', ...Object.fromEntries(
    Object.entries(polarities).map(([id,name])=>[id,name.split(' · ').at(-1)])
  )};
  let palette;
</script>

{#snippet symbol(id)}
  {#if textures[id]}
    <img src={'./wukong/polarities/Polarity'+textures[id]+'.png'} alt=""/>
  {:else}
    <span aria-hidden="true">{id==='none'?'○':'?'}</span>
  {/if}
{/snippet}

<button class="trigger" class:unknown={!value} popovertarget={menu}
  aria-label={label+' · '+names[value ?? 'unknown']} title={label+' · '+names[value ?? 'unknown']}>
  {@render symbol(value)}
  <svg width="10" height="6" viewBox="0 0 10 6" aria-hidden="true"><path d="M1 1l4 4 4-4" stroke="currentColor" fill="none"/></svg>
</button>
<div class="palette" class:above bind:this={palette} id={menu} popover="auto" role="group" aria-label={label}>
  {#each Object.entries(names) as [id,name]}
    {@const option=id==='unknown'?null:id}
    <button aria-pressed={option===(value ?? null)} title={name}
      onclick={()=>{palette.hidePopover();onchange(option);}}>
      {@render symbol(option)}{name}
    </button>
  {/each}
</div>

<style>
  button {display:flex;align-items:center;gap:7px;cursor:pointer;font:inherit;color:inherit;
    border:1px solid transparent;background:transparent;padding:0 6px}
  .trigger {justify-self:center;justify-content:center;width:68px;height:30px;color:var(--tone);
    background:linear-gradient(#1b3337,#0b191d);border-color:#52605b;border-radius:4px}
  .unknown {color:#b4bdc2}
  img,span {width:26px;height:26px;text-align:center;font:600 17px/26px "Segoe UI",sans-serif}
  img {filter:brightness(0) invert(1)}
  .palette {position:fixed;inset:auto;margin:4px;position-area:bottom center;position-try-fallbacks:flip-block;
    padding:6px;border:1px solid #d5b278;background:#0b1c20;color:var(--paper);box-shadow:0 8px 25px #000b;
    font:600 13px Manrope,"Segoe UI",sans-serif}
  .palette.above {position-area:top center}
  .palette:popover-open {display:grid;grid-template-columns:repeat(2,auto);gap:2px}
  .palette button {height:34px;white-space:nowrap}
  .palette [aria-pressed=true] {border-color:var(--jade);color:var(--jade);background:#173d3a}
  button:hover,button:focus-visible {border-color:var(--gold);background:#443925;outline:none}
</style>
