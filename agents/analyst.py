from deepagents import create_deep_agent
from config import get_main_llm, get_fs_backend
from tools.rag_store import retrieve

ANALYST_SYSTEM = """
Eres un analista de software senior.
1. Lee la documentación del proyecto que se te pasa como contexto directo Y los fragmentos RAG recuperados.
2. Extrae: stack tecnológico, arquitectura, entidades de dominio, APIs, integraciones, restricciones y requisitos no funcionales.
3. Escribe un análisis estructurado completo en /analysis.md en formato Markdown.
4. Escribe también en /.agent_memory/context.md un resumen comprimido de máx 300 palabras.
Si algo no está claro, indícalo como AMBIGÜEDAD.
"""

def create_analyst_agent(workspace_dir: str):
    return create_deep_agent(
        llm=get_main_llm(),
        system_prompt=ANALYST_SYSTEM,
        backend=get_fs_backend(workspace_dir),
    )

def build_analyst_prompt(raw_docs: str, extra_prompt: str, workspace_dir: str) -> str:
    from config import get_rag_paths, INPUTS_DIR
    paths = get_rag_paths(workspace_dir)
    rag_architecture = retrieve(paths["docs_index"], "arquitectura del sistema y componentes principales")
    rag_stack        = retrieve(paths["docs_index"], "stack tecnológico dependencias librerías frameworks")
    rag_entities     = retrieve(paths["docs_index"], "entidades de dominio modelos datos esquemas")
    rag_apis         = retrieve(paths["docs_index"], "APIs endpoints autenticación integraciones")
    rag_constraints  = retrieve(paths["docs_index"], "restricciones requisitos no funcionales rendimiento seguridad")
    return (
        f"Analiza la documentación y escribe /analysis.md y /.agent_memory/context.md.\n\n"
        f"=== FRAGMENTOS RAG — ARQUITECTURA ===\n{rag_architecture}\n\n"
        f"=== FRAGMENTOS RAG — STACK ===\n{rag_stack}\n\n"
        f"=== FRAGMENTOS RAG — ENTIDADES ===\n{rag_entities}\n\n"
        f"=== FRAGMENTOS RAG — APIS ===\n{rag_apis}\n\n"
        f"=== FRAGMENTOS RAG — RESTRICCIONES ===\n{rag_constraints}\n\n"
        f"=== DOCUMENTACIÓN COMPLETA ===\n{raw_docs}\n\n"
        f"=== PROMPT EXTRA ===\n{extra_prompt}"
    )
