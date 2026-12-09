"""Reçete (işlem ağacı) motoru: GUI'siz saf işlevler.

Ana penceredeki reçete mantığının Qt içe aktarmayan karşılığı: parametre değerlerinin
doğrulanması, kayıt biçimi (serileştirme), ağacın çalıştırılması, ağaç düzenleme işlemleri,
anlık görüntü ve geri alma yığını. Bugünkü davranış bire bir korunur; arayüz bu işlevleri
ince sarmalayıcılarla çağırır.

Düğüm biçimi::

    {"op": Operation, "values": dict, "input": str, "result": str | None, "error": bool,
     "children": list, "parent": dict | None,
     # isteğe bağlı alanlar (yoksa varsayılanları geçerlidir)
     "error_text": str,      # hata iletisi ("<Tür>: <ileti>"; error True iken dolu)
     "disabled": bool,       # devre dışı: girdiyi aynen geçirir (yoksa False)
     "key_linked": bool}     # genel anahtara bağlı (yoksa False)

DİKKAT: düğümler döngüseldir (parent <-> children). Kimlik her yerde `is` ile karşılaştırılır;
`==` özdeş kardeşte yanlış düğümü bulur, özdeş dallarda RecursionError atar.
"""
from __future__ import annotations

import copy
import json
import math

#: Kayıt biçiminde yalnız True iken yazılan isteğe bağlı düğüm bayrakları (False olanlar
#: yazılmaz: eski sürümün kaydıyla bayt bayt aynı JSON; eski sürüm bilmediği alanı yok sayar).
FLAGS = ("disabled", "key_linked")


# ------------------------------------------------------------------ değerler
def num_range(prm):
    """Sayısal parametrenin form alanındaki (alt, üst) sınırı (ParamPanel.num_range ile aynı)."""
    if prm.ptype == "int":
        return (int(prm.minimum) if prm.minimum is not None else -1_000_000,
                int(prm.maximum) if prm.maximum is not None else 1_000_000)
    return (prm.minimum if prm.minimum is not None else -1e9,
            prm.maximum if prm.maximum is not None else 1e9)


def default_values(op):
    """Aracın parametre varsayılanları (yeni düğüm / form alanıyla aynı kural)."""
    d = {}
    for prm in op.params():
        if prm.ptype == "bool":
            d[prm.name] = bool(prm.default)
        elif prm.ptype in ("int", "float"):
            d[prm.name] = prm.default or 0
        elif prm.ptype == "choice":
            # Form alanıyla aynı kural: varsayılan listede yoksa ilk seçenek
            choices = prm.choices or []
            d[prm.name] = prm.default if prm.default in choices else (choices[0] if choices else "")
        else:
            d[prm.name] = prm.default if prm.default is not None else ""
    return d


def compatible_values(op, values):
    """Kayıtlı değerleri aracın güncel parametre türlerine göre doğrular/dönüştürür ve
    yalnız kullanılabilir olanları döndürür (kalanlar için çağıran varsayılanı kullanır).
    Sayılar form alanının aralığına kırpılır; böylece panelde görünen değer ile düğümde
    saklanan (çalıştırılan) değer baştan aynıdır. Listede olmayan seçenek METNİ korunur:
    eski sürümün seçenek adı olabilir ve araç onu hâlâ kabul edebilir (panel de gösterir)."""
    out = {}
    if not isinstance(values, dict):
        return out
    for prm in op.params():
        if prm.name not in values:
            continue
        v = values[prm.name]
        if prm.ptype == "bool":
            if isinstance(v, bool):
                out[prm.name] = v
        elif prm.ptype in ("int", "float"):
            if isinstance(v, bool) or not isinstance(v, (int, float, str)):
                continue
            try:
                num = int(v) if prm.ptype == "int" else float(v)
            except (ValueError, OverflowError):
                continue            # 'abc', NaN, sonsuz → varsayılan
            if not math.isfinite(num):
                continue
            lo, hi = num_range(prm)
            out[prm.name] = max(lo, min(hi, num))
        elif prm.ptype == "choice":
            if isinstance(v, str) and v:
                out[prm.name] = v
        elif isinstance(v, str):
            out[prm.name] = v
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            out[prm.name] = str(v)
    return out


