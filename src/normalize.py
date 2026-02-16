import re

def normalize_text(text: str) -> str:
    """
    Limpieza básica:
    - Normaliza saltos de línea
    - Elimina espacios múltiples
    - Recorta
    """
    if not text:
        return ""

    # Unifica saltos de línea
    text = text.replace("\r\n", "\n").replace("\r", "\n")

    # Quita líneas demasiado “rotas”: junta guiones finales (palabra-\ncontinuación)
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)

    # Colapsa espacios y tabs
    text = re.sub(r"[ \t]+", " ", text)

    # Colapsa múltiples líneas vacías
    text = re.sub(r"\n{3,}", "\n\n", text)

    return text.strip()
