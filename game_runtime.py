"""Event consumers. No polling of inventory JSON, helper execution or order writes."""
from pathlib import Path
import threading
import time

from game_events import Kind
from inventory_provider import load_inventory_file
from relic_auto import (is_warframe_foreground, warframe_client_bounds,
                        capture_warframe_client, relic_selection_menu_visible)


def stamp(path):
    stat = path.stat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns


def stock(item):
    return (item.source, item.game_ref, item.quantity, item.equipped_quantity, item.rank,
            item.charges, item.unverified_quantity)


class GameRuntime:
    def __init__(self, engine, send, now=time.monotonic):
        self.engine, self.send, self.now = engine, send, now
        self.lock = threading.RLock()
        self.source = self.version = self.pending = self.tip = None
        self.generation = 0
        self.history_epoch = None
        self.proofs = frozenset()
        self.next_read = self.until = 0
        self.running = False
        self.task = None

    def select(self, path=None):
        # Only the native file chooser can supply a path. Scope permission to this run.
        if not path:
            self.detach()
            return self.settings({})
        e = self.engine
        epoch = e._history_epoch
        path = Path(path)
        version = stamp(path)
        baseline = load_inventory_file(path, require_verified=True)
        proofs = frozenset(baseline.loot_suit_proofs)
        if not proofs or not baseline.fingerprint or not baseline.game_sync:
            raise ValueError('Нужен проверенный JSON с подтверждёнными экземплярами варфреймов и временем снимка.')
        with e._sales_lock, e.lock, self.lock:
            if epoch != e._history_epoch or version != stamp(path):
                raise ValueError('Аккаунт или файл изменился. Подключи источник заново.')
            current = e.snapshot
            if (current and current.verified_for_trading and
                    not proofs.intersection(current.loot_suit_proofs)):
                raise ValueError('Не подтверждено совпадение аккаунта инвентаря. Синхронизируй его вручную.')
            self.source, self.version, self.pending = path, version, None
            self.history_epoch, self.proofs = epoch, proofs
            self.generation += 1
        return self.settings({})

    def detach(self):
        with self.lock:
            linked = self.source is not None
            self.source = self.version = self.pending = self.history_epoch = None
            self.proofs = frozenset()
            self.generation += 1
            self.cancel()
        if linked:
            self.send(dict(event='game_source_unlinked'))

    def invalidate_inventory(self, *, force=True):
        e = self.engine
        with e._sales_lock, e.lock:
            if force or (e.snapshot and e.snapshot.verified_for_trading):
                e._invalidate_sales()
                self.send(dict(event='inventory_changed'))

    def settings(self, args):
        result = self.engine.tail.settings(args)
        if args:
            self.cancel()
        return dict(result, linked=self.source is not None)

    def request(self):
        with self.lock:
            if self.source and not self.pending:
                self.pending = self.now()+1.5

    def tick(self):
        if self.tip and (self.now() >= self.until or not is_warframe_foreground()):
            self.cancel()
        with self.lock:
            if self.pending is None or self.running or self.now() < max(self.pending, self.next_read):
                return
            self.running = True
            self.pending = None
            self.next_read = self.now()+12
            try:
                self.engine.pool.submit(self.refresh, self.generation, self.source, self.version)
            except RuntimeError:
                self.running = False

    def refresh(self, generation, path, previous):
        e = self.engine
        try:
            version = stamp(path)
            if version == previous:
                return
            snap = load_inventory_file(path, require_verified=True)
            if not snap.verified_for_trading or not snap.fingerprint or not 0 < snap.game_sync <= time.time():
                raise ValueError()
            with e._sales_lock, e.lock, self.lock:
                if (self.generation != generation or self.source != path or
                        self.history_epoch != e._history_epoch or e.stopping.is_set() or version != stamp(path)):
                    return
                proofs = frozenset(snap.loot_suit_proofs)
                current = e.snapshot
                if (not self.proofs.intersection(proofs) or
                        (current and current.verified_for_trading and not proofs.intersection(current.loot_suit_proofs))):
                    self.detach()
                    e._invalidate_sales()
                    self.send(dict(event='inventory_changed'))
                    self.send(dict(event='notice', value='Владелец JSON изменился или не подтверждён. Нужна ручная синхронизация.'))
                    return
                if snap.game_sync <= max(e._sales_changed_at, getattr(current,'game_sync',0)):
                    return
                prior = {i.key:i for i in e.items}
                changed = set(prior)
                for item in snap.items:
                    old = prior.get(item.key)
                    if old and stock(item) == stock(old):
                        changed.discard(item.key)
                    else:
                        changed.add(item.key)
                result = e._accept_inventory(snap, {'invalidate_only':True}, source='events',
                                             scope_epoch=self.history_epoch)
                self.version = version
                self.proofs = proofs
                self.send(dict(event='game_inventory', value=result,
                               changed=sorted(changed) if len(changed)<=144 else None))
        except Exception:
            if self.generation == generation:
                self.send(dict(event='notice', value='Снимок не обновлён. Проверь источник JSON.'))
        finally:
            with self.lock:
                self.running = False

    def cancel(self):
        with self.lock:
            if self.tip:
                self.tip = None
                self.send(dict(event='game_tip_closed'))

    def handle(self, event):
        e, k = self.engine, event.kind
        if k == Kind.WHISPER:
            self.engine._incoming(event.detail)
            return
        if k == Kind.TRADE:
            e._record_game(event.detail)
        if k == Kind.TRADE_UNKNOWN:
            self.invalidate_inventory()
            self.send(dict(event='notice', value='Обмен завершился, но его состав неизвестен. Синхронизируй инвентарь.'))
        if k in (Kind.LOGIN, Kind.LOGOUT, Kind.RESET):
            self.invalidate_inventory(force=False)
            # Cancel outstanding reads from the old game session. A linked
            # file can refresh on login only with a newer, same-owner proof.
            with self.lock:
                self.pending = None
                self.generation += 1
        if k in (Kind.LOGIN, Kind.END, Kind.TRADE, Kind.TRADE_UNKNOWN):
            self.request()
        if k in (Kind.RESET, Kind.LOGIN, Kind.LOGOUT, Kind.START, Kind.END):
            self.send(dict(event='game_history',value=self.settings({})))
        if k not in (Kind.TRADE_CLOSE, Kind.TRADE):
            self.cancel()
            monitor = e.relic_monitor
            if monitor:
                monitor.game_signal(k == Kind.REWARDS and is_warframe_foreground())
        # No verified visual signature for automatic Riven capture exists yet.
        option = 'advice' if k == Kind.SELECT else None
        if not option or event.session != e.tail.session or not e.tail.options[option] or not is_warframe_foreground():
            return
        self.tip = event.key
        self.until = self.now()+8
        if self.task:
            self.task.cancel()
        self.task = e.pool.submit(self.preview, event)

    def preview(self, event):
        e = self.engine

        def valid():
            return (self.tip == event.key and event.session == e.tail.session and self.now() < self.until
                    and not e.stopping.is_set() and is_warframe_foreground())
        try:
            if not valid():
                return
            if event.kind != Kind.SELECT:
                return
            bounds = warframe_client_bounds()
            def selection_visible():
                if not bounds or not valid() or bounds != warframe_client_bounds():
                    return False
                frame = capture_warframe_client(expected_client=bounds)
                return (frame is not None and relic_selection_menu_visible(frame)
                        and valid() and bounds == warframe_client_bounds())
            if not selection_visible():
                return
            from game_advice import recommend
            rows = recommend(e)
            if not rows or not selection_visible():
                return
            packet = dict(event='game_advice', value=dict(kind='selection', rows=rows))
            with self.lock:
                if valid():
                    self.send(packet)
        except Exception:
            if valid():
                self.send(dict(event='notice',value='Не удалось подготовить игровую подсказку.'))
