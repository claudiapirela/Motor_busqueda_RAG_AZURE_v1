# ETL GraphRAG MVP

Sistema integral de **ETL + RAG (Retrieval Augmented Generation)** para procesar documentos PDF y responder preguntas con contexto, incluyendo filtrado de acceso (ACL).

## 🎯 Features

- ✅ **ETL automático**: Extrae PDFs → Chunking → Embeddings (OpenAI)
- ✅ **RAG híbrido**: Azure AI Search o FAISS local
- ✅ **Seguridad ACL**: Control de acceso por grupos de usuarios
- ✅ **API REST**: Flask para consultas y visor de PDFs
- ✅ **Frontend**: Web UI interactivo
- ✅ **Incremental**: Solo re-procesa PDFs que cambiaron (SHA256)

## 📁 Estructura del Proyecto

```
etl_graphrag_mvp/
├── src/
│   ├── pipeline.py              # ETL principal
│   ├── config.py                # Configuración
│   ├── pdf_extract.py           # Extracción de PDFs
│   ├── chunking.py              # División en chunks
│   ├── embeddings.py            # Generación de embeddings
│   ├── acl.py                   # Sistema de control de acceso
│   ├── normalize.py             # Normalización de texto
│   ├── utils.py                 # Utilidades
│   ├── azure_search/            # Scripts para Azure AI Search
│   │   ├── 01_prepare_payload.py
│   │   ├── 02_create_index.py
│   │   ├── 03_upload_documents.py
│   │   ├── 04_query.py
│   │   └── _05_rag_answer.py
│   ├── local_faiss/             # Scripts para FAISS local
│   │   ├── build_index.py
│   │   └── query.py
│   └── local_rag/               # API y RAG local
│       ├── api_server.py
│       ├── rag_query.py
│       └── prompting.py
├── web_frontend_v1/             # Frontend web
│   ├── index.html
│   └── src/
│       ├── main.js
│       ├── state.js
│       ├── styles.css
│       └── modules/
├── input_pdfs/                  # PDFs a procesar
├── output/                      # Salida del ETL
├── acl_mapping.csv              # Configuración de ACL
├── .env.example                 # Variables de entorno (template)
└── run_backend.ps1 / run_frontend.ps1
```

## 🚀 Instalación

### Requisitos
- Python 3.9+
- OpenAI API Key
- Opcional: Azure AI Search para producción

### Pasos

1. **Clonar repositorio**
```bash
git clone https://github.com/TU_USUARIO/etl_graphrag_mvp.git
cd etl_graphrag_mvp
```

2. **Crear ambiente virtual**
```bash
python -m venv .venv
.venv\Scripts\Activate.ps1  # Windows
source .venv/bin/activate   # macOS/Linux
```

3. **Instalar dependencias** (crear requirements.txt si no existe)
```bash
pip install openai flask flask-cors pandas pymupdf tiktoken faiss-cpu python-dotenv requests tqdm
```

4. **Configurar variables de entorno**
```bash
cp .env.example .env
# Editar .env con tus credenciales
```

5. **Ejecutar ETL**
```bash
python src/pipeline.py
```

6. **Iniciar API**
```bash
python -m src.local_rag.api_server
# Abierto en http://127.0.0.1:5000
```

## 🔧 Flujos Principales

### ETL (pipeline.py)
```bash
python src/pipeline.py
# Produce: output/embeddings.parquet, output/chunks_store/, output/manifest.json
```

### Para Azure AI Search
```bash
cd src/azure_search
python 01_prepare_payload.py    # Genera JSONL
python 02_create_index.py       # Crea índice
python 03_upload_documents.py   # Sube documentos
python _05_rag_answer.py "tu pregunta" "G_GENERAL" "área"
```

### Para FAISS Local
```bash
python src/local_faiss/build_index.py  # Construye índice
python -m src.local_rag.api_server     # Inicia API con FAISS
```

## 🔐 Seguridad y ACL

Las reglas de control de acceso se definen en `acl_mapping.csv`:

```csv
rule_type,pattern,allowed_groups
area,Portal del empleado,G_GENERAL
area,Administración CieP3,G_SST;G_DIRECCION
```

- Los usuarios solo ven documentos si pertenecen a los `allowed_groups`
- Cambios en ACL requieren re-procesamiento del ETL

## 📊 Variables de Entorno (.env)

```env
OPENAI_API_KEY=sk-...                          # REQUERIDO
OPENAI_EMBEDDING_MODEL=text-embedding-3-small
OPENAI_CHAT_MODEL=gpt-4o-mini

# Para Azure (opcional)
AZURE_SEARCH_ENDPOINT=https://...
AZURE_SEARCH_INDEX=idx-rag-fase1
AZURE_SEARCH_ADMIN_KEY=...
```

Ver `.env.example` para la lista completa.

## 🧠 Arquitectura RAG

1. **Retrieval**: Vector search (Azure o FAISS) + filtro ACL
2. **Augmentation**: Construcción de prompt con contexto
3. **Generation**: OpenAI Chat Completions con instrucciones específicas

Las respuestas se generan en formato de **listas/viñetas (no párrafos)** para mejor legibilidad.

## 📝 API Endpoints

### POST /api/rag
Consulta RAG con contexto y seguridad ACL.

```json
{
  "query": "¿Cómo solicito EPIs?",
  "user_groups": ["G_GENERAL", "G_SST"],
  "area": "Administración CieP3",
  "topk": 12,
  "min_score": 0.4,
  "top_docs": 5
}
```

Respuesta:
```json
{
  "answer": "Respuesta en formato de pasos/viñetas...",
  "references": [
    {
      "source": "Administración CieP3/2024/doc.pdf",
      "page": 3,
      "score": 0.87
    }
  ]
}
```

### GET /api/pdf
Sirve PDFs desde input_pdfs (con validación de path).

```
GET /api/pdf?path=Administración%20CieP3/2024/doc.pdf
```

## 🔄 Flujo Incremental

El sistema **no re-procesa PDFs que no cambiaron**:
- Calcula SHA256 de cada PDF
- Compara con manifest.json
- Solo procesa si el hash cambió

## 🐛 Conocidos y Mejoras Futuras

- [ ] Crear `requirements.txt` con versiones pinned
- [ ] Agregar autenticación API (tokens)
- [ ] Rate limiting en endpoints
- [ ] Logging estructurado
- [ ] Unit tests
- [ ] Docker containerization
- [ ] Manejo de PDFs escaneados (OCR)

## 👥 Contribución

1. Fork del proyecto
2. Crear rama feature (`git checkout -b feature/AmazingFeature`)
3. Commit cambios (`git commit -m 'Add AmazingFeature'`)
4. Push a la rama (`git push origin feature/AmazingFeature`)
5. Abrir Pull Request

## ⚠️ Notas de Seguridad

**NUNCA** commitear:
- `.env` con credenciales reales
- API keys o secrets
- Datos sensibles de usuarios

Usar `.env.example` como template y añadir `.env` a `.gitignore`.

## 📄 Licencia

[Especificar licencia: MIT, Apache 2.0, etc.]

## 📧 Contacto

[Tu email o enlaces de contacto]
