"""Estilos de juego (AP, letalidad, tanque, híbrido...) entre los que eliges antes de la partida.

Para cada campeon: si en op.gg hay gente que lo juega asi, se usan sus objetos y runas reales;
si no, una build base del estilo, marcada como experimental (sin datos).
"""
from collections import Counter

RING, BLADE, SHIELD, SWORD = [1056, 2003, 2003], [1055, 2003], [1054, 2003], [1036, 2003, 2003]


def _page(primary, perks, sub, sub_perks, shards):
    return {"primaryStyleId": primary, "subStyleId": sub, "selectedPerkIds": perks + sub_perks + shards}


AP, AS, HP = [5008, 5008, 5001], [5005, 5008, 5001], [5008, 5001, 5011]

# role: que objetos usar contra el equipo enemigo (COUNTER_FALLBACK). keys: runas clave que encajan.
STYLES = [
    dict(k="ap", name=("AP explosivo", "AP burst"), desc=("Mucho daño mágico de golpe", "Big magic burst"),
         role="mage", start=RING, boot=3020, items=[6655, 4645, 3089, 3157, 3135],
         keys={8112, 8128, 8214, 8229, 8369}, page=_page(8100, [8112, 8143, 8140, 8106], 8200, [8210, 8236], AP)),
    dict(k="ap_tanque", name=("AP resistente", "AP bruiser"), desc=("Daño mágico constante y vida", "Sustained magic damage and health"),
         role="mage", start=RING, boot=3020, items=[6653, 4633, 3116, 4629, 3157],
         keys={8010, 8992, 8229, 8437, 8214}, page=_page(8000, [8010, 9111, 9105, 8299], 8200, [8210, 8236], AP)),
    dict(k="letal", name=("AD letalidad", "AD lethality"), desc=("Asesino: matas de un combo", "Assassin: one-combo kills"),
         role="assassin", start=SWORD, boot=3158, items=[3142, 6697, 6696, 3814, 6694],
         keys={8112, 8128, 9923, 8369}, page=_page(8100, [8128, 8143, 8140, 8135], 8000, [9111, 8014], AP)),
    dict(k="luchador", name=("AD luchador", "AD bruiser"), desc=("Daño físico y aguante", "Physical damage and toughness"),
         role="fighter", start=BLADE, boot=3047, items=[3078, 3071, 3053, 6333, 6610],
         keys={8010, 8437, 8005}, page=_page(8000, [8010, 9111, 9104, 8299], 8400, [8473, 8451], AS)),
    dict(k="critico", name=("AD crítico", "AD crit"), desc=("Ataques básicos con golpes críticos", "Critical basic attacks"),
         role="marksman", start=BLADE, boot=3006, items=[3032, 3031, 3046, 3036, 3072],
         keys={8008, 8005, 8021, 8010, 9923}, page=_page(8000, [8008, 9111, 9104, 8014], 8300, [8345, 8347], AS)),
    dict(k="impacto", name=("Al impacto", "On-hit"), desc=("Velocidad de ataque y daño en cada golpe", "Attack speed and damage on every hit"),
         role="fighter", start=BLADE, boot=3006, items=[3153, 3124, 3302, 3091, 6672],
         keys={8005, 8008, 9923, 8010}, page=_page(8000, [8005, 9111, 9104, 8017], 8400, [8473, 8451], AS)),
    dict(k="hibrido", name=("Híbrido AD + AP", "Hybrid AD + AP"), desc=("Daño físico y mágico a la vez", "Physical and magic damage at once"),
         role="mage", start=BLADE, boot=3020, items=[3146, 3115, 3124, 3302, 3089],
         keys={8005, 8010, 8008, 8112}, page=_page(8000, [8005, 9111, 9104, 8014], 8200, [8210, 8236], AS)),
    dict(k="tanque", name=("Tanque", "Tank"), desc=("Aguantas todo y proteges al equipo", "Soak everything and protect the team"),
         role="tank", start=SHIELD, boot=3047, items=[3068, 3075, 6665, 4401, 3143],
         keys={8437, 8439, 8465}, page=_page(8400, [8437, 8446, 8473, 8451], 8000, [9111, 9105], HP)),
    dict(k="vida", name=("Vida gigante", "Giant health"), desc=("Muchísima vida que se vuelve daño", "Huge health that turns into damage"),
         role="fighter", start=SHIELD, boot=3047, items=[3084, 3748, 2501, 3083, 3053],
         keys={8437, 8010}, page=_page(8400, [8437, 8401, 8444, 8451], 8000, [9111, 8299], HP)),
    dict(k="apoyo", name=("Apoyo", "Enchanter"), desc=("Curas, escudos y mejoras a tu equipo", "Heals, shields and buffs for your team"),
         role="support", start=RING, boot=3158, items=[6617, 3504, 6616, 3107, 2065],
         keys={8214, 8465, 8351}, page=_page(8200, [8214, 8226, 8210, 8237], 8400, [8463, 8453], AP)),
    dict(k="veloz", name=("Velocidad máxima", "Max speed"), desc=("Corres más que nadie por el mapa", "Outrun everyone across the map"),
         role="fighter", start=SHIELD, boot=3009, items=[3142, 3742, 3078, 4629, 4401],
         keys={8230}, page=_page(8200, [8230, 8275, 8234, 8232], 8300, [8345, 8410], [5007, 5010, 5001])),
]
BY_KEY = {s["k"]: s for s in STYLES}

