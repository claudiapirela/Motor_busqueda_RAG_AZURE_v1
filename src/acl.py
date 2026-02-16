from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
from fnmatch import fnmatch
from typing import List, Optional

@dataclass(frozen=True)
class AclRule:
    """
    Reglas ACL simples para MVP:
    - rule_type:
        - 'area' -> pattern se compara contra el nombre del área (carpeta 1er nivel).
        - 'path' -> pattern se compara contra el path relativo (Area/sub/.../file.pdf).
        - 'file' -> igual que path, pero semánticamente enfocado en nombre/patrón de archivo.
    - allowed_groups: lista de grupos separados por ';' en el CSV.
    """
    rule_type: str
    pattern: str
    allowed_groups: List[str]

def load_acl_rules(csv_path: Path) -> List[AclRule]:
    rules: List[AclRule] = []
    if not csv_path.exists():
        return rules

    with csv_path.open("r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            rule_type = (row.get("rule_type") or "").strip().lower()
            pattern = (row.get("pattern") or "").strip()
            groups_raw = (row.get("allowed_groups") or "").strip()
            groups = [g.strip() for g in groups_raw.split(";") if g.strip()]

            if rule_type in {"area", "path", "file"} and pattern:
                rules.append(AclRule(rule_type=rule_type, pattern=pattern, allowed_groups=groups))

    return rules

def resolve_allowed_groups(
    *,
    area: str,
    rel_path_posix: str,
    rules: List[AclRule],
    default_groups: List[str],
) -> List[str]:
    """
    Decide allowed_groups usando prioridad:
      1) reglas tipo 'file' y 'path' (match contra rel_path_posix)
      2) reglas tipo 'area' (match contra area)
      3) default_groups

    rel_path_posix: ruta relativa con '/' (ej: 'Seguridad/Procedimientos/doc.pdf')
    """
    # 1) file/path
    for r in rules:
        if r.rule_type in {"file", "path"}:
            if fnmatch(rel_path_posix.lower(), r.pattern.lower()):
                return r.allowed_groups if r.allowed_groups else default_groups

    # 2) area
    for r in rules:
        if r.rule_type == "area":
            if fnmatch(area.lower(), r.pattern.lower()):
                return r.allowed_groups if r.allowed_groups else default_groups

    # 3) fallback
    return default_groups
