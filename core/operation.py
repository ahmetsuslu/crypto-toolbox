"""Çekirdek soyutlamalar: Param, Operation, Registry.

Her kriptolama/çözme aracı bir `Operation` alt sınıfıdır. Araç kendi
parametrelerini `params()` ile bildirir; GUI bu bildirime bakarak uygun
giriş widget'larını otomatik üretir. Böylece her aracın parametreleri
birbirinden bağımsız ve değişken olabilir.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, List, Optional


@dataclass
class Param:
    """Tek bir araç parametresinin bildirimi.

    ptype değerleri GUI'de hangi widget'ın çizileceğini belirler:
      - "text"       -> tek satır metin kutusu
      - "multiline"  -> çok satır metin kutusu
      - "password"   -> gizli metin kutusu
      - "int"        -> tam sayı spinbox
      - "float"      -> ondalık spinbox
      - "bool"       -> onay kutusu
      - "choice"     -> açılır liste (choices zorunlu)
    """

    name: str
    label: str
    ptype: str = "text"
    default: Any = None
    choices: Optional[List[str]] = None
    help: str = ""
    minimum: Optional[float] = None
    maximum: Optional[float] = None
    placeholder: str = ""  # boşken gösterilecek örnek metin
    #: Alanın rolü. "key": genel anahtarın yazılacağı alan (bkz. key_param).
    role: str = ""
    #: Alan ne zaman ETKİN? Değer sözlüğünü alan yüklem; None = her zaman. Yalnız arayüz
    #: ipucudur: run() gizlenen alanın değerini yine alır (bkz. is_active).
    active_if: Optional[Callable[[dict], bool]] = None
    #: Gelişmiş ayar: arayüzde katlanmış "Gelişmiş" bölümünde durur (değeri yine geçerlidir).
    advanced: bool = False


#: Genel anahtarın yazılabileceği tek satırlık alan türleri dışındakiler
_NOT_SINGLE_LINE = ("bool", "int", "float", "choice", "multiline")
#: Rol bildirilmemiş araçlarda genel anahtarın aranacağı alan adları (öncelik sırasıyla)
KEY_NAMES = ("key", "password", "pass", "passphrase")


def is_active(prm: Param, values: dict) -> bool:
    """Alan verilen değerlerle etkin mi? Yüklem yoksa ya da hata verirse etkin sayılır
    (eksik/bozuk değer sözlüğü arayüzü çökertmesin)."""
    if prm.active_if is None:
        return True
    try:
        return bool(prm.active_if(values if values is not None else {}))
    except Exception:
        return True


def key_param(op) -> Optional[str]:
    """Genel anahtarın yazılacağı parametrenin adı (yoksa None).

    Önce role == "key" olan ilk tek satırlık parametre; yoksa adı KEY_NAMES sırasındaki ilk
    parametre — yalnız tek satırlık metin türündeyse (yoksa None: daha sonraki adlara bakılmaz).
    """
    params = list(op.params())
    for prm in params:
        if prm.role == "key" and prm.ptype not in _NOT_SINGLE_LINE:
            return prm.name
    by_name = {prm.name: prm for prm in params}
    for name in KEY_NAMES:
        prm = by_name.get(name)
        if prm is not None:
            return name if prm.ptype not in _NOT_SINGLE_LINE else None
    return None


class Operation:
    """Tüm araçların temel sınıfı."""

    #: GUI'de görünen ad (benzersiz olmalı)
    name: str = "Unnamed"
    #: Kategori (sol ağaçta gruplama için)
    category: str = "Misc"
    #: Kısa açıklama
    description: str = ""

    def params(self) -> List[Param]:
        """Bu aracın parametrelerini döndürür."""
        return []

    def run(self, data: str, p: dict) -> str:
        """Girdiyi `data`, parametre sözlüğünü `p` alır, sonuç metnini döndürür."""
        raise NotImplementedError


class Registry:
    """Kayıtlı tüm araçları tutan basit kayıt defteri."""

    def __init__(self) -> None:
        self._ops: dict[str, Operation] = {}

    def register(self, op: Operation) -> None:
        if op.name in self._ops:
            raise ValueError(f"Aynı isimde iki araç: {op.name!r}")
        self._ops[op.name] = op

    def register_all(self, ops) -> None:
        for op in ops:
            self.register(op)

    def get(self, name: str):
        """Adı verilen aracı döndürür; yoksa None (KeyError fırlatmaz).
        Çağıranlar geçersiz/eski isimleri None kontrolüyle ele alır."""
        return self._ops.get(name)

    def all(self) -> List[Operation]:
        return sorted(self._ops.values(), key=lambda o: (o.category, o.name))

    def categories(self) -> List[str]:
        seen = []
        for op in self.all():
            if op.category not in seen:
                seen.append(op.category)
        return seen

    def by_category(self, category: str) -> List[Operation]:
        return [o for o in self.all() if o.category == category]