# Objetos que no se pueden llevar juntos (la tienda solo deja uno de cada grupo)
EXCLUSIVE = [{3074, 3748, 6698, 6631}, {3078, 3100, 6662, 2510}, {3033, 3036, 6694, 3071, 3302},
             {3135, 3137, 4010, 8010, 3302}, {3053, 3156, 6673, 2525}, {3068, 6664}, {3003, 3004, 3119, 2526}]
# Objetos cuyas categorias no dicen bien para que estilo son
FIXED = {3071: "luchador", 3302: "impacto", 2501: "vida", 3748: "vida", 3084: "vida", 3083: "vida",
         3814: "letal", 3091: "impacto", 3153: "impacto", 3124: "impacto", 6694: "letal", 6662: "tanque"}


def clash(item, others):
    return any(item in g and g & set(others) for g in EXCLUSIVE)


def item_style(iid, items):
    if iid in FIXED:
        return FIXED[iid]
    c = set(items[iid].get("categories") or [])
    if "SpellDamage" in c:
        if c & {"Damage", "AttackSpeed"} and "ManaRegen" not in c:
            return "hibrido"
        return "apoyo" if "ManaRegen" in c and iid != 6657 else "ap_tanque" if "Health" in c else "ap"
    if "CriticalStrike" in c:
        return "critico"
    if "Damage" in c:
        return "luchador" if "Health" in c else "letal" if "ArmorPenetration" in c else (
            "impacto" if "AttackSpeed" in c else "luchador")
    return "tanque"


def core_style(ids, items):
    """Estilo de un nucleo de objetos: el de la mayoria; AP mezclado con AD es hibrido."""
    kinds = Counter(item_style(i, items) for i in ids)
    top, n = kinds.most_common(1)[0]
    if n * 2 > len(ids):
        return top
    ap = sum(kinds[k] for k in ("ap", "ap_tanque"))
    if ap == len(ids):
        return "ap"
    if ap + kinds["hibrido"] and kinds["hibrido"] + kinds["impacto"] + kinds["critico"] + kinds["letal"] + kinds["luchador"]:
        return "hibrido"
    return None


def style_build(key, build, items, is_full, best_page):
    """Objetos y runas de un estilo. is_full(id): objeto completo que se vende. best_page: elige runas de op.gg."""
    s = BY_KEY[key]
    rows = []
    for r in build.get("core_items") or []:
        ids = [i for i in r.get("ids") or [] if is_full(i)]
        if len(ids) >= 2 and r.get("play", 0) >= 20 and core_style(ids, items) == key:
            rows.append(dict(r, ids=ids))
    real = max(rows, key=lambda r: r["play"]) if rows else None
    core = list(real["ids"]) if real else [i for i in s["items"] if is_full(i)][:3]
    rest = []
    for i in s["items"]:
        if is_full(i) and i not in core and not clash(i, core + rest):
            rest.append(i)
    runes = {tuple(r["primary_rune_ids"] + r["secondary_rune_ids"] + r["stat_mod_ids"]): r
             for r in (build.get("runes") or []) + [b for p in build.get("rune_pages") or [] for b in p.get("builds") or []]
             if r["primary_rune_ids"] and r["primary_rune_ids"][0] in s["keys"]}
    page = (best_page({"runes": list(runes.values())}) if real else None) or s["page"]
    return {"core": core, "rest": rest, "start": s["start"], "boot": s["boot"], "role": s["role"],
            "page": {k: page[k] for k in ("primaryStyleId", "subStyleId", "selectedPerkIds")},
            "wr": real["win"] / real["play"] if real else None, "play": real["play"] if real else 0}
