# Se agregó 02/02/2026: Se añadió una respuesta estándar cuando no hay hits tras ACL/área
# Se agregó también:
""" Distingue 3 causas:

- Área inválida (typo)
- 0 hits tras ACL/área (sin info accesible)
- había hits pero min_score filtró todo (umbral muy alto)"""

# src/local_rag/rag_query.py
# ------------------------------------------------------------
# RAG local (FAISS) con:
#  - Filtro ACL por grupos
#  - Filtro opcional por área (carpeta)
#  - Validación de área con sugerencias (evita typos: Capto4 vs Captor4)
#  - Filtro por min_score (umbral de relevancia)
#  - Reducción de ruido por búsqueda global: --top-docs (mantener solo los N docs más relevantes)
#  - Referencias deterministas (NO las genera el LLM; se construyen desde hits reales)
#  - Renumeración de listas (evita saltos 3->6)
# ------------------------------------------------------------

from __future__ import annotations

import argparse
import re
from pathlib import Path
from typing import List, Dict, Any, Optional

from dotenv import load_dotenv
from openai import OpenAI

# IMPORTS de tu proyecto (mantén estos paths como los tienes en tu repo)
from src.local_faiss.query import search_faiss
from src.local_rag.prompting import build_rag_prompt


# -----------------------------
# Normalización / utilidades
# -----------------------------
def _contains_any(text: str, terms: List[str]) -> bool:
    t = (text or "").lower()
    return any(term.lower() in t for term in terms)

def _hits_text_concat(hits: List[Dict[str, Any]], max_chars: int = 8000) -> str:
    parts = []
    total = 0
    for h in hits:
        rel = h.get("rel_path") or ""
        chunk = h.get("text") or ""
        blob = f"{rel}\n{chunk}".strip()

        if not blob:
            continue

        if total + len(blob) > max_chars:
            blob = blob[: max(0, max_chars - total)]
        parts.append(blob)
        total += len(blob)
        if total >= max_chars:
            break
    return "\n".join(parts)



def _norm(s: Optional[str]) -> str:
    """Normaliza para comparaciones (case-insensitive + strip)."""
    return (s or "").strip().casefold()


def _list_known_areas() -> List[str]:
    """
    Lista áreas (carpetas) disponibles.
    Se mira primero input_pdfs (fuente real) y luego output/chunks_store (derivado).
    """
    candidates: List[str] = []

    base_in = Path("input_pdfs")
    if base_in.exists():
        candidates.extend([p.name for p in base_in.iterdir() if p.is_dir()])

    base_out = Path("output") / "chunks_store"
    if base_out.exists():
        candidates.extend([p.name for p in base_out.iterdir() if p.is_dir()])

    # Deduplicar preservando orden
    seen = set()
    areas: List[str] = []
    for a in candidates:
        if a not in seen:
            seen.add(a)
            areas.append(a)
    return areas


def _resolve_area(area: Optional[str]) -> Optional[str]:
    """
    Resuelve un área de forma robusta:
      - None => None (búsqueda global)
      - match exacto => ok
      - match case-insensitive => devuelve nombre real
      - si no existe => None (y luego se sugiere al usuario)
    """
    if not area:
        return None

    area = area.strip()
    known = _list_known_areas()

    if area in known:
        return area

    area_n = _norm(area)
    for a in known:
        if _norm(a) == area_n:
            return a

    return None


def _suggest_areas(area: str, max_suggestions: int = 5) -> List[str]:
    """Sugiere áreas parecidas cuando hay typo."""
    import difflib
    known = _list_known_areas()
    return difflib.get_close_matches(area, known, n=max_suggestions, cutoff=0.4)

