"""Read-only adapter for the terminal. No credentials, writes or background jobs."""
import time

from core import public_cooldown
from market_analysis import fetch_history, STATS_MAX_AGE
from market_series import summarize
from order_market import SnapshotCache


def _best(rows):
    # The terminal sorts online offers first, with exact per-unit prices.
    return next((row['unit_price'] for row in rows
                 if row['status'] in ('online', 'ingame', 'in_game')), None)


class MarketHistory:
    def __init__(self, catalog):
        self.catalog = catalog
        self.cache = SnapshotCache(ttl=STATS_MAX_AGE, limit=32)

    def statistics(self, slug, *, allow_stale=False):
        def load():
            data = fetch_history(slug)
            if not isinstance(data['payload'].get('statistics_closed'), dict):
                raise ValueError('Нет данных закрытых ордеров WFM')
            return data
        return self.cache.get(slug, load, allow_stale=allow_stale)

    def read(self, args):
        return self.read_with_book(args)[0]

    def read_with_book(self, args):
        """Keep the exact order book for repricing without a second public request."""
        # Resolve against the terminal catalog even for saved watch entries.
        # A manual quote refresh does not invalidate metadata or historical data.
        force = args.get('force', False)
        if type(force) is not bool:
            raise ValueError('Некорректный режим обновления WFM')
        item = self.catalog.resolve({**args, 'force': False})
        keys = ('rank', 'charges', 'amber_stars', 'cyan_stars', 'subtype')
        variant = {key: item[key] for key in keys if item[key] is not None}
        complete = all(item['max_' + key] is None or key in variant for key in keys[:-1])
        complete = complete and (not item['subtypes'] or 'subtype' in variant)
        book = live = history = None
        if complete:
            try:
                book = self.catalog.resolved_book(item, force=force)
                live = {'checked': book['checked'], 'ttl': book['ttl'],
                        'stale': book['stale'] or item['stale'],
                        'ask': _best(book['sellers']), 'bid': _best(book['buyers'])}
            except (OSError, RuntimeError, ValueError):
                pass  # Failure of one source must not hide the other.
            try:
                checked, raw, stale = self.statistics(item['slug'], allow_stale=True)
                now = time.time()
                history = {'checked': checked, 'ttl': STATS_MAX_AGE, 'stale': stale,
                           'as_of': now, 'windows': summarize(raw, variant, now=now)}
            except (OSError, RuntimeError, ValueError):
                pass
        return {'item': item, 'variant': variant, 'complete': complete, 'live': live,
                'history': history, 'retry_after': public_cooldown()}, book