def saved_values(op, saved):
    """Bir kayıttan (reçete düğümü / son araç parametreleri) geri yüklenecek değerler.
    Kayıtta BULUNAN parametreler kayıtlı değerini alır (compatible_values). Kayıtta hiç
    bulunmayan — yani kayıttan sonra eklenmiş — parametre için aracın isteğe bağlı
    `legacy_defaults` eşlemesindeki eski davranış değeri kullanılır; böylece eski kayıt,
    params() varsayılanı eski davranıştan farklı olsa da (ör. 'strict_pad') eski çıktısını
    verir. Yeni düğüm / yeni araç seçimi bu yoldan geçmez (params() varsayılanı geçerlidir)."""
    saved = saved if isinstance(saved, dict) else {}
    try:
        legacy = {k: v for k, v in getattr(op, "legacy_defaults", {}).items()
                  if k not in saved}
    except Exception:
        legacy = {}                 # bildirim eşleme değil: yok say, kayıt yine yüklensin
    out = compatible_values(op, legacy)
    out.update(compatible_values(op, saved))
    return out


# ------------------------------------------------------------------ düğüm
def new_node(op, parent=None, values=None):
    """Yeni (ağaca bağlanmamış) düğüm. values verilirse varsayılanların üzerine yazılır
    (kopyalanır; doğrulama çağıranın işidir). Genel anahtarı yazmak ve `key_linked`
    bayrağını kurmak çağıranın işidir."""
    vals = default_values(op)
    if values:
        vals.update(copy.deepcopy(dict(values)))
    return {"op": op, "values": vals, "input": "", "result": None, "error": False,
            "error_text": "", "children": [], "parent": parent,
            "disabled": False, "key_linked": False}


def _siblings(roots, node):
    parent = node["parent"]
    return parent["children"] if parent else roots


def _index(seq, node):
    """Düğümün listedeki konumu (kimlikle); yoksa None."""
    return next((k for k, n in enumerate(seq) if n is node), None)


def _locate(roots, node):
    """Düğümün kardeş listesi ve konumu. Düğüm BU ağaçta değilse (bağlanmamış yeni düğüm,
    silinmiş ya da geri alma sonrası yeniden kurulmuş eski ağaçtan kalan düğüm) ValueError:
    eski ağacın sessizce değiştirilmesi ya da anlaşılmaz bir TypeError yerine tek tip hata."""
    if node_path(roots, node) is None:
        raise ValueError("düğüm ağaçta değil")
    siblings = _siblings(roots, node)
    return siblings, _index(siblings, node)


# ------------------------------------------------------------------ kayıt biçimi
def serialize(roots):
    """Kayıt biçimi: {"op": ad, "values": dict, "children": [...]} + yalnız True olan
    bayraklar (disabled, key_linked)."""
    def ser(node):
        d = {"op": node["op"].name,
             "values": node["values"],
             "children": [ser(c) for c in node["children"]]}
        for flag in FLAGS:
            if node.get(flag) is True:
                d[flag] = True
        return d
    return [ser(r) for r in roots]


def _des(d, parent, lookup):
    if not isinstance(d, dict):     # bozuk kayıt: düğüm değil
        return None
    name = d.get("op", "")
    op = lookup(name) if isinstance(name, str) else None
    if op is None:                  # araç artık yoksa bu düğümü (ve dalını) atla
        return None
    # Kayıtlı değerleri güncel parametre varsayılanlarıyla birleştir; türü uymayan
    # değer yerine varsayılan kalır; kayıtta hiç bulunmayan parametre için aracın
    # bildirdiği eski davranış değeri geçerlidir (saved_values).
    merged = default_values(op)
    saved = d.get("values") if isinstance(d.get("values"), dict) else {}
    # Düğüme özgü eski davranış: kayıtta olmayan parametre (ör. Otomatik analizin Pano kanalı)
    # eski düğümde kapalı kalır — tek-araç kaydından (legacy_defaults) farklı olabilir
    try:
        node_legacy = {k: v for k, v in getattr(op, "node_legacy_defaults", {}).items()
                       if k not in saved}
    except Exception:
        node_legacy = {}
    merged.update(compatible_values(op, node_legacy))
    merged.update(saved_values(op, d.get("values")))
    node = {"op": op, "values": merged, "input": "", "result": None, "error": False,
            "error_text": "", "children": [], "parent": parent}
    for flag in FLAGS:
        node[flag] = d.get(flag) is True
    children = d.get("children")
    for cd in (children if isinstance(children, list) else []):
        cn = _des(cd, node, lookup)
        if cn is not None:
            node["children"].append(cn)
    return node