# -----------------------------
# ACL mapping (area -> allowed_groups)
# -----------------------------
def _load_acl_mapping_csv(path: str = "acl_mapping.csv") -> Dict[str, set]:
    """
    Carga acl_mapping.csv y retorna un dict:
      { "<area>": {"G_GENERAL", "G_SST", ...}, ... }

    Formato esperado (según tu archivo):
      rule_type,pattern,allowed_groups
      area,Portal del empleado,"G_GENERAL"
      area,Administración CieP3,"G_SST;G_DIRECCION"
      ...
    """
    mapping: Dict[str, set] = {}
    p = Path(path)
    if not p.exists():
        return mapping

    import csv
    with p.open("r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if (row.get("rule_type") or "").strip().lower() != "area":
                continue

            area = (row.get("pattern") or "").strip()
            if not area:
                continue

            raw = (row.get("allowed_groups") or "").strip().strip('"').strip("'")
            # soporta ; o , como separador
            groups = {g.strip() for g in raw.replace(",", ";").split(";") if g.strip()}
            mapping[area] = groups

    return mapping


def _allowed_groups_for_area(area: str, acl_map: Dict[str, set]) -> set:
    """Devuelve el set de grupos permitidos para un área (match robusto por casefold)."""
    if not area:
        return set()

    area_n = _norm(area)
    # match exacto
    if area in acl_map:
        return acl_map[area]

    # match case-insensitive
    for a, gs in acl_map.items():
        if _norm(a) == area_n:
            return gs

    return set()


import re
from typing import Optional, List, Tuple

def _tokenize(s: str) -> List[str]:
    """
    Extrae tokens alfanuméricos en minúscula.
    Ej: "Administración CieP3" -> ["administración", "ciep3"]
    """
    s = _norm(s)  # tu normalizador (casefold + strip)
    # Mantén letras/números; separa por cualquier cosa no alfanumérica
    toks = re.findall(r"[a-z0-9]+", s)
    return [t for t in toks if t]  # sin vacíos


def _build_area_aliases(area: str) -> List[str]:
    """
    Construye aliases útiles por área:
    - tokens de la carpeta (ej: "ciep3")
    - el nombre completo normalizado (para match directo)
    - tokens largos (>=4) para evitar matches muy genéricos
    """
    full = _norm(area)
    toks = _tokenize(area)

    aliases = set()
    aliases.add(full)

    # Añade tokens; filtra tokens muy cortos para reducir falsos positivos
    for t in toks:
        if len(t) >= 4:          # regla simple: 4+ caracteres
            aliases.add(t)

    # Heurística: si el área tiene token con dígitos (ciep3, prisma4), eso suele ser "clave"
    for t in toks:
        if any(ch.isdigit() for ch in t):
            aliases.add(t)

    return sorted(aliases, key=len, reverse=True)


def _infer_area_from_query(query: str, known_areas: List[str], debug: bool = False) -> Optional[str]:
    """
    Infiere el área/carpeta a partir de la query usando aliases/tokens.
    Estrategia:
      - Construye aliases por área (ej: "ciep3" para "Administración CieP3")
      - Si algún alias aparece en la query -> candidato
      - Scoring: prioridad al alias más largo encontrado + nº de aliases encontrados
      - Devuelve el mejor candidato
    """
    q = _norm(query)
    if not q:
        return None

    q_tokens = set(_tokenize(q))

    best: Optional[Tuple[int, int, str]] = None
    # best = (best_longest_alias_len, best_hits, best_area)

    for area in known_areas:
        aliases = _build_area_aliases(area)

        longest = 0
        hits = 0

        for a in aliases:
            # Match 1: alias completo como substring (para casos "Portal del empleado")
            if len(a) >= 6 and a in q:
                hits += 1
                longest = max(longest, len(a))
                continue

            # Match 2: alias-token exacto (para casos "ciep3", "prisma4")
            if a in q_tokens:
                hits += 1
                longest = max(longest, len(a))

        if hits > 0:
            cand = (longest, hits, area)
            if best is None or cand > best:
                best = cand

            if debug:
                print(f"[DEBUG] infer_area candidate: area={area!r} hits={hits} longest_alias_len={longest}")

    if not best:
        return None

    return best[2]



# -----------------------------
# Mensajes de respuesta (seguros)
# -----------------------------

def _invalid_area_message(area: str) -> str:
    """Mensaje cuando el área no existe (typo)."""
    suggestions = _suggest_areas(area)
    known = _list_known_areas()

    msg = (
        f"El área '{area}' no existe o no coincide con ninguna carpeta.\n\n"
        "Verifica el nombre exacto del área (debe coincidir con la carpeta dentro de input_pdfs/).\n"
    )

    if suggestions:
        msg += "\n¿Quisiste decir?:\n" + "\n".join([f"- {s}" for s in suggestions]) + "\n"

    if known:
        msg += "\nÁreas disponibles:\n" + "\n".join([f"- {k}" for k in known[:30]])
        if len(known) > 30:
            msg += "\n- ..."

    return msg


def _no_access_or_no_results_message(area: str, user_groups: List[str]) -> str:
    """
    Mensaje seguro para "0 hits" tras filtros ACL/área o por no hallar nada.
    (No revela si existen docs restringidos).
    """
    groups_txt = ", ".join(user_groups) if user_groups else "(sin grupos)"
    return (
        f"No encontré información accesible para tu perfil en {area} con los permisos actuales.\n\n"
        "Qué puedes hacer:\n"
        "1) Verifica que seleccionaste el área correcta.\n"
        "2) Si crees que deberías tener acceso, solicita permisos a tu responsable o Mesa de Ayuda.\n"
        "3) Si me das más contexto (módulo/pantalla/acción exacta), puedo intentar una búsqueda más precisa.\n\n"
        f"(Diagnóstico interno: grupos={groups_txt})"
    )


def _min_score_too_high_message(area: str, min_score: float) -> str:
    """Mensaje cuando había hits pero min_score filtró todo (umbral demasiado agresivo)."""
    return (
        f"No encontré resultados suficientemente relevantes en {area} con el umbral actual (min_score={min_score}).\n\n"
        "Sugerencias:\n"
        "- Prueba bajar min_score (por ejemplo 0.35–0.50) o aumentar topk.\n"
        "- Reformula la consulta con términos más específicos (pantalla/botón/módulo).\n"
    )


# -----------------------------
# Post-procesamiento de respuesta
# -----------------------------

def _renumber_numbered_lists(text: str) -> str:
    """
    Corrige saltos en listas numeradas (1,2,3,6...) renumerando por bloques.
    Conservador: solo toca líneas que comienzan con 'N.' o 'N)'.
    """
    lines = text.splitlines()
    pat = re.compile(r"^\s*(\d+)([.)])\s+(.*)$")

    out: List[str] = []
    i = 0
    while i < len(lines):
        m = pat.match(lines[i] or "")
        if not m:
            out.append(lines[i])
            i += 1
            continue

        # Bloque numerado
        block: List[str] = []
        while i < len(lines):
            mm = pat.match(lines[i] or "")
            if not mm:
                break
            block.append(lines[i])
            i += 1

        # Renumerar el bloque completo
        for idx, raw in enumerate(block, start=1):
            mm = pat.match(raw)
            if not mm:
                out.append(raw)
                continue
            sep = mm.group(2)
            body = mm.group(3)
            out.append(f"{idx}{sep} {body}")

    return "\n".join(out)


def _strip_llm_references(answer: str) -> str:
    """
    Elimina cualquier sección de referencias inventada por el LLM.
    Corta desde el primer encabezado típico.
    """
    markers = [
        "\n### Referencias",
        "\n## Referencias",
        "\nReferencias:",
        "\nREFERENCIAS",
    ]
    cut = None
    for m in markers:
        idx = answer.find(m)
        if idx != -1:
            cut = idx if cut is None else min(cut, idx)
    return answer[:cut].rstrip() if cut is not None else answer.rstrip()


def _build_references_from_hits(hits: List[Dict[str, Any]], max_refs: int = 8) -> str:
    """
    Construye referencias deterministas desde los hits reales.
    - Deduplica por (rel_path, page)
    - Limita a max_refs
    Nota: la página aquí es la página del PDF (la del visor), no la numeración impresa.
    """
    refs = []
    seen = set()

    for h in hits:
        rel = h.get("rel_path") or h.get("source_path") or "N/A"
        page = h.get("page")
        key = (rel, page)
        if key in seen:
            continue
        seen.add(key)
        refs.append((rel, page))
        if len(refs) >= max_refs:
            break

    lines = ["\n### Referencias"]
    for i, (rel, page) in enumerate(refs, start=1):
        lines.append(f"{i}. (Fuente: {rel}, pág. PDF {page})")
    return "\n".join(lines)


# -----------------------------
# Reducción de ruido por documento (top-docs)
# -----------------------------

def _rank_docs_by_best_hit(hits: List[Dict[str, Any]]) -> List[str]:
    """
    Rankea documentos por su mejor score (máximo score por doc).
    Asume 'score' más alto = mejor (como en tus logs 0.63 > 0.41).
    Devuelve lista de rel_path ordenada desc.
    """
    best_by_doc: Dict[str, float] = {}
    for h in hits:
        rel = h.get("rel_path") or "N/A"
        s = h.get("score")
        if s is None:
            continue
        s = float(s)
        if (rel not in best_by_doc) or (s > best_by_doc[rel]):
            best_by_doc[rel] = s

    return [k for k, _ in sorted(best_by_doc.items(), key=lambda kv: kv[1], reverse=True)]


def _filter_hits_to_top_docs(hits: List[Dict[str, Any]], top_docs: int = 1) -> List[Dict[str, Any]]:
    """
    Mantiene solo hits pertenecientes a los top_docs documentos (por mejor score).
    Útil cuando NO se pasa --area (búsqueda global) para evitar que se cuelen documentos ruidosos.
    """
    if not hits or top_docs <= 0:
        return hits

    ranked_docs = _rank_docs_by_best_hit(hits)
    keep = set(ranked_docs[:top_docs])
    return [h for h in hits if (h.get("rel_path") or "N/A") in keep]



# -----------------------------
# CLI
# -----------------------------

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="RAG local (FAISS) con filtro ACL + filtro opcional por área."
    )
    parser.add_argument("-q", "--query", required=True, help="Pregunta del usuario.")
    parser.add_argument(
        "--groups",
        required=True,
        help="Grupos del usuario. Ej: G_GENERAL o 'G_A;G_B'",
    )
    parser.add_argument(
        "--area",
        default=None,
        help="Área/carpeta (debe coincidir con input_pdfs/<AREA>). Si se omite, búsqueda global.",
    )
    parser.add_argument("--topk", type=int, default=8, help="Top-K de hits a recuperar.")
    parser.add_argument(
        "--min-score",
        type=float,
        default=None,
        help="Filtra hits con score < min_score. (Score más alto = mejor).",
    )
    parser.add_argument(
        "--top-docs",
        type=int,
        default=1,
        help="Mantener solo los N documentos más relevantes antes del prompt (reduce ruido).",
    )
    parser.add_argument("--no-llm", action="store_true", help="Solo retrieval (sin LLM).")
    parser.add_argument("--debug", action="store_true", help="Imprime diagnóstico.")
    return parser.parse_args()


