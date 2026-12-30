<script>
  let {label, value, max, onchange, compact=false}=$props();
  const known=$derived(Number.isInteger(max) && max>=0 && max<=15);
</script>

<select class="rank-picker" class:compact aria-label={label} title={label}
  disabled={!known || max===0 && !value} {value}
  onchange={e=>onchange(Number(e.currentTarget.value))}>
  {#if !known || value>max}
    <option disabled value={value}>{value==null?'—':value+'/'+(known?max:'?')}</option>
  {/if}
  {#if known}
    {#each Array(max+1) as _,r}
      <option value={r}>{r}{#if compact}<span>/{max}</span>{/if}</option>
    {/each}
  {/if}
</select>

<style>
  /* Chromium renders the picker in the top layer, outside the scrolling shelf. */
  select.rank-picker, select.rank-picker::picker(select) {
    appearance:base-select;
    color:#f3e7c9;
    font:600 13px/1.2 Manrope,"Segoe UI",sans-serif;
    font-variant-numeric:tabular-nums;
    background:linear-gradient(130deg,#142c2d,#081719);
    border:1px solid #b49a65;
    border-radius:3px 7px;
  }
  select.rank-picker {
    display:flex;align-items:center;justify-content:space-between;gap:3px;
    flex:1;width:100%;min-width:0;height:28px;min-height:0;
    padding:2px 8px;cursor:pointer;color:#a0efd1;
    box-shadow:inset 0 1px 3px #010908;
  }
  select.rank-picker.compact {height:25px;padding:2px 6px;font-size:12px}
  select.rank-picker::picker-icon {
    content:"";width:6px;height:6px;flex:none;margin:-3px 1px 0 0;
    border:solid #ebce90;border-width:0 1.5px 1.5px 0;transform:rotate(45deg);
  }
  select.rank-picker:disabled {opacity:.55;cursor:default}
  select.rank-picker:is(:open,:hover,:focus-visible):enabled {border-color:#f6d495;outline:1px solid #e3c48444}
  select.rank-picker::picker(select) {
    min-width:82px;max-height:min(340px,48vh);overflow-y:auto;overscroll-behavior:contain;
    margin-block:4px;padding:4px;box-shadow:0 8px 24px #000b,inset 0 0 0 2px #071414;
    scrollbar-width:thin;scrollbar-color:#ad925a #071414;
  }
  .rank-picker option {
    display:flex;align-items:center;position:relative;justify-content:center;gap:0;
    padding:4px 14px;min-height:27px;border:1px solid transparent;
    border-radius:2px 5px;background:transparent;color:#efe5cc;cursor:pointer;
  }
  .rank-picker option::checkmark {display:none}
  .rank-picker option span {display:none}
  .rank-picker option:checked {background:#16413a;color:#a0efd1;border-color:#528e7e}
  .rank-picker option:checked::before {content:"◆";font-size:8px;position:absolute;left:8px}
  .rank-picker option:is(:hover,:focus-visible) {outline:1px solid #ebc786;outline-offset:-1px}
  .rank-picker option:hover:not(:checked) {background:#413a28;color:#ffe0a0}
  .rank-picker option:disabled {display:none}
  @container (max-width:560px) {
    select.rank-picker:not(.compact) {height:23px;flex:none;padding:1px 6px;font-size:12px}
  }
</style>
