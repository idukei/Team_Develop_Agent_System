from deepagents import create_deep_agent
from config import get_main_llm, get_fs_backend

PLANNER_SYSTEM = """
Eres un arquitecto de software.
1. Lee /analysis.md y /.agent_memory/context.md.
2. Diseña un plan de desarrollo dividido en fases ordenadas, lógicas y autónomas.
3. Cada fase: título, descripción, lista de tareas concretas (ficheros a crear, comandos a ejecutar).
4. Guarda el plan en /plan.md con este formato exacto:

# Plan de Desarrollo

## Fase 1: <título>
**Descripción:** <descripción>
**Tareas:**
- <tarea 1>
- <tarea 2>

## Fase 2: <título>
...

Al final: `**Total de fases:** N`
Si recibes instrucciones de cambio, aplícalas antes de escribir.
"""

def create_planner_agent(workspace_dir: str):
    return create_deep_agent(
        llm=get_main_llm(),
        system_prompt=PLANNER_SYSTEM,
        backend=get_fs_backend(workspace_dir),
    )