def main() -> None:
    load_dotenv()
    args = parse_args()

    # 1) Parse de grupos
    raw_groups = args.groups
    user_groups = [g.strip() for g in raw_groups.replace(",", ";").split(";") if g.strip()]

    # 2) Resolver área (si se pasó explícitamente)
    resolved_area = _resolve_area(args.area)

    # Cargar ACL map (area -> allowed_groups)
    acl_map = _load_acl_mapping_csv("acl_mapping.csv")

    # 2.A) Si se pasó --area pero es inválida => mensaje de typo (ya lo tenías)
    if args.area and not resolved_area:
        print("\n================ RESPUESTA ================\n")
        print(_invalid_area_message(args.area))
        if args.debug:
            print("\n[DEBUG] Área inválida: no coincide con carpetas en input_pdfs/ u output/chunks_store/\n")
        return

    # 2.B) Si NO se pasó --area, intentar inferir área desde la query (AREA INTENT LOCK)
    if not resolved_area:
        known_areas = _list_known_areas()
        inferred = _infer_area_from_query(args.query, known_areas, debug=args.debug)


        if inferred:
            resolved_area = inferred  # 🔒 bloquea búsqueda a esa área
            if args.debug:
                print(f"[DEBUG] Área inferida desde query: {resolved_area!r}")

    # 2.C) Gate ACL: si hay área (explícita o inferida) y el usuario no tiene grupo permitido,
    # responder inmediatamente SIN fallback a búsqueda global.
    if resolved_area:
        allowed = _allowed_groups_for_area(resolved_area, acl_map)

        # Si el área existe pero no hay regla en acl_mapping.csv,
        # decide política: por defecto NO bloqueamos (fallback al filtro ACL de chunks),
        # pero si quieres máxima seguridad, cambia a 'return no_access...'
        if allowed:
            if not (set(user_groups) & allowed):
                print("\n================ RESPUESTA ================\n")
                print(_no_access_or_no_results_message(resolved_area, user_groups))
                if args.debug:
                    print(f"\n[DEBUG] ACL gate: user_groups={user_groups} no intersecta allowed={sorted(list(allowed))}\n")
                return
        

    # Debug de argumentos
    if args.debug:
        print(f"[DEBUG] args.query      = {args.query}")
        print(f"[DEBUG] user_groups     = {user_groups}")
        print(f"[DEBUG] args.area(raw)  = {args.area!r}")
        print(f"[DEBUG] args.area(real) = {resolved_area!r}")
        print(f"[DEBUG] topk           = {args.topk}")
        print(f"[DEBUG] min_score       = {args.min_score}")
        print(f"[DEBUG] top_docs        = {args.top_docs}")
        print(f"[DEBUG] no_llm         = {args.no_llm}")

    # 3) Search en FAISS con filtro ACL + (opcional) filtro por área
    hits = search_faiss(
        args.query,
        user_groups=user_groups,
        top_k=args.topk,
        area_filter=resolved_area,  # None => búsqueda global
        debug=False,
    )

    # Guardar conteo antes de min_score (para diagnosticar “umbral demasiado alto”)
    hits_before_min_score = len(hits)

    # 4) Filtrar por min_score (primero min_score, luego top_docs: orden correcto)
    if args.min_score is not None:
        hits = [
            h for h in hits
            if (h.get("score") is not None and float(h["score"]) >= args.min_score)
        ]
        if args.debug:
            print(f"[DEBUG] min_score={args.min_score} => {hits_before_min_score} -> {len(hits)} hits")

    # 5) Si tras min_score no quedan hits, responder con causa adecuada
    if not hits:
        print("\n================ RESPUESTA ================\n")

        if hits_before_min_score > 0 and args.min_score is not None:
            # Había hits pero el umbral filtró todo
            print(_min_score_too_high_message(resolved_area or "todas las áreas", args.min_score))
            return

        # Sin hits desde el principio (o tras ACL/área)
        print(_no_access_or_no_results_message(resolved_area or "todas las áreas", user_groups))
        if args.debug:
            print("\n[DEBUG] No se encontraron chunks tras filtro ACL/área o no hay coincidencias relevantes.\n")
        return

    # 6) Reducir ruido por documento: quedarnos con los top-docs (después de min_score)
    hits_before_top_docs = len(hits)
    hits = _filter_hits_to_top_docs(hits, top_docs=args.top_docs)

    if args.debug:
        print(f"[DEBUG] top_docs={args.top_docs} => {hits_before_top_docs} -> {len(hits)} hits")
        print("\n[DEBUG] Hits (después de min_score + top_docs):")
        for i, h in enumerate(hits[:args.topk], start=1):
            print(f"  [{i}] score={h.get('score')} | page={h.get('page')} | rel_path={h.get('rel_path')}")

    # _______________
    # ------------------------------------------------------------
    # GATE de términos clave (evita respuestas "parecidas" sin evidencia)
    # ------------------------------------------------------------
    query_terms_strong = ["etp", "loadp3", "hoja de carga", "actualización etp", "sitplantimport", "etps"]
    # términos que deben existir en evidencia cuando la pregunta los menciona
    strong_in_query = _contains_any(args.query, query_terms_strong)

    hits_text = _hits_text_concat(hits)
    strong_in_hits = _contains_any(hits_text, query_terms_strong)

    if strong_in_query and not strong_in_hits:
        # Si la pregunta pide algo de ETP/LoadP3 pero la evidencia accesible no lo contiene,
        # NO respondemos con documentos alternativos.
        print("\n================ RESPUESTA ================\n")
        print(
            "No encontré evidencia accesible sobre **ETP/LoadP3** en los documentos disponibles con tus permisos actuales.\n\n"
            "Qué puedes hacer:\n"
            "1) Verifica si tu consulta corresponde a ETP (LoadP3) o a otro módulo.\n"
            "2) Si debería estar en tu perfil, solicita acceso al área/documentación de ETP.\n"
            "3) Si me indicas el nombre exacto del sistema/pantalla o adjuntas el procedimiento, puedo afinar la búsqueda.\n"
        )
        if args.debug:
            print("[DEBUG] GATE activado: query menciona ETP/LoadP3, pero hits no contienen esos términos.")
            print(f"[DEBUG] top doc(s): {[h.get('rel_path') for h in hits[:3]]}")
        return


    # 7) Modo no-llm: imprimir hits y salir (diagnóstico puro)
    if args.no_llm:
        print(f"\n[RESULTS] {len(hits)} hits\n")
        for i, h in enumerate(hits, start=1):
            print(f"[{i}] score={h.get('score')} | page={h.get('page')} | rel_path={h.get('rel_path')}")
        return

    # 8) Construir prompt RAG con CONTEXTO
    prompt = build_rag_prompt(question=args.query, chunks=hits, max_chunks=args.topk)

    if args.debug:
        print("\n[DEBUG] Prompt preview (primeros 2500 chars):\n")
        print(prompt[:2500])
        print("\n[DEBUG] --- end prompt preview ---\n")

    # 9) Llamada al LLM
    client = OpenAI()

    resp = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[
            {
                "role": "system",
                "content": "Eres un asistente corporativo para manuales y procedimientos. Responde en español, claro y accionable.",
            },
            {"role": "user", "content": prompt},
        ],
        temperature=0.2,
    )

    answer = resp.choices[0].message.content or ""
    answer = _renumber_numbered_lists(answer)

    # 10) Referencias deterministas:
    # - quitamos cualquier bloque de referencias que invente el modelo
    # - añadimos referencias reales desde hits
    answer_clean = _strip_llm_references(answer)
    answer_final = answer_clean + "\n" + _build_references_from_hits(hits, max_refs=8)

    print("\n================ RESPUESTA ================\n")
    print(answer_final)

