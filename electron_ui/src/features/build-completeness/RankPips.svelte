<script>
  import {modFusionPips} from '../../mod-card-theme.mjs';

  let {rank,limit}=$props();
  const pips=$derived(modFusionPips({rank,fusion_limit:limit}));
</script>

{#if pips.length}
  <span class="rank-pips" aria-hidden="true">
    {#each pips as filled}<i class:filled></i>{/each}
  </span>
{/if}

<style>
  .rank-pips {
    display:flex;align-items:center;justify-content:center;container-type:inline-size;
    width:100%;height:100%;gap:2%;pointer-events:none;
  }
  i {
    flex:0 1 9%;height:min(100%,10cqw);border-radius:1px;
    background:#101f2a;box-shadow:inset 0 0 0 1px #768795,0 1px 1px #000b;
  }
  .filled {
    background:linear-gradient(#ecffff,#86ecff 45%,#4fa5e2);
    box-shadow:inset 0 1px #fff,0 0 3px #4fc4ffba;
  }
</style>
