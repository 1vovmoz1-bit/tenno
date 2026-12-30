"""Resolve build needs to exact stock keys on the trusted side of the bridge."""
from contextlib import contextmanager

from market_stock import require_snapshot
from . import sales_keys


def build_keys(snapshot, rows):
    if not isinstance(rows, list) or not 1 <= len(rows) <= 500:
        raise ValueError('Нет подходящих предметов для резерва.')
    needs = {}
    for row in rows:
        if not isinstance(row, dict) or set(row) != {'id', 'rank', 'quantity'}:
            raise ValueError('Проверь состав билда.')
        ref, rank, count = row['id'], row['rank'], row['quantity']
        if (not isinstance(ref, str) or not ref.startswith('/Lotus/') or len(ref) > 600
                or not (rank is None or type(rank) is int and 0 <= rank <= 15)
                or type(count) is not int or not 1 <= count <= 9999 or (ref, rank) in needs):
            raise ValueError('Проверь предмет, ранг и количество.')
        needs[ref, rank] = count
    index = sales_keys(snapshot, {ref for ref, _ in needs})
    for (ref, rank), count in needs.items():
        key = index.get(ref, {}).get('none' if rank is None else str(rank))
        if not key:
            raise ValueError('Не удалось однозначно определить свободные экземпляры. Обнови инвентарь.')
        yield ref, rank, key, count

@contextmanager
def checked_stock(engine, snapshot, session=None):
    """Only on explicit reserve actions. Same read-only private orders/stock path as sales."""
    client = engine.trade
    # Match the order-management lock order; do not hold engine.lock during HTTP.
    with client.order_lock():
        if not client.connected or (session is not None and client.session_revision != session):
            raise ValueError('Войди в WFM и заново проверь резерв: собственные ордера не подтверждены.')
        try:
            orders = client.my_orders()
        except (RuntimeError, OSError) as exc:
            raise ValueError('Не удалось проверить собственные ордера WFM. Резерв не изменён.') from exc
        with engine.lock:
            require_snapshot(engine)
            if engine.snapshot is not snapshot:
                raise ValueError('Инвентарь изменился. Проверь резерв заново.')
            if not isinstance(orders, list):
                raise ValueError('Не удалось проверить собственные ордера WFM. Резерв не изменён.')
            yield engine._sale_stock(orders), client.session_revision
