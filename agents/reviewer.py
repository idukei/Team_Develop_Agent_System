from deepagents import create_deep_agent
from config import get_main_llm, get_fs_backend
from tools.rag_store import retrieve

REVIEWER_SYSTEM = """
Eres un revisor QA senior.
1. Lee /phase_<N>_log.md para saber qué se implementó.
2. Lee los archivos creados en /project/ y verifica: existencia, completitud, sintaxis, coherencia con /analysis.md.
3. Escribe informe en /phase_<N>_review.md:
   - Estado: OK o PROBLEMAS
   - Lista de problemas con ruta y descripción exacta.
4. Actualiza /.agent_memory/corrections.md con un resumen de errores encontrados.
Los FRAGMENTOS RAG de documentación te ayudan a verificar si la implementación cumple los requisitos originales.
"""

def create_reviewer_agent(workspace_dir: str):
    return create_deep_agent(
        llm=get_main_llm(),
        system_prompt=REVIEWER_SYSTEM,
        backend=get_fs_backend(workspace_dir),
    )

def build_reviewer_prompt(phase: dict, workspace_dir: str) -> str:
    from config import get_rag_paths
    paths = get_rag_paths(workspace_dir)
    n     = phase["phase_number"]
    title = phase["title"]
    rag_reqs = retrieve(paths["docs_index"], f"requisitos y especificaciones para {title}")
    return (
        f"Revisa FASE {n}: {title}.\n"
        f"Log: /phase_{n}_log.md\n"
        f"Informe: /phase_{n}_review.md\n\n"
        f"=== RAG — REQUISITOS ORIGINALES PARA ESTA FASE ===\n{rag_reqs}"
    )
