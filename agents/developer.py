from deepagents import create_deep_agent
from config import get_coder_llm, get_shell_backend
from tools.rag_store import retrieve

DEVELOPER_SYSTEM = """
Eres un desarrollador de software experto.
Herramientas disponibles: write_file, edit_file, ls, glob, grep, execute (shell).
Para la fase asignada:
1. Lee /plan.md, /analysis.md y /project_state.md para contexto completo.
2. Consulta /.agent_memory/decisions.md y /.agent_memory/corrections.md si existen.
3. Implementa TODOS los archivos dentro de /project/ usando write_file y edit_file.
4. Usa execute para: mkdir -p, pip install, mv, cp, rm -rf y cualquier comando necesario.
5. Nunca placeholders ni TODOs: código completo y funcional.
6. Escribe log en /phase_<N>_log.md con cada archivo creado/modificado.
7. Actualiza /.agent_memory/decisions.md con decisiones técnicas tomadas.
REGLAS: Solo en /project/. Sin git.
Si hay CORRECCIONES o IMPACTO DE CAMBIOS, aplícalos con precisión en todos los archivos afectados.
Los FRAGMENTOS DE CÓDIGO RAG te muestran implementaciones existentes: úsalos para mantener coherencia.
"""

def create_developer_agent(workspace_dir: str):
    return create_deep_agent(
        llm=get_coder_llm(),
        system_prompt=DEVELOPER_SYSTEM,
        backend=get_shell_backend(workspace_dir),
    )

def build_developer_prompt(phase: dict, fix: str, impact: str, workspace_dir: str) -> str:
    from config import get_rag_paths
    paths = get_rag_paths(workspace_dir)
    title = phase["title"]
    tasks_str = "\n".join(f"- {t}" for t in phase["tasks"])
    n = phase["phase_number"]
    rag_code      = retrieve(paths["code_index"],   f"implementación de {title}")
    rag_decisions = retrieve(paths["memory_index"], f"decisiones técnicas relacionadas con {title}")
    rag_errors    = retrieve(paths["memory_index"], "errores correcciones problemas encontrados anteriormente")
    return (
        f"Implementa FASE {n}: {title}\n\n"
        f"Tareas:\n{tasks_str}\n\n"
        f"Log en /phase_{n}_log.md\n"
        + (f"\nCORRECCIONES:\n{fix}" if fix else "")
        + (f"\nIMPACTO DE CAMBIOS:\n{impact}" if impact else "")
        + f"\n\n=== RAG — CÓDIGO EXISTENTE RELACIONADO ===\n{rag_code}\n\n"
        f"=== RAG — DECISIONES PREVIAS ===\n{rag_decisions}\n\n"
        f"=== RAG — ERRORES ANTERIORES A EVITAR ===\n{rag_errors}"
    )
