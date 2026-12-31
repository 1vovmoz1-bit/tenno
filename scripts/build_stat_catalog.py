"""Rebuild the small offline Arsenal projection. Never read a player profile.
Input: a directory with pinned WFCD category JSON and optional official DE stat
pages named <english-warframe-slug>.html. See features/build_completeness/BUILD_STATISTICS.md.
"""
import argparse
import html
import json
import math
from pathlib import Path
import re

WFCD = "4d46e71468a7cfe91509d440ea385f4c455c7587"
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "electron_ui/src/features/build-completeness/stat-catalog.json"
CATEGORIES = ("Warframes", "Sentinels", "Pets", "Primary", "Secondary", "Melee")
BODY = dict(health="health", shield="shields", power="energy", armor="armor", sprintSpeed="sprint")
WEAPON = dict(criticalChance="crit", criticalMultiplier="critMult", procChance="status", fireRate="speed",
              magazineSize="mag", reloadTime="reload", multishot="multi", range="reach", comboDuration="combo")
LABELS = {
    "Ability Strength":"strength", "Ability Efficiency":"efficiency", "Ability Duration":"duration",
    "Ability Range":"radius", "Armor":"armor", "Health":"health", "Shield Capacity":"shields",
    "Energy Max":"energy", "Sprint Speed":"sprint", "Critical Chance":"crit", "Critical Damage":"critMult",
    "Status Chance":"status", "Fire Rate":"speed", "Fire Rate (x2 for Bows)":"bowSpeed",
    "Attack Speed":"speed", "Reload Speed":"reload", "Magazine Capacity":"mag", "Multishot":"multi",
    "Damage":"dmg", "Melee Damage":"dmg", "Heat":"heat", "Cold":"cold", "Electricity":"electricity",
    "Toxin":"toxin", "Radiation":"radiation", "Magnetic":"magnetic", "Impact":"impact",
    "Puncture":"puncture", "Slash":"slash", "Corrosive":"corrosive"}
FLAT = {"Range":"reach", "Combo Duration":"combo"}
DAMAGE = set("impact puncture slash heat cold electricity toxin blast radiation gas magnetic viral corrosive void tau true".split())
CRIT_SCOPE = {"crit", "critMult", "status", "dmg", "speed", "bowSpeed", "multi", "mag", "reload", "reach", "combo"} | DAMAGE

def number(n):
    return type(n) in (float, int) and math.isfinite(n) and 0 <= n < 10000000

def select(row, fields):
    return {dst: round(row[src], 5) for src, dst in fields.items() if number(row.get(src))}

def official_stats(row, directory):
    name = row["name"].removesuffix(" Prime")
    is_prime = name != row["name"]
    slug = name.lower().replace(" ", "-")
    if not re.fullmatch(r"[a-z0-9-]+", slug):
        return {}
    file = directory / (slug + ".html")
    if not file.is_file():
        return {}
    page = file.read_text(encoding="utf-8")
    title = re.search(r"<title>Warframe:\s*(.*?)</title>", page)
    if not title or html.unescape(title[1]).strip().lower() != name.lower():
        return {}
    # Some pages include normal and Prime stat blocks. Never mix them:
    # matching the normal item's rank-0 value alone is not proof of rank-30.
    blocks = re.split(r'<div class="WarframeStatBlock(?=[ "])([^"]*)">', page)
    selected = [body for classes,body in zip(blocks[1::2],blocks[2::2])
                if ("WarframeStatBlock--prime" in classes) == is_prime]
    if len(selected)!=1 or (is_prime and f'>{html.escape(row["name"])}</span>' not in page):
        return {}
    page = selected[0]
    pairs = re.findall(r'WarframeStatBlock-(label|value)">\s*([^<>]+?)\s*</div>',page)
    headings = re.findall(r'WarframeStatBlock-headingRight">(\d+)</div>', page)
    if headings[:2] != ["0","30"]:
        return {}
    result = {}
    fields = {"Health":"health","Shield":"shield","Armor":"armor","Energy":"power"}
    for i, (tag, label) in enumerate(pairs):
        if tag != "label" or label not in fields or i+2 >= len(pairs): continue
        a, b = pairs[i+1:i+3]
        if a[0] == b[0] == "value" and a[1].isdigit() and b[1].isdigit() and int(a[1]) == row.get(fields[label]):
            result[BODY[fields[label]]] = int(b[1])
    return result

# The first hitscan attack of these exact, ordinary firearms is a discrete
# projectile. Do not extrapolate to held beams, spooling/pellet ramps, a
# Kuva progenitor roll, burst sequences, alternate modes or explosions.
SHOT_PROFILES = {
    "Hek","Vaykor Hek","Mk1-Strun","Strun","Strun Wraith","Strun Prime","Corinth","Corinth Prime",
    "Mk1-Braton","Braton","Braton Vandal","Braton Prime","Baza","Baza Prime","Karak","Karak Wraith",
    "Grakata","Prisma Grakata","Lato","Lato Prime","Lato Vandal","Lex","Lex Prime",
}