def deserialize(data, registry):
    """Kayıttan kökler listesi. Bilinmeyen araç dalıyla atlanır, bozuk kayıt yok sayılır."""
    roots = []
    for d in (data if isinstance(data, list) else []):
        n = _des(d, None, registry.get)
        if n is not None:
            roots.append(n)
    return roots


# ------------------------------------------------------------------ çalıştırma
def clear_node(node):
    """Düğümün ve TÜM alt dalının sonucunu/girdisini siler (bayat değer kalmasın)."""
    node["input"] = ""
    node["result"] = None
    node["error"] = False
    node["error_text"] = ""
    for ch in node["children"]:
        clear_node(ch)


# ------------------------------------------------------------------ reçetede Otomatik analiz
#: Reçete yolunda arka plan araçlarının (Otomatik analiz) sonuç önbelleği: aynı girdi + aynı
#: etkin değerler (Pano anahtarları dahil) ikinci kez hesaplanmaz. İş parçacığı güvenli.
MAGIC_RECIPE_CACHE = True
_CACHE_MAX = 16
_cache = {}             # anahtar → zengin sonuç (ekleme sırası = LRU sırası)
_cache_lock = __import__("threading").Lock()
#: Reçetede süre yalnız güvenlik ağıdır (en çok bu kadar); bağlayıcı sınır düğüm bütçesidir
RECIPE_TIME_CAP = 3.0


