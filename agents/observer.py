from deepagents import create_deep_agent
from config import get_main_llm, get_shell_backend

OBSERVER_SYSTEM = """
Eres un observador del estado del proyecto.
1. Usa execute con `find /project -type f | sort` para el árbol completo.
2. Usa grep para detectar imports y dependencias entre módulos clave.
3. Lee archivos de configuración raíz (pyproject.toml, package.json, requirements.txt, etc.).
4. Escribe /project_state.md con:
   - Árbol de directorios actual
   - Módulos existentes y sus responsabilidades
   - Dependencias entre módulos
   - Inconsistencias o archivos incompletos detectados
Sobreescribe /project_state.md siempre con el estado más reciente.
"""

def create_observer_agent(workspace_dir: str):
    return create_deep_agent(
        llm=get_main_llm(),
        system_prompt=OBSERVER_SYSTEM,
        backend=get_shell_backend(workspace_dir),
    )