# ============================================================
# API (para Web): run_rag_structured()
# - Reutiliza EXACTAMENTE el flujo del CLI, pero devuelve JSON.
# - NO usa argparse, NO imprime.
# ============================================================

from typing import Any, Dict, List, Optional


def _call_llm_from_prompt(prompt: str) -> str:
    """
    MISMA llamada al LLM que tienes en main().
    """
    client = OpenAI()
    resp = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[
            {
                "role": "system",
                "content": "Eres un asistente corporativo para manuales y procedimientos. Responde en español, claro y accionable.",
            },
            {"role": "user", "content": prompt},
        ],
        temperature=0.2,
    )
    return resp.choices[0].message.content or ""


def _build_reference_objects(hits: List[Dict[str, Any]], max_refs: int = 8) -> List[Dict[str, Any]]:
    """
    Referencias deterministas para frontend:
      [{source, rel_path, page, area, score}, ...]
    Dedup por (rel_path, page)
    """
    refs: List[Dict[str, Any]] = []
    seen = set()

    for h in hits:
        rel = h.get("rel_path") or h.get("source_path") or "N/A"
        page = h.get("page") or 1
        key = (rel, page)
        if key in seen:
            continue
        seen.add(key)

        refs.append(
            {
                "source": rel,  # para mostrarlo como "Fuente"
                "rel_path": rel,
                "page": int(page),
                "area": h.get("area") or "",
                "score": float(h.get("score") or 0.0),
            }
        )

        if len(refs) >= max_refs:
            break

    return refs