def discrete_shot(row, attack, mode):
    # WFCD root totalDamage for these profiles is BEFORE pellet count.
    # Require independent matching fields, never divide or multiply an
    # ambiguous weapon-level damage sum to manufacture a missing attack.
    n = row.get("multishot")
    return (row.get("name") in SHOT_PROFILES and row.get("category") in ("Primary","Secondary")
            and row.get("trigger") in ("Auto","Semi") and mode.get("name") in ("Normal Attack","Buckshot")
            and attack.get("shot_type") == "Hit-Scan" and number(n) and n >= 1 and int(n) == n
            and all(number(row.get(k)) for k in ("totalDamage","criticalChance","criticalMultiplier"))
            and all(number(mode.get(k)) for k in ("dmg","crit","critMult"))
            and mode["dmg"] > 0 and math.isclose(mode["dmg"],row["totalDamage"],abs_tol=.001)
            and math.isclose(mode["crit"],100*row["criticalChance"],abs_tol=.01)
            and math.isclose(mode["critMult"],row["criticalMultiplier"],abs_tol=.001))

RESERVOIRS = "/lotus/powersuits/wisp/abilities/wispreservoirability"
WISP_PRIME = "/lotus/powersuits/wisp/wispprime"
FULMIN_PRIME = "/lotus/weapons/tenno/longguns/primefulmin/primefulmin"
BLEED_MODS = {
    "/lotus/upgrades/mods/rifle/weaponbleedonimpactprocriflemod",
    "/lotus/upgrades/mods/pistol/weaponbleedonimpactpistolmod",
}

NOVA_IDS = {"/lotus/powersuits/antimatter/anti", "/lotus/powersuits/antimatter/novaprime"}
MOLECULAR_PRIME = "/lotus/powersuits/antimatter/abilities/molecularprimeability"

def frame_abilities(row):
    # Slot number is part of this rule. Do not infer native abilities by name.
    abilities = row.get("abilities", [])
    if (row["uniqueName"].lower() in NOVA_IDS and len(abilities) > 3 and
            abilities[3].get("uniqueName", "").lower() == MOLECULAR_PRIME):
        return {"abilities":[MOLECULAR_PRIME]}
    if (row["uniqueName"].lower() == WISP_PRIME and
        any(a.get("uniqueName","").lower() == RESERVOIRS for a in row.get("abilities",[]))):
        return {"abilities":[RESERVOIRS]}
    return {}

def project_weapon(row):
    # Magazine/reload/reach/combo are weapon fields. Crit, status, speed and
    # damage belong to individual attacks, not the top-level WFCD aggregate.
    stats = select(row, {k:v for k,v in WEAPON.items() if v in ("mag","reload","multi","reach","combo")})
    stats = {k:v for k,v in stats.items() if v > 0}
    if row.get("type") == "Bow": stats["bow"] = True
    if row.get("category") == "Melee":
        stats.update(select(row,dict(windUp="windup",blockingAngle="blockAngle",heavyAttackDamage="heavy")))
        ft=row.get("followThrough")
        if number(ft) and ft <= 1: stats["followThrough"]=round(100*ft,5)
    attacks = []
    for a in (row.get("attacks") or [])[:24]:
        if not isinstance(a,dict) or not isinstance(a.get("name"),str) or not a["name"].strip(): continue
        mode = {"name":a["name"].strip()[:100], **select(a,dict(crit_chance="crit",crit_mult="critMult",
                                                                 status_chance="status",speed="speed"))}
        if ((row.get("category") in ("Primary","Secondary") and a.get("shot_type") in ("Hit-Scan","Projectile")
             and mode["name"] in ("Normal Attack","Single Pellet","Buckshot","Auto","Full Auto Mode","Semi-Auto Mode","Semi-Auto","Semi"))
            or (row.get("category") == "Melee" and mode["name"] == "Normal Attack")):
            mode["ordinaryInstance"]=True
        mode.update(select(a,dict(shot_speed="projectileSpeed",charge_time="chargeTime")))
        fall=a.get("falloff")
        if (isinstance(fall,dict) and all(number(fall.get(k)) for k in ("start","end","reduction"))
                and fall["end"] >= fall["start"] and fall["reduction"] <= 1):
            mode.update(fallStart=fall["start"],fallEnd=fall["end"],fallLoss=round(100*fall["reduction"],5))
        if row["uniqueName"].lower() == FULMIN_PRIME:
            # Stable editor IDs bound to an exact catalog profile, not display order.
            if (mode["name"],a.get("shot_type")) == ("Semi-Auto Mode","Projectile"): mode["modeId"]="fulmin:semi"
            if (mode["name"],a.get("shot_type")) == ("Full Auto Mode","Hit-Scan"): mode["modeId"]="fulmin:auto"
        d = a.get("damage")
        if isinstance(d,dict) and d and all(k in DAMAGE and number(v) for k,v in d.items()):
            # Never sum partial components, unknown damage types or two hit modes.
            mode["parts"] = {k:round(v,5) for k,v in d.items() if v}
            mode["dmg"] = round(sum(d.values()),5)
        if not attacks and a is row["attacks"][0] and discrete_shot(row,a,mode): mode["discreteShot"] = True
        attacks.append(mode)
    if not attacks and not row.get("attacks"):
        # No attack-level evidence; do not pretend root-only stats are one hit.
        # A named profile in the reference UI clearly distinguishes the fallback.
        mode = {"name":"Base Profile"}
        for k,dst in (("criticalChance","crit"),("criticalMultiplier","critMult"),("procChance","status"),("fireRate","speed")):
            if number(row.get(k)): mode[dst] = round(row[k]*(100 if dst in ("crit","status") else 1),5)
        if len(mode)>1: attacks.append(mode)
    if row["uniqueName"].lower()==FULMIN_PRIME:
        # WFCD root magazineSize is eight SEMI pulls, not eight battery units.
        # Root reloadTime includes regeneration; never apply generic reload math.
        stats.pop("mag",None)
        stats.pop("reload",None)
        if ({a.get("modeId") for a in attacks} == {"fulmin:semi","fulmin:auto"}
                and row.get("magazineSize")==8 and row.get("reloadTime")==2.7):
            stats["battery"]={"batteryCapacity":80,"rechargeDelay":0.7,"rechargeRate":40}
    if attacks: stats["attacks"] = attacks
    return stats

