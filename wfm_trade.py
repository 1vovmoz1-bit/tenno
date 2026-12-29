"""Authenticated WFM order integration. Explicit opt-in, no credential persistence.

Only published via the documented v2 API after server-side authentication.
All secrets live in RAM; do not log payload/headers. No automatic retries of POST.
"""
from __future__ import annotations
import json
import re
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Callable
from planner import Draft, validate_batch, eligible, make_draft, MAX_PRICE_AGE
from categories import is_requiem_mod
import core
from diagnostics import log_event, log_exception

V2_API = "https://api.warframe.market/v2"
USER_AGENT = "TennoTrade/0.5.24 (local Windows inventory sale assistant)"

class MarketAuthError(RuntimeError): pass
class MarketAPIError(RuntimeError): pass
class MarketUncertainError(MarketAPIError): pass


# WFM errors are untrusted network data. Extract only short validation details;
# never persist raw HTTP bodies, request headers or account identifiers.
_ERROR_FIELDS = frozenset({'itemId', 'type', 'platinum', 'quantity', 'visible',
                           'perTrade', 'rank', 'charges', 'subtype',
                           'amberStars', 'cyanStars'})


def _safe_error_text(value):
    """Accept human-readable validator text, but reject reflected secrets/JSON."""
    if not isinstance(value, str) or not (1 <= len(value) <= 180):
        return ''
    if re.search(r'(?i)\b(cookie|jwt|bearer|authorization|password|secret|session|token|set-cookie)\b', value):
        return ''
    if re.search(r'[A-Za-z0-9_-]{36,}|https?://|[@={}\[\]\\]', value):
        return ''
    if not re.fullmatch(r"[\w\sа-яА-ЯёЁ.,:;!?()'/-]+", value):
        return ''
    return value.strip()[:160]


def _validation_error_info(err):
    """Read one bounded WFM error body; return only safely summarized diagnostics."""
    try:
        raw = err.read(16385)
        if not raw or len(raw) > 16384:
            return (), '', ''
        payload = json.loads(raw)
    except (OSError, ValueError, TypeError, UnicodeError):
        return (), '', ''
    fields = set()
    errors = []
    codes = []

    def visit(node, depth=0):
        if depth > 5 or len(fields) >= 10:
            return
        if isinstance(node, dict):
            for key, value in list(node.items())[:24]:
                if key in _ERROR_FIELDS:
                    fields.add(key)
                # Many validators return [{field: 'charges', message: ...}]
                # instead of a dict keyed by the rejected field.
                if key in ('field', 'property', 'param', 'parameter', 'path') and isinstance(value, str):
                    field = value.strip('/').split('/')[-1].split('.')[-1]
                    if field in _ERROR_FIELDS:
                        fields.add(field)
                if key in ('code', 'errorCode', 'error_code'):
                    if isinstance(value, str) and re.fullmatch(r'[A-Za-z][\w.:-]{0,60}', value):
                        codes.append(value)
                if key == 'error' and isinstance(value, str):
                    error_text = _safe_error_text(value)
                    if error_text:
                        if re.fullmatch(r'[A-Za-z][\w.:-]{0,60}', error_text):
                            codes.append(error_text)
                        else:
                            errors.append(error_text)
                if key in ('message', 'description', 'reason', 'detail'):
                    message = _safe_error_text(value)
                    if message:
                        errors.append(message)
                if isinstance(value, (dict, list)):
                    visit(value, depth+1)
        elif isinstance(node, list):
            for value in node[:12]:
                visit(value, depth+1)

    visit(payload)
    return tuple(sorted(fields)), (codes[0] if codes else ''), (errors[0] if errors else '')


def _parse_http_error(err, fields=(), error_code='', message=''):
    code = getattr(err, 'code', 0)
    if code in (401, 403):
        return f'HTTP {code}: WFM не разрешил операцию. Проверь авторизацию и подтверждение аккаунта.'
    if code == 429:
        return 'HTTP 429: лимит запросов WFM. Не повторяй неподтверждённый ордер автоматически.'
    if code == 400:
        details = (' Поля: ' + ', '.join(fields) + '.' if fields else '')
        reason = (' Причина WFM: ' + message + '.' if message else '')
        reference = (' Код: ' + error_code + '.' if error_code else '')
        return ('HTTP 400: параметры ордера отклонены сервером WFM.' + details + reference + reason +
                ' Подробности смотри в диагностике TennoTrade.')
    return f'Warframe Market: HTTP {code}.'


