# Тесты Tenno Trade

Python-сьюты сгруппированы по функциональности: inventory, catalog, market, trade, relics, worldstate, bridge, collection_crafting. Существующие специализированные наборы (билды, реликвии, фарм, цели и сессии) сохранены. Общие проверки и контракт CI находятся на уровне tests/.

Из корня репозитория:

- Все Python-тесты: python -m unittest discover -s tests -t . -p "test_*.py" -q.
- Один набор или модуль: python -m unittest -v tests.inventory.test_inventory_paging.
- Полная Windows-проверка с тестами Python/Node, сборкой и проверкой ресурсов: scripts/CHECK_WINDOWS.cmd --no-pause.

Node-тесты компонентов остаются рядом с исходниками (electron_ui/src, electron_ui/native), а межмодульные сценарии и фикстуры — в тематических папках tests/. Запускай тесты из корня или через scripts/check_source.py: импорты общих фикстур используют полные имена пакетов. Тесты работают на моках и временных данных, не требуют запуска Warframe или авторизации WFM.