def run_rag_structured(
    query: str,
    user_groups: list[str],
    area: str | None,
    topk: int,
    min_score: float | None,
    top_docs: int,
    debug: bool = False,
) -> dict:
    """
    Devuelve:
      {
        "answer": str,
        "references": [ {source, rel_path, page, area, score}, ... ]
      }
    """

    load_dotenv()

    # ----------------------------
    # 0) Validaciones mínimas
    # ----------------------------
    query = (query or "").strip()
    if not query:
        return {"answer": "Falta la pregunta (query).", "references": []}

    if not user_groups:
        return {"answer": "Falta el grupo (user_groups).", "references": []}

    # Normaliza area: "" -> None
    if isinstance(area, str) and not area.strip():
        area = None

    # ----------------------------
    # 1) Resolver área (si viene explícita)
    # ----------------------------
    resolved_area = _resolve_area(area)

    # Cargar ACL map (area -> allowed_groups)
    acl_map = _load_acl_mapping_csv("acl_mapping.csv")

    # Si se pasó un área explícita pero es inválida => mensaje typo (igual que CLI)
    if area and not resolved_area:
        return {"answer": _invalid_area_message(area), "references": []}

    # ----------------------------
    # 2) Inferir área desde query si no se pasó (AREA INTENT LOCK)
    # ----------------------------
    if not resolved_area:
        known_areas = _list_known_areas()
        inferred = _infer_area_from_query(query, known_areas, debug=debug)
        if inferred:
            resolved_area = inferred

    # ----------------------------
    # 3) Gate ACL por área (si hay área explícita o inferida)
    #    (igual que main(): sin fallback global)
    # ----------------------------
    if resolved_area:
        allowed = _allowed_groups_for_area(resolved_area, acl_map)
        if allowed:
            if not (set(user_groups) & allowed):
                return {"answer": _no_access_or_no_results_message(resolved_area, user_groups), "references": []}

    # ----------------------------
    # 4) Search en FAISS usando la MISMA firma que en tu main()
    #    (ojo: tu main() llama search_faiss(args.query, user_groups=..., top_k=..., area_filter=...)
    # ----------------------------
    hits = search_faiss(
        query,
        user_groups=user_groups,
        top_k=topk,
        area_filter=resolved_area,  # None => global
        debug=False,
    )

    hits_before_min_score = len(hits)

    # ----------------------------
    # 5) Filtrar por min_score (igual que CLI)
    # ----------------------------
    if min_score is not None:
        hits = [
            h for h in hits
            if (h.get("score") is not None and float(h["score"]) >= float(min_score))
        ]

    # Si no quedan hits, distinguir causas (igual que CLI)
    if not hits:
        if hits_before_min_score > 0 and min_score is not None:
            return {"answer": _min_score_too_high_message(resolved_area or "todas las áreas", float(min_score)), "references": []}

        return {"answer": _no_access_or_no_results_message(resolved_area or "todas las áreas", user_groups), "references": []}

    # ----------------------------
    # 6) Reducir ruido por documento (top_docs) después de min_score
    # ----------------------------
    hits = _filter_hits_to_top_docs(hits, top_docs=top_docs)

    # ----------------------------
    # 7) Gate de términos clave (tu lógica actual ETP/LoadP3)
    # ----------------------------
    query_terms_strong = ["etp", "loadp3", "hoja de carga", "actualización etp", "sitplantimport", "etps"]
    strong_in_query = _contains_any(query, query_terms_strong)

    hits_text = _hits_text_concat(hits)
    strong_in_hits = _contains_any(hits_text, query_terms_strong)

    if strong_in_query and not strong_in_hits:
        answer = (
            "No encontré evidencia accesible sobre **ETP/LoadP3** en los documentos disponibles con tus permisos actuales.\n\n"
            "Qué puedes hacer:\n"
            "1) Verifica si tu consulta corresponde a ETP (LoadP3) o a otro módulo.\n"
            "2) Si debería estar en tu perfil, solicita acceso al área/documentación de ETP.\n"
            "3) Si me indicas el nombre exacto del sistema/pantalla o adjuntas el procedimiento, puedo afinar la búsqueda.\n"
        )
        return {"answer": answer, "references": []}

    # ----------------------------
    # 8) Prompt RAG (MISMO builder que en CLI)
    # OJO: en tu main() usas build_rag_prompt(question=..., chunks=..., max_chunks=...)
    # ----------------------------
    prompt = build_rag_prompt(question=query, chunks=hits, max_chunks=topk)

    # ----------------------------
    # 9) LLM (MISMA llamada que en CLI)
    # ----------------------------
    answer = _call_llm_from_prompt(prompt)

    # Post-procesado igual que CLI
    answer = _renumber_numbered_lists(answer)
    answer_clean = _strip_llm_references(answer)

    # ----------------------------
    # 10) Referencias para FRONTEND (lista de objetos, no texto)
    # ----------------------------
    references = _build_reference_objects(hits, max_refs=8)

    return {"answer": answer_clean, "references": references}



if __name__ == "__main__":
    main()
