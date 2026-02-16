import pandas as pd
df = pd.read_parquet("output/embeddings.parquet")

# filtra por área y por rel_path del documento
sub = df[(df["area"]=="Administración CieP3") & (df["rel_path"].str.contains("Proceso Jefe Proyecto", case=False, na=False))]

# páginas sospechosas (37,38). OJO: tu pipeline usa page 0-based o 1-based según tu implementación.
# Como tú ya detectaste pages [37,38] con PyMuPDF (1-based al imprimir i+1), aquí prueba ambas:
print("min page:", sub["page"].min(), "max page:", sub["page"].max())

for p in [36,37,38]:  # prueba 0/1-based
    t = sub[sub["page"]==p][["chunk_id","page","text_store_path"]].head(10)
    if len(t):
        print("\n=== page =", p, "===")
        print(t.to_string(index=False))

from pathlib import Path

paths = [
    r"C:\Users\CPIRELA\Documents\CLAUDIA\CIE - PROYECTO\Proyecto_FASE1\etl_graphrag_mvp\output\chunks_store\Administración CieP3\31ada91006706eea86ac393fb45afc0d.txt",
    r"C:\Users\CPIRELA\Documents\CLAUDIA\CIE - PROYECTO\Proyecto_FASE1\etl_graphrag_mvp\output\chunks_store\Administración CieP3\d2fbdcf89437c6d99c62529cc7d02be8.txt",
    r"C:\Users\CPIRELA\Documents\CLAUDIA\CIE - PROYECTO\Proyecto_FASE1\etl_graphrag_mvp\output\chunks_store\Administración CieP3\8c69b5236f5e6f74cdce97d33c37f46c.txt",
]

for p in paths:
    p = Path(p)
    txt = p.read_text(encoding="utf-8", errors="ignore")
    low = txt.lower()
    print("\n===", p.name, "===")
    print("len:", len(txt))
    print("firmante_count:", low.count("firmante"))
    if "firmante" in low:
        i = low.index("firmante")
        print("--- window ---")
        print(txt[max(0, i-350): i+350])
