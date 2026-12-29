"""Synthetic Python bridge for the Windows UI test. All state lives in a temporary directory."""
import json
from pathlib import Path
import sys
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from core import snapshot_from_root
from electron_bridge import Engine
from item_database import compact
import relic_contents

def run(directory):
    engine = Engine.__new__(Engine)
    engine.lock = threading.RLock()
    engine._restored_inventory = engine._sales_dirty = False
    engine._sales_changed_at = 0
    gun = '/Lotus/Weapons/BratonPrime'
    ref = '/Lotus/Types/Game/Projections/T1VoidProjectionCitrinePrimeABronze'
    parts = [('Blueprint','Чертёж',1),('Barrel','Ствол',1),('Receiver','Ствольная коробка',0),('Stock','Приклад',2)]
    ids = ['/Lotus/'+name for name,_,_ in parts]
    cell = '/Lotus/Types/Items/MiscItems/OrokinCell'
    braton_art = ['blueprint.png','GenericGunPrimeBarrel.png','GenericGunPrimeReceiver.png','GenericGunPrimeStock.png']
    rows = compact('Primary',[dict(name='Braton Prime', imageName='BratonPrime.png', uniqueName=gun, buildTime=43200, buildPrice=15000,
        components=[dict(uniqueName=key, itemCount=1) for key in ids] + [dict(uniqueName=cell, itemCount=10)])])
    rows += compact('Components',[dict(name=part[0], uniqueName=key, imageName=image) for key,part,image in zip(ids,parts,braton_art)])
    cortege = '/Lotus/Weapons/Cortege'
    mech = ['/Lotus/Mech/'+name for name,_,_ in parts]
    mech_art = ['blueprint.png','RepairedEntratiMechGunBarrel.png','RepairedEntratiMechGunReceiver.png','RepairedEntratiMechGunStock.png']
    rows += compact('Arch-Gun',[dict(name='Cortege', uniqueName=cortege, imageName='ThanotechArchGun.png',
        buildTime=43200, buildPrice=20000, components=[dict(uniqueName=key, itemCount=1) for key in mech])])
    engine.snapshot = snapshot_from_root(dict(
        LastInventorySync=f'{int(time.time()):08x}'+'0'*16,
        XPInfo=[dict(ItemType=gun, XP=450000)], LongGuns=[],
        Recipes=[dict(ItemType=ids[0], ItemCount=1)],
        MiscItems=[dict(ItemType=key, ItemCount=part[2]) for key,part in zip(ids[1:],parts[1:])] +
        [dict(ItemType=cell,ItemCount=12),dict(ItemType=ref,ItemCount=3),dict(ItemType='/Lotus/Types/Items/MiscItems/VoidTearDrop',ItemCount=125)]))
    engine.items = engine.snapshot.items
    next(i for i in engine.items if i.game_ref==ref).game_name = 'Lith C3 Relic'
    engine.metadata = {gun.lower():{'name_ru':'Брэйтон Прайм'}}
    engine.metadata.update({key.lower():{'name_ru':label} for key,(_,label,_) in zip(ids,parts)})
    engine.metadata[cell.lower()] = dict(name='Orokin Cell',name_ru='Элемент питания Орокин',category='Resources',imageName='ComponentCell.png')
    engine.metadata[cortege.lower()] = dict(name_ru='Кортеж')
    for key,(name,label,_),image in zip(mech,parts,mech_art):
        engine.metadata[key.lower()] = dict(name=name,name_ru=label,imageName=image)
        engine.snapshot.collection_quantities[key.lower()] = None
    names = [('Lex Prime Barrel','Лекс Прайм: Ствол'),('Paris Prime String','Парис Прайм: Тетива'),
             ('Burston Prime Stock','Бёрстон Прайм: Приклад'),('Nikana Prime Blade','Никана Прайм: Клинок'),
             ('Vectis Prime Stock','Вектис Прайм: Приклад'),('Ash Prime Systems Blueprint','Эш Прайм: Чертёж системы')]
    engine.catalog = [dict(id=str(n),slug=en.lower().replace(' ','_'),ducats=[15,15,15,45,45,100][n],
        i18n={'en':{'name':en},'ru':{'name':ru}}) for n,(en,ru) in enumerate(names)]
    prices = {r['slug']:dict(sell=price,checked=int(time.time())-240) for r,price in zip(engine.catalog,[3,4,2,31,28,92])}
    engine.relic_prices = SimpleNamespace(ttl=1200,snapshot=prices.get)
    drops = {state:[dict(itemName=en,chance=chance) for (en,_),chance in zip(names,odds)]
        for state,odds in zip(relic_contents.STATES,[[25.33]*3+[11,11,2],[23.33]*3+[13,13,4],
                                                   [20]*3+[17,17,6],[16.67]*3+[20,20,10]])}
    (directory/'Lith_C3.json').write_text(json.dumps(dict(tier='Lith',relicName='C3',rewards=drops)))
    with patch('electron_bridge.CACHE_DIR',directory), patch.object(relic_contents,'CACHE_DIR',directory), \
         patch('item_database.load_database',return_value=(rows,[])),patch('mod_localization.load_mod_russian',return_value={}):
        for line in sys.stdin:
            req = json.loads(line)
            try:
                cmd = req['command']
                if cmd not in ('collection_snapshot','relic_snapshot','craft_reserve_preview','craft_reserve_confirm'):
                    raise ValueError('Unexpected command '+cmd)
                data = engine.dispatch(cmd,req['args'])
                print(json.dumps(dict(id=req['id'],ok=True,data=data)),flush=True)
            except Exception as exc:
                print(json.dumps(dict(id=req['id'],ok=False,error=str(exc))),flush=True)

if __name__ == '__main__':
    from tempfile import TemporaryDirectory
    with TemporaryDirectory() as temp:
        run(Path(temp))