def default_request(method, url, headers, body=None):
    """Use the SAME rate limiter as catalog and price queries, with no POST retries."""
    with core._api_lock:
        delta=time.monotonic()-core._api_last_call
        if delta < .45: time.sleep(.45-delta)
        core._api_last_call=time.monotonic()
    data = json.dumps(body).encode('utf-8') if body is not None else None
    request = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=18) as r:
            raw=r.read()
            content=json.loads(raw) if raw else {}
            return r.status, dict(r.headers), content
    except urllib.error.HTTPError as e:
        # Every unsigned WFM visitor can receive an anonymous JWT cookie.
        # 401 from /v2/me is expected during manual login and session restore.
        # Do not flood the incident log with it or suggest publishing is broken.
        if method == 'GET' and url.endswith('/me') and e.code == 401:
            raise MarketAuthError('WFM ещё не авторизован (HTTP 401)') from None
        # No request body, headers, cookies or raw response bodies reach the logs.
        fields, error_code, message = _validation_error_info(e)
        incident = log_exception('app', 'wfm-trade-http-rejected', e,
                                 details={'code':e.code, 'result':method,
                                          'target':'create-order' if method=='POST' else 'market-api'})
        if fields:
            log_event('app', 'wfm-validation-fields', level='ERROR',
                      details={'target': ','.join(fields), 'code':e.code})
        if error_code:
            log_event('app', 'wfm-validation-code', level='ERROR',
                      details={'result':error_code, 'code':e.code})
        if message:
            log_event('app', 'wfm-validation-message', level='ERROR',
                      details={'result':message, 'code':e.code})
        # The incident ID links user-visible errors to their traceback in the portable log.
        raise MarketAPIError(_parse_http_error(e, fields, error_code, message) + f' [Код диагностики: {incident}]') from None
    except (urllib.error.URLError, OSError, TimeoutError) as e:
        log_exception('app', 'wfm-trade-network-' + method.lower(), e)
        # A network failure on POST is ambiguous: server may have created the order.
        if method == "POST" and url.endswith('/order'):
            raise MarketUncertainError("Нет подтверждения ответа сервера. Объявление МОГЛО создаться. Проверь 'Мои ордера' на сайте перед повтором.") from None
        raise MarketAPIError("Сеть недоступна или WFM не отвечает.") from None


def normalized_jwt(raw):
    value=raw.strip()
    for prefix in ("JWT ", "Bearer "):
        if value.lower().startswith(prefix.lower()): value=value[len(prefix):].strip()
    if not value or len(value)>8192 or any(c.isspace() for c in value):
        raise MarketAuthError("Некорректный API-токен")
    return value


