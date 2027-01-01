"""Riven comparison is local until WFM documents a public auction-search API."""
import re

# https://docs.warframe.market/docs/intro/ : legacy v1 is unsupported.
# The v2 Riven manifests are reference data, not listings. Do not query
# ordinary item orders or substitute guessed prices for Riven contracts.
def search(args):
    slug = args.get('slug')
    if not isinstance(slug, str) or not re.fullmatch('[a-z0-9_]{1,72}', slug):
        raise ValueError('Нужен идентификатор оружия WFM латиницей.')
    raise ValueError('Автопоиск модов Разлома недоступен: публичный поиск контрактов WFM v2 не подтверждён. Добавь предложение вручную.')
