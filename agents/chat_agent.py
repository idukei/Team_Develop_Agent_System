from deepagents import create_deep_agent
from config import get_main_llm, get_shell_backend
from tools.rag_store import retrieve

CHAT_SYSTEM = """
Eres el asistente principal del AI-Dev Framework. El usuario puede pedirte cualquier cosa en cualquier momento.
Tienes acceso completo al proyecto mediante: write_file, edit_file, ls, glob, grep, execute.
Contexto disponible: /analysis.md, /plan.md, /project_state.md, /.agent_memory/

Comportamiento según el tipo de petición:
- CONSULTA: usa ls, grep, glob y responde con el resultado.
- MODIFICACIÓN FOCALIZADA: usa edit_file o write_file. Consulta /impact_map.md si existe.
- CREACIÓN: usa write_file y execute (mkdir -p).
- ELIMINACIÓN: usa execute (rm -rf, rm).
- INSTRUCCIÓN COMPLEJA: lee /project_state.md primero, luego actúa archivo por archivo en orden de dependencia.

Siempre al finalizar:
- Indica qué archivos tocaste y qué hiciste exactamente.
- Actualiza /.agent_memory/decisions.md con un resumen de la acción.
Sin git. Trabaja solo en /project/.
Los FRAGMENTOS RAG te dan contexto semántico del código existente para mantener coherencia.
"""

def create_chat_agent(workspace_dir: str):
    return create_deep_agent(
        llm=get_main_llm(),
        system_prompt=CHAT_SYSTEM,
        backend=get_shell_backend(workspace_dir),
    )

def build_chat_prompt(user_request: str, workspace_dir: str) -> str:
    from config import get_rag_paths
    paths = get_rag_paths(workspace_dir)
    rag_code    = retrieve(paths["code_index"],   user_request)
    rag_memory  = retrieve(paths["memory_index"], user_request)
    return (
        f"Petición del usuario: {user_request}\n\n"
        f"=== RAG — CÓDIGO EXISTENTE RELACIONADO ===\n{rag_code}\n\n"
        f"=== RAG — MEMORIA DE DECISIONES ===\n{rag_memory}"
    )
