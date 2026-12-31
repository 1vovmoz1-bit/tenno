// A click selects a named public drop table, not a second, independent target.
// Keep at most one read in flight and the latest pending selection. No price
// queue runs when browsing: checking WFM for the selected relic is explicit.
export function selectedSource({readTable,readPrices,report}) {
  let active=null, next=null, closed=false, generation=0;
  async function run(req) {
    active=req;
    report({id:req.id,busy:true,error:''});
    try {
      if (req.mode === 'prices') await readPrices(req.id);
      else await readTable(req.id);
      if (!closed && req.gen === generation) report({id:req.id,busy:false,error:''});
    } catch (e) {
      if (!closed && req.gen === generation) report({id:req.id,busy:false,error:e?.message || 'Нет ответа от источника.'});
    } finally {
      active=null;
      if (!closed && next) {const pending=next; next=null; await run(pending);}
    }
  }
  return {
    select(id,mode) {
      if (closed) return;
      if (active && active.id === id && active.mode === mode) {
        next=null; active.gen=++generation; report({id,busy:true,error:''}); return;
      }
      const req={id,mode,gen:++generation};
      next=null;
      if (!mode) {report({id,busy:false,error:''});return;}
      if (active) {next=req; report({id,busy:true,error:''});return;}
      return run(req);
    },
    close(){closed=true;next=null;generation++;}
  };
}
