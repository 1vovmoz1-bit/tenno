// The renderer owns one bounded page. Last query wins, including while typing.
// Quote events patch rows directly; coalesce aggregate/price-sort refreshes.
export function makeInventoryPager({call,apply,failed,queue=setTimeout,cancel=clearTimeout}){
  let query,revision=0,request=0,timer=null,quoteTimer=null,stopped=false,pendingPage=false;
  let pendingQuotes=new Map();
  async function fetchPage(summary=false){
    if(!query||stopped)return;
    const generation=revision,id=++request;
    const totalsOnly=summary||query.summary_only;
    if(!summary)pendingPage=true;
    try{
      const answer=await call({...query,summary_only:totalsOnly});
      if(stopped||generation!==revision||id!==request)return;
      if(!answer?.ok)throw new Error(answer?.error||'Не удалось получить страницу инвентаря');
      let data=answer.data;
      if(!totalsOnly&&data?.items&&pendingQuotes.size)
        data={...data,items:data.items.map(row=>withQuote(row,pendingQuotes.get(row.key)))};
      apply(data,{summary:totalsOnly});
    }catch(error){if(!stopped&&generation===revision&&id===request)failed(error);}
    finally{if(generation===revision&&id===request){pendingPage=false;pendingQuotes.clear();}}
  }
  return {
    setQuery(next){
      const debounce=!!query && !!next && query.keyword!==next.keyword;
      query=next;revision++;pendingPage=true;pendingQuotes.clear();
      cancel(timer);cancel(quoteTimer);quoteTimer=null;
      if(!next){pendingPage=false;return;}
      timer=queue(()=>{timer=null;void fetchPage();},debounce?100:0);
    },
    quotesChanged(patch){
      if(pendingPage&&patch?.key){
        const previous=pendingQuotes.get(patch.key);
        pendingQuotes.set(patch.key,previous?withQuote(previous,patch):patch);
      }
      if(stopped||!query||quoteTimer!==null)return;
      quoteTimer=queue(()=>{
        quoteTimer=null;
        if(pendingPage){
          // Do not supersede an in-flight full page with a counts-only reply.
          this.quotesChanged();return;
        }
        void fetchPage(!['sell','buy'].includes(query.sort));
      },500);
    },
    stop(){stopped=true;revision++;pendingQuotes.clear();cancel(timer);cancel(quoteTimer);}
  };
}

// A lazy detail or page fetched just before a price event must not restore an
// older quote. Never allow a price response to overwrite trade identity/stock.
export function withQuote(row,patch){
  if(!row || row.key!==patch?.key ||
    Number(row.price_checked||0)>Number(patch.price_checked||0))return row;
  const next={...row};
  for(const field of ['sell','buy','price_scope','price_checked']){
    if(Object.hasOwn(patch,field))next[field]=patch[field];
  }
  return next;
}
