"""
Smoke tests ACL (sin LLM).

Objetivo:
- Validar que el security trimming (allowed_groups) funciona.
- Validar que el filtro por área reduce el ruido y hace deterministas las pruebas.

Ejecución:
  python -m tests.acl_smoke_tests
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, List

from src.local_faiss.query import search_faiss


@dataclass
class Case:
    name: str
    query: str
    groups: List[str]
    area: Optional[str]
    expect_min_hits: int


def run_case(c: Case) -> bool:
    hits = search_faiss(
        c.query,
        user_groups=c.groups,
        top_k=8,
        area_filter=c.area,
        debug=False,
    )
    ok = len(hits) >= c.expect_min_hits

    print(f"\n=== {c.name} ===")
    print(f"query: {c.query}")
    print(f"groups: {c.groups}")
    print(f"area: {c.area!r}")
    print(f"hits: {len(hits)} (expect >= {c.expect_min_hits}) => {'OK' if ok else 'FAIL'}")

    # Extra: muestra 1er hit si existe
    if hits:
        h0 = hits[0]
        print(f"top_hit: area={h0.get('area')} rel_path={h0.get('rel_path')} page={h0.get('page')} allowed={h0.get('allowed_groups')}")

    return ok


def main():
    cases = [
        # Portal del empleado: permitido para el rol general (debería devolver resultados)
        Case(
            name="Portal permitido (rol general)",
            query="Cómo adjuntar un justificante",
            groups=["G_GENERAL"],
            area="Portal del empleado",
            expect_min_hits=1,
        ),
        # Portal del empleado: NO permitido para el rol de otra área (debería devolver 0)
        Case(
            name="Portal NO permitido (otro rol)",
            query="Cómo adjuntar un justificante",
            groups=["G_SST"],
            area="Portal del empleado",
            expect_min_hits=0,
        ),
        # Administración: permitido para el rol correspondiente (debería devolver resultados)
        Case(
            name="Administración permitido (rol correspondiente)",
            query="Cómo añadir un firmante",
            groups=["G_SST"],
            area="Administración CieP3",
            expect_min_hits=1,
        ),
        # Administración: NO permitido para rol general (debería devolver 0)
        Case(
            name="Administración NO permitido (rol general)",
            query="Cómo añadir un firmante",
            groups=["G_GENERAL"],
            area="Administración CieP3",
            expect_min_hits=0,
        ),
    ]

    results = [run_case(c) for c in cases]
    passed = sum(1 for r in results if r)
    print(f"\nSMOKE SUMMARY: {passed}/{len(cases)} passed")

    # Exit code para CI / automatización
    raise SystemExit(0 if passed == len(cases) else 1)


if __name__ == "__main__":
    main()