def project_mod(row):
    # Only unconditional, exact, leading independent lines. No substring
    # extraction after a trigger, stack, proc, set bonus or descriptive clause.
    # Unknown text remains visible in full through localized runtime WFCD data.
    levels = row.get("levelStats") or []
    if not levels or len(levels) != 1+row.get("fusionLimit",-2): return None
    if "/Aura/" in row["uniqueName"] or "/Stances/" in row["uniqueName"]: return None
    if row["uniqueName"].lower() in BLEED_MODS:
        rule=r"Impact Status Effects have (\d+)% chance to apply a Slash Status Effect \(x2 when Fire Rate is below 2\.5\)"
        values=[]
        for level in levels:
            lines=level.get("stats",[])
            m=re.fullmatch(rule,re.sub("<[^>]+>","",lines[0]).strip()) if len(lines)==1 else None
            if not m or not 0 <= int(m[1]) <= 50: return None
            values.append(int(m[1]))
        return {"_bleedOnImpact":values}
    parsed = []
    for level in levels:
        values = {}
        flags = set()
        for line in level.get("stats",[]):
            line = re.sub("<[^>]+>","",line).strip()
            m = re.fullmatch(r"([+-]\d+(?:\.\d+)?)(%|s)? (.+)", line)
            key = (LABELS if m and m[2]=="%" else FLAT).get(m[3]) if m else None
            if not key or key in values:
                flags.add("other")
                break
            values[key] = float(m[1])
        parsed.append((values, flags))
    keys = sorted(set.intersection(*(set(values) for values, _ in parsed)))
    if not keys: return None
    # Arrays are actual printed values for every rank, not max/(maxRank+1).
    result = {k:[int(v[k]) if v[k].is_integer() else v[k] for v,_ in parsed] for k in keys}
    if "/Sets/" in row["uniqueName"] or any(flags or set(values)!=set(keys) for values,flags in parsed):
        result["_part"] = True
    return result

def main(directory):
    index=json.loads((ROOT/"features/build_completeness/compatibility.json").read_text())
    out={"revision":WFCD,"equipment":{},"mods":{}}
    for cat in (*CATEGORIES,"Mods"):
        for r in json.loads((directory/f"{cat}.json").read_text(encoding="utf-8")):
            key=r["uniqueName"].lower()
            if key not in index["mods" if cat=="Mods" else "equipment"]: continue
            if cat=="Mods":
                data=project_mod(r)
                if data: out["mods"][key]=data
                continue
            if cat in ("Warframes","Pets","Sentinels"):
                projection={**select(r,BODY), **frame_abilities(r)}
                if cat!="Warframes": projection.pop("energy",None)
                if cap:=official_stats(r,directory): projection["rank30"]=cap
            else:
                projection=project_weapon(r)
            if projection: out["equipment"][key]=projection
    OUT.write_text(json.dumps(out,ensure_ascii=False,sort_keys=True,separators=(",",":"))+"\n",encoding="utf-8")
    print("equipment",len(out["equipment"]),"mods",len(out["mods"]),"rank30",sum("rank30" in e for e in out["equipment"].values()),"bytes",OUT.stat().st_size)

if __name__=="__main__":
    arg=argparse.ArgumentParser()
    arg.add_argument("directory",type=Path)
    main(arg.parse_args().directory)