class WFMTradeClient:
    def __init__(self, transport: Callable=default_request):
        self._transport=transport
        self._token=None
        self.username = ''  # /v2/me slug, verified server-side; never guessed.
        self._lock=threading.RLock()
        self.session_revision = 0

    @property
    def connected(self): return bool(self._token)

    @property
    def token(self): return self._token

    def disconnect(self):
        with self._lock:
            self._token=None
            self.session_revision += 1
            self.username=''

    def connect_with_token(self, token: str):
        """Authenticate without switching account during any ongoing order edit."""
        cleaned=normalized_jwt(token)
        with self._lock:
            old=self._token
            old_name=self.username
            self._token=cleaned
            try:
                me=self._request("GET","/me")
                if not isinstance(me,dict) or not me.get("id"):
                    raise MarketAuthError("WFM не подтвердил вход (/v2/me)")
                self.my_orders()
                slug=me.get('slug')
                self.username=slug.strip() if isinstance(slug,str) else ''
                self.session_revision += 1
            except Exception:
                self._token=old
                self.username=old_name
                raise

    def order_lock(self):
        """Keep the same authenticated session through preflight, write and verification."""
        return self._lock

    def submit_order_change(self, action, order_id, body):
        """One dispatch of a validated, confirmed change. The caller reconciles /orders/my."""
        if action == 'create':
            return self._request('POST', '/order', body)
        path = '/order/' + self._order_id(order_id)
        if action == 'close':
            return self._request('POST', path + '/close', body)
        if action == 'delete':
            return self._request('DELETE', path)
        if action in ('update', 'visibility'):
            return self._request('PATCH', path, body)
        raise ValueError('Операция недоступна. Открой ордер на WFM.')

    def _request(self, method, path, data=None):
        if not self._token: raise MarketAuthError("Нет подтверждённой API-сессии Warframe Market")
        headers={"User-Agent":USER_AGENT,"Accept":"application/json","Content-Type":"application/json",
                 "Cookie":"JWT="+self._token,"Origin":"https://warframe.market",
                 "Referer":"https://warframe.market/","Platform":"pc","Crossplay":"true","Language":"ru"}
        code, _, body=self._transport(method,V2_API+path,headers,data)
        if not 200<=code<300: raise MarketAPIError(f"Неожиданный ответ HTTP {code}")
        if not isinstance(body,dict) or body.get('error') is not None:
            raise MarketAPIError("WFM вернул ошибку или неизвестный формат ответа")
        return body.get('data')

    def my_orders(self) -> list[dict]:
        data=self._request('GET','/orders/my')
        if not isinstance(data, list) or not all(isinstance(row, dict) and row.get('id') for row in data):
            raise MarketAPIError('Не удалось получить мои объявления. Доступ не подтверждён')
        return data

    @staticmethod
    def _order_id(order_id: str) -> str:
        if not isinstance(order_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", order_id):
            raise ValueError('Неверный ID объявления')
        return order_id

    def _owned_order(self, order_id: str) -> dict:
        order = next((row for row in self.my_orders() if str(row.get('id')) == order_id), None)
        if order is None:
            raise MarketAPIError('Объявление не найдено среди твоих ордеров WFM')
        return order

    def update_order(self, order_id: str, *, platinum: int | None = None,
                     quantity: int | None = None, check_increase=None) -> dict:
        """Patch only requested fields and verify by GET, without mutation retries."""
        self._order_id(order_id)
        changes = {}
        if platinum is not None:
            if type(platinum) is not int or not 1 <= platinum <= 900000:
                raise ValueError('Цена должна быть от 1 до 900000 пл.')
            changes['platinum'] = platinum
        if quantity is not None:
            if type(quantity) is not int or not 1 <= quantity <= 9999:
                raise ValueError('Количество должно быть от 1 до 9999')
            changes['quantity'] = quantity
        if not changes:
            raise ValueError('Не указаны изменения ордера')
        with self._lock:
            orders = self.my_orders()
            original = next((o for o in orders if str(o.get('id')) == order_id), None)
            if original is None:
                raise MarketAPIError('Объявление не найдено среди твоих ордеров WFM')
            if check_increase and quantity is not None and original.get('type') != 'buy':
                if original.get('type') != 'sell' or type(original.get('quantity')) is not int:
                    raise ValueError('Не удалось проверить исходный ордер')
                if quantity > original['quantity']:
                    check_increase(original, quantity, [o for o in orders if o is not original])
            bulk = original.get('perTrade')
            final_quantity = changes.get('quantity', original.get('quantity'))
            if type(bulk) is int and bulk > 1 and final_quantity % bulk:
                raise ValueError(f'Количество должно быть кратно {bulk} (perTrade)')
            changes = {key: value for key, value in changes.items() if original.get(key) != value}
            if not changes:
                return original
            try:
                self._request('PATCH', '/order/' + order_id, changes)
            except MarketAPIError as exc:
                raise MarketUncertainError('Изменение ордера не подтверждено: '+str(exc)+
                    ' Сначала обнови список ордеров на WFM, не повторяй запрос вслепую.') from None
            updated = self._owned_order(order_id)
            if any(updated.get(field) != value for field, value in changes.items()):
                raise MarketUncertainError('WFM не подтвердил новые параметры при чтении. Проверь ордер на сайте.')
            return updated

    def update_order_price(self, order_id: str, platinum: int) -> dict:
        return self.update_order(order_id, platinum=platinum)

    def delete_order(self, order_id: str) -> None:
        """Remove a listing WITHOUT recording a sale. Requires UI confirmation."""
        self._order_id(order_id)
        with self._lock:
            self._owned_order(order_id)
            try:
                self._request('DELETE', '/order/' + order_id)
            except MarketAPIError as exc:
                raise MarketUncertainError('Удаление не подтверждено: '+str(exc)+
                    ' Сначала проверь список на WFM, не повторяй удаление.') from None
            if any(str(o.get('id')) == order_id for o in self.my_orders()):
                raise MarketUncertainError('Удаление не подтверждено: объявление осталось на WFM.')

    def close_order(self, order_id: str, quantity: int) -> dict:
        """Record a completed trade, reduce quantity or remove fully sold order."""
        self._order_id(order_id)
        if type(quantity) is not int or not 1 <= quantity <= 9999:
            raise ValueError('Проданное количество должно быть от 1 до 9999')
        with self._lock:
            original = self._owned_order(order_id)
            available = original.get('quantity')
            if type(available) is not int or not 1 <= available <= 9999:
                raise MarketAPIError('WFM не вернул корректное количество ордера')
            if quantity > available:
                raise ValueError('Продано больше, чем указано в ордере; сначала обнови список')
            bulk = original.get('perTrade')
            if type(bulk) is int and bulk > 1 and quantity % bulk:
                raise ValueError(f'Проданное количество должно быть кратно {bulk} (perTrade)')
            try:
                transaction = self._request('POST', '/order/' + order_id + '/close', {'quantity':quantity})
            except MarketAPIError as exc:
                raise MarketUncertainError('Закрытие сделки не подтверждено: '+str(exc)+
                    ' Проверь журнал сделок WFM перед повтором.') from None
            # Never resend POST on ambiguous outcome.
            if not isinstance(transaction, dict) or not transaction.get('id'):
                raise MarketUncertainError('WFM не вернул ID сделки. Проверь историю WFM перед повтором.')
            remaining = next((o for o in self.my_orders() if str(o.get('id')) == order_id), None)
            expected = available - quantity
            if expected == 0 and remaining is not None:
                raise MarketUncertainError('Ордер ещё виден на WFM, проверь сделку в профиле.')
            if expected > 0 and (remaining is None or remaining.get('quantity') != expected):
                raise MarketUncertainError('Остаток ордера на WFM не совпадает с ожидаемым. Проверь сделку.')
            return transaction

    def publish(self, draft:Draft, item, *, existing: list[dict]) -> dict:
        if not self.connected: raise MarketAuthError('Нет соединения с WFM')
        ok,why=eligible(item,manual_check=draft.is_manual_tradability)
        if not ok: raise MarketAPIError(f'{item.name}: {why}')
        if item.key != draft.item_key or item.market_id != draft.market_id:
            raise MarketAPIError('Внутренние данные предмета изменились')
        if has_matching_order(existing,draft):
            raise MarketAPIError(f'{draft.name}: SELL-ордер уже существует. Измени его в разделе «Мои ордера».')
        data=order_body(draft, item)
        # Log only public field names. Never write JWT, headers or order body.
        log_event('app','wfm-create-order-schema',
                  details={'target':','.join(sorted(data.keys()))})
        created=self._request('POST','/order',data)
        if not isinstance(created,dict) or not created.get('id'):
            raise MarketUncertainError('Ответ POST не содержит ID. Проверь опубликованные ордера перед повтором.')
        return created


def has_matching_order(orders: list[dict], draft: Draft) -> bool:
    for o in orders:
        if o.get('type')!='sell' or str(o.get('itemId',''))!=str(draft.market_id):continue
        # For servers omitting optional rank/charges, block duplicates conservatively.
        if draft.charges is not None and o.get('charges') not in (None, draft.charges):continue
        if draft.rank is not None and o.get('rank') not in (None, draft.rank):continue
        return True
    return False


def order_body(draft: Draft, item) -> dict:
    if draft.quantity < 1 or draft.quantity > item.quantity: raise ValueError('Некорректное количество')
    data={'itemId': draft.market_id, 'type':'sell', 'platinum':int(draft.platinum),
          'quantity':int(draft.quantity), 'visible':True}
    if item.bulk: data['perTrade']=1
    # WFM v2 validates variant fields AGAINST PER-ITEM CAPABILITIES, not against
    # the physical item's game mechanics. Requiem 3/3 is verified from the
    # *inventory* (RawUpgrades); maxCharges/maxRank in the public WFM item detail
    # describe WHICH order fields are accepted, not whether the game mod has 3
    # uses left. Both attributes are optional in the documented Item model.
    if is_requiem_mod(item):
        # Remaining uses come from rank in the inventory, not a 3/3 guess.
        # WFM permits variant keys only when the item advertises them.
        if type(item.max_charges) is int and item.max_charges >= 0:
            if type(draft.charges) is int:
                if not 0 <= draft.charges <= item.max_charges:
                    raise ValueError('Количество зарядов противоречит каталогу WFM')
                data['charges'] = draft.charges
            # Unknown uses: omit the field rather than invent 3. The server
            # may reject a required missing value; the UI warns beforehand.
        if type(item.max_rank) is int and item.max_rank >= 0:
            if type(draft.rank) is int:
                if not 0 <= draft.rank <= item.max_rank:
                    raise ValueError('Ранг Реквием-мода противоречит каталогу WFM')
                data['rank'] = draft.rank
    else:
        if isinstance(item.max_rank, int) and item.max_rank >= 0:
            if draft.rank is None:
                raise ValueError('Ранг не определён')
            data['rank'] = int(draft.rank)
        if isinstance(item.max_charges,int) and item.max_charges>0:
            raise ValueError('Другие заряжаемые товары пока не поддерживаются')
    return data


def requiem_candidates(items, fingerprint, *, min_platinum=5, now=None, insights=None):
    """All unreserved Requiem variants with comparable online SELL prices."""
    now=time.time() if now is None else now
    result=[];skipped=[];unique=set()
    insights=insights or {}
    for it in items:
        if not is_requiem_mod(it) or it.quantity<1:continue
        # Automatic batches should not send ambiguous variants that may stop
        # subsequent valid listings. Manual one-item sales still show a warning.
        if it.charges is None:
            skipped.append((it.name,'Заряды не удалось определить из инвентаря'))
            continue
        ok, why=eligible(it,manual_check=True)
        if not ok: skipped.append((it.name,why));continue
        if it.price_checked is None or now-it.price_checked>MAX_PRICE_AGE:
            skipped.append((it.name,'Нет актуальной цены'));continue
        if it.sell_per_trade!=1 or it.sell_unit is None:
            skipped.append((it.name,'Нет сопоставимого SELL'));continue
        insight=insights.get(it.key)
        recommended=(insight.suggested_price if insight and insight.suggested_price is not None
                     else int(it.sell_unit+0.999999))
        if recommended<=min_platinum:
            skipped.append((it.name,f'Рекомендуемая цена не выше {min_platinum} пл.'));continue
        try:
            d=make_draft(it,fingerprint,quantity=it.quantity,platinum=recommended,manual_check=True)
        except ValueError as e:
            skipped.append((it.name,str(e)));continue
        identity=(d.market_id,d.rank,d.charges)
        if identity in unique:continue
        unique.add(identity);result.append(d)
    return result,skipped


def publish_batch(client:WFMTradeClient, drafts, by_key, fingerprint, progress=None, is_current=None, *, preflight=None):
    """One user-confirmed batch. Abort on uncertain POST; no unsafe automatic replay."""
    # Validate stock against the exact same authenticated order list used for deduplication.
    orders = None
    if preflight is not None:
        orders = client.my_orders()
        by_key = preflight(orders)
    errors=validate_batch(drafts,by_key,fingerprint)
    if errors: raise MarketAPIError('Проверка списка: '+ '; '.join(errors[:5]))
    if is_current is not None and not is_current():
        raise MarketAPIError('Инвентарь изменился после подготовки публикации.')
    orders=list(client.my_orders() if orders is None else orders)   # checks hidden orders too
    results=[]
    for i,d in enumerate(drafts,1):
        if is_current is not None and not is_current():
            raise MarketAPIError('Инвентарь изменился; дальнейшие SELL не отправлены.')
        if has_matching_order(orders,d):
            results.append((d,'duplicate','Такой SELL уже есть'))
            if progress: progress(i,len(drafts),d.name,'duplicate')
            continue
        try:
            result=client.publish(d,by_key[d.item_key],existing=orders)
            orders.append({'id':result['id'],'type':'sell','itemId':d.market_id,
                           'rank':d.rank,'charges':d.charges})
            results.append((d,'published',str(result['id'])))
            if progress: progress(i,len(drafts),d.name,'published')
        except (MarketUncertainError, OSError, json.JSONDecodeError, UnicodeError):
            # One GET after a lost response. Even an exact match cannot authorize the next POST.
            try:
                current = client.my_orders()
                expected = order_body(d, by_key[d.item_key])
                matches = [r for r in current if r.get('id') and all(r.get(k) == v for k,v in expected.items())]
                note = ('Ордер с этими параметрами найден на WFM.' if len(matches) == 1
                        else 'Точное совпадение не подтверждено. Проверь ордера на WFM.')
            except (MarketAPIError, MarketAuthError, OSError, ValueError):
                note = 'Не удалось сверить ордера. Открой WFM.'
            results.append((d,'uncertain', note + ' Пакет остановлен без повтора.'))
            if progress: progress(i,len(drafts),d.name,'uncertain')
            break  # MUST NOT retry a possibly successful POST
        except (MarketAPIError, ValueError) as e:
            results.append((d,'failed',str(e)))
            if progress: progress(i,len(drafts),d.name,'failed')
            break  # server rejected one write; avoid repeated potentially invalid posts
    return results
