<script>
  import {relicArt} from './relic-art.mjs';
  let {text} = $props();
  const pattern = /((?:Реликвия\s+)?(?:Лит|Мезо|Нео|Акси|Lith|Meso|Neo|Axi)\s+[A-ZА-Я]\d{1,4}|(?:Реликвия\s+)?(?:Реквием|Requiem)\s+(?:IV|III|II|I|Eterna|Этерна)(?![\p{L}\d]))/giu;
</script>
{#each text.split(pattern) as part, index}{#if index%2}<img src={relicArt({name:part})} width="24" height="24" alt=""/>{/if}{part}{/each}
<style>
  img {display:inline-block;vertical-align:middle;margin:1px 4px 1px 0;object-fit:contain}
</style>