def recipe_node_budget(text):
    """Reçete yolundaki Otomatik analizin düğüm üst sınırı (girdi boyuna göre): sonuç makine
    yükünden bağımsız olsun diye 3 sn'lik süre sınırına takılmadan bitecek kadar küçük."""
    return max(20, 2_000_000 // max(1, len(text or "")))


def _cache_key(op, text, values):
    import hashlib
    try:
        vals = json.dumps(values, sort_keys=True, ensure_ascii=False, default=str)
    except Exception:
        return None
    h = hashlib.sha1(text.encode("utf-8", "surrogatepass")).hexdigest()
    return (op.name, h, len(text), vals)


def cached_rich(op, text, values):
    """Reçete yolunda arka plan aracının zengin sonucu: düğüm bütçeli (tekrarlanabilir) ve
    önbellekli. Süre sınırına takılırsa profil bunu söyler (sonuç makineye bağlı olabilir)."""
    vals = dict(values)
    cap = recipe_node_budget(text)
    vals["max_nodes"] = min(int(vals.get("max_nodes", cap) or cap), cap)
    tb = vals.get("time_budget", RECIPE_TIME_CAP)
    vals["time_budget"] = min(float(tb if tb is not None else RECIPE_TIME_CAP), RECIPE_TIME_CAP)
    key = _cache_key(op, text, vals) if MAGIC_RECIPE_CACHE else None
    if key is not None:
        with _cache_lock:
            hit = _cache.pop(key, None)
            if hit is not None:
                _cache[key] = hit           # en yeni
                return hit
    st = op.rich(text, vals)
    stats = st.get("stats") or {}
    if stats.get("stop_reason") == "time" and isinstance(st.get("profile"), list):
        st["profile"].append("Reçetede süre sınırına takıldı (sonuç makineye bağlı olabilir)")
    if key is not None:
        with _cache_lock:
            _cache[key] = st
            while len(_cache) > _CACHE_MAX:
                _cache.pop(next(iter(_cache)))
    return st


def clear_magic_cache():
    with _cache_lock:
        _cache.clear()


def run_tree(roots, src, *, resolve=None, rich_node=None, error_as_result=True):
    """Tüm ağacı `src` ile baştan çalıştırır; düğüm alanlarını yerinde doldurur.

    resolve(node) -> dict: çalıştırmada kullanılacak etkin değerler (verilmezse
    node["values"]; saklı değerler değişmez). Devre dışı düğüm girdisini aynen geçirir.
    Hata: error=True, error_text="<Tür>: <ileti>"; error_as_result=True iken result=
    "[HATA] <error_text>", değilse None. Hatalı düğümün TÜM alt dalı temizlenir.
    rich_node verilirse o düğümün zengin (rich) sonucu aynı hesaptan üretilip döndürülür
    (op.rich + op._format olan araçlarda; üretilemediyse None)."""
    rich_state = [None]

    def run_node(node, text):
        node["input"] = text
        if node.get("disabled"):
            node["result"] = text
            node["error"] = False
            node["error_text"] = ""
        else:
            try:
                op = node["op"]
                values = resolve(node) if resolve is not None else node["values"]
                fmt = getattr(op, "_format", None)
                if getattr(op, "background", False) and callable(fmt):
                    # Otomatik analiz: düğüm bütçeli + önbellekli; düz metin zengin sonuçtan
                    st = cached_rich(op, text, values)
                    node["result"] = fmt(st)
                    if node is rich_node:
                        rich_state[0] = st
                elif node is rich_node and callable(fmt) and callable(getattr(op, "rich", None)):
                    # Ağır analiz bir kez yapılır: düz metin, zengin sonuçtan biçimlenir
                    # (bu araçlarda run() = _format(rich()) — ör. Otomatik analiz)
                    st = op.rich(text, values)
                    node["result"] = fmt(st)
                    rich_state[0] = st
                else:
                    node["result"] = op.run(text, values)
                node["error"] = False
                node["error_text"] = ""
            except Exception as e:
                msg = f"{type(e).__name__}: {e}"
                node["result"] = f"[HATA] {msg}" if error_as_result else None
                node["error"] = True
                node["error_text"] = msg
        for ch in node["children"]:
            if node["error"]:
                clear_node(ch)      # hatalı düğümün tüm alt dalı: bayat sonuç kalmasın
            else:
                run_node(ch, node["result"])

    for root in roots:
        run_node(root, src)
    return rich_state[0]


# ------------------------------------------------------------------ sorgular
def walk(roots):
    """Tüm düğümler, ön-sıra (ebeveyn çocuklarından önce, kardeşler sırayla)."""
    stack = list(reversed(roots))
    while stack:
        n = stack.pop()
        yield n
        stack.extend(reversed(n["children"]))


def count(roots):
    return sum(1 for _ in walk(roots))


def error_count(roots):
    return sum(1 for n in walk(roots) if n.get("error"))


def first_error(roots):
    """Ön-sırada ilk hatalı düğüm; yoksa None."""
    return next((n for n in walk(roots) if n.get("error")), None)


def leaf_of_first_chain(roots):
    """İlk-çocuk zincirinin yaprağı; zincirde hata varsa hatalı düğüm. Boşsa None."""
    if not roots:
        return None
    n = roots[0]
    while n["children"] and not n.get("error"):
        n = n["children"][0]
    return n


def node_path(roots, node):
    """Düğümün kökten itibaren indeks yolu (ör. [0, 2]); ağaçta değilse None."""
    path = []
    while isinstance(node, dict):
        i = _index(_siblings(roots, node), node)
        if i is None:
            return None
        path.append(i)
        node = node["parent"]
    return path[::-1] or None


def node_at(roots, path):
    """node_path'in tersi; yol geçersizse None."""
    if not isinstance(path, list) or not path:
        return None
    nodes, node = roots, None
    for i in path:
        if isinstance(i, bool) or not isinstance(i, int) or not 0 <= i < len(nodes):
            return None
        node = nodes[i]
        nodes = node["children"]
    return node


def root_of(node):
    while node["parent"] is not None:
        node = node["parent"]
    return node


def chain_to(node):
    """Kökten düğüme (dahil) giden yol (kırıntı için)."""
    out = []
    while node is not None:
        out.append(node)
        node = node["parent"]
    return out[::-1]


def branch_size(node):
    """Düğüm ve tüm alt dalındaki düğüm sayısı (kendisi dahil)."""
    return count([node])


# ------------------------------------------------------------------ ağaç işlemleri
def add(roots, op, parent=None, values=None):
    """Yeni düğüm: parent verilirse son çocuğu, yoksa son kök olarak eklenir."""
    node = new_node(op, parent, values)
    (parent["children"] if parent is not None else roots).append(node)
    return node


def _record_values(op, values):
    """Değerlerin kayıt turundan (serialize → deserialize) geçmiş hâli: varsayılanlar +
    saved_values. Kopyalar bu değerleri alır; böylece geri al → yinele (anlık görüntü)
    sonrasında ağaç, işlemden hemen sonraki hâliyle bire bir aynıdır."""
    merged = default_values(op)
    merged.update(saved_values(op, values))
    return copy.deepcopy(merged)


def _clone(node, parent, with_branch, values=None):
    """Düğümün (isteğe bağlı dalıyla) ayrı nesnelerden kopyası; sonuç/girdi alanları boş.
    Kopya kayıt turundaki gibi kurulur (op aynı nesne, values _record_values, bayraklar
    kopyalanır); registry gerekmez. values verilirse düğümün değerleri yerine o kullanılır."""
    op = node["op"]
    c = {"op": op, "values": _record_values(op, node["values"] if values is None else values),
         "input": "", "result": None, "error": False, "error_text": "", "children": [],
         "parent": parent}
    for flag in FLAGS:
        c[flag] = node.get(flag) is True
    if with_branch:
        c["children"] = [_clone(ch, c, True) for ch in node["children"]]
    return c


def duplicate(roots, node, with_branch=True):
    """Düğümün kopyası, kardeş olarak hemen SONRASINA eklenir. Düğüm ağaçta değilse
    ValueError."""
    siblings, i = _locate(roots, node)
    cp = _clone(node, node["parent"], with_branch)
    siblings.insert(i + 1, cp)
    return cp


def insert_above(roots, node, op, values=None):
    """Yeni düğüm `node`'un yerine (aynı konuma) geçer; `node` onun tek çocuğu olur.
    Düğüm ağaçta değilse ValueError."""
    siblings, i = _locate(roots, node)
    new = new_node(op, node["parent"], values)
    siblings[i] = new
    new["children"].append(node)
    node["parent"] = new
    return new


def remove_only(roots, node):
    """Yalnız düğümü siler; çocukları aynı konuma, sırası korunarak üst düğüme bağlanır.
    Silinen düğümü (çocuksuz) döndürür. Düğüm ağaçta değilse ValueError."""
    siblings, i = _locate(roots, node)
    kids = node["children"]
    for ch in kids:
        ch["parent"] = node["parent"]
    siblings[i:i + 1] = kids
    node["children"] = []
    return node


def remove_branch(roots, node):
    """Düğümü tüm alt dalıyla siler; silinen düğümü döndürür. Düğüm ağaçta değilse
    ValueError."""
    siblings, i = _locate(roots, node)
    del siblings[i]
    return node


def move(roots, node, delta):
    """Düğümü kardeşleri arasında `delta` kadar taşır; sınır dışıysa hiçbir şey değişmez
    ve False döner. Düğüm ağaçta değilse ValueError."""
    siblings, i = _locate(roots, node)
    if not delta or not 0 <= i + delta < len(siblings):
        return False
    j = i + delta
    siblings.insert(j, siblings.pop(i))
    return True


def set_disabled(node, flag):
    node["disabled"] = bool(flag)
    return node


def branch_with_keys(roots, node, keys, key_name, with_branch=False, limit=20):
    """Her anahtar için `node`'un kardeş kopyası (sırayla, `node`'dan hemen sonra);
    kopyada values[key_name] = anahtar (kayıt turundaki gibi doğrulanmış) ve
    key_linked = False. En çok `limit` kopya (None: sınırsız, <= 0: hiç).
    Düğüm ağaçta değilse ya da key_name aracın parametresi değilse ValueError (kayıtta
    düşecek, etkisiz bir değerle birbirinin aynı kopyalar üretilmez)."""
    siblings, pos = _locate(roots, node)
    if key_name not in {prm.name for prm in node["op"].params()}:
        raise ValueError(f"'{key_name}' aracın parametresi değil")
    keys = list(keys)
    if limit is not None:
        keys = keys[:max(0, limit)]
    made = []
    for k in keys:
        cp = _clone(node, node["parent"], with_branch, {**node["values"], key_name: k})
        cp["key_linked"] = False
        pos += 1
        siblings.insert(pos, cp)
        made.append(cp)
    return made


# ------------------------------------------------------------------ anlık görüntü
def snapshot(roots, src, selected=None):
    """Reçete + kaynak metin + seçili düğümün yolu (JSON metni; geri alma kaydı)."""
    return json.dumps({"recipe": serialize(roots), "src": src,
                       "selected": node_path(roots, selected) if selected is not None else None},
                      ensure_ascii=False)


def restore(text, registry):
    """snapshot'ın tersi → (roots, src, selected_path). Bozuk metin → ([], "", None)."""
    try:
        d = json.loads(text)
    except (TypeError, ValueError):
        return [], "", None
    if not isinstance(d, dict):
        return [], "", None
    roots = deserialize(d.get("recipe"), registry)
    src = d.get("src")
    src = src if isinstance(src, str) else ""
    sel = d.get("selected")
    sel = sel if node_at(roots, sel) is not None else None
    return roots, src, sel


class UndoStack:
    """Geri alma / yineleme yığını. Kayıt, eylemden ÖNCEKİ durumun anlık görüntüsüdür.

    push(label, snap, coalesce=None): aynı `coalesce` anahtarıyla art arda gelen kayıtlar
    TEK kayıt olur (ilk kaydın durumu kalır; ör. parametre yazımı). Yeni kayıt yineleme
    dalını siler. undo/redo o anki durumu karşı yığına koyar.

    limit: geri alma kaydı sınırı (en eski düşer). None: sınırsız; 0: hiç kayıt tutulmaz
    (branch_with_keys'teki anlamla aynı). Negatif ya da tamsayı olmayan değer ValueError."""

    def __init__(self, limit=50):
        if limit is not None and (isinstance(limit, bool) or not isinstance(limit, int)
                                  or limit < 0):
            raise ValueError(f"limit None ya da >= 0 tamsayı olmalı: {limit!r}")
        self.limit = limit
        self._undo = []                 # [(label, snap)]
        self._redo = []
        self._coalesce = None

    def _trim(self):
        if self.limit is not None and len(self._undo) > self.limit:
            del self._undo[:len(self._undo) - self.limit]

    def push(self, label, snap, coalesce=None):
        self._redo.clear()
        if coalesce is not None and self._undo and coalesce == self._coalesce:
            return
        self._undo.append((label, snap))
        self._trim()
        self._coalesce = coalesce

    def seal(self):
        """Birleştirmeyi keser: sonraki kayıt aynı anahtarla gelse de yeni kayıt açar."""
        self._coalesce = None

    def can_undo(self):
        return bool(self._undo)

    def can_redo(self):
        return bool(self._redo)

    def undo(self, current_snap):
        if not self._undo:
            return None
        label, snap = self._undo.pop()
        self._redo.append((label, current_snap))
        self._coalesce = None
        return label, snap

    def redo(self, current_snap):
        if not self._redo:
            return None
        label, snap = self._redo.pop()
        self._undo.append((label, current_snap))
        self._trim()
        self._coalesce = None
        return label, snap

    def undo_label(self):
        return self._undo[-1][0] if self._undo else None

    def redo_label(self):
        return self._redo[-1][0] if self._redo else None

    def peek_undo(self):
        """Sıradaki geri alma kaydı ``(label, snap)`` (yığından çıkarmadan); yoksa None.
        Sarmalayıcı, o anki durumun anlık görüntüsünü kaydın biçimine göre kurmak için kullanır."""
        return self._undo[-1] if self._undo else None

    def peek_redo(self):
        """Sıradaki yineleme kaydı ``(label, snap)`` (yığından çıkarmadan); yoksa None."""
        return self._redo[-1] if self._redo else None

    def __len__(self):
        """Geri alma kaydı sayısı."""
        return len(self._undo)

    def clear(self):
        self._undo.clear()
        self._redo.clear()
        self._coalesce = None
