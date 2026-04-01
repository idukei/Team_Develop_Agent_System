# AI-Dev Framework v2

Sistema multi-agente con HITL universal para generación y mantenimiento de software. Orquesta 7 agentes especializados vía LangGraph, con persistencia SQLite, RAG por proyecto, snapshots automáticos y un modo de mantenimiento post-proyecto ilimitado.

---

## Stack

| Componente | Tecnología |
|---|---|
| Orquestación | LangGraph ≥ 0.4 + SqliteSaver |
| Agentes | Deep Agents (`create_deep_agent`) |
| LLM principal | Fireworks — `llama4-maverick-instruct-basic` (T=0.2, 8K tokens) |
| LLM coder | Fireworks — `qwen3-235b-a22b` (T=0.05, 16K tokens) |
| RAG | FAISS + HuggingFace `all-MiniLM-L6-v2` — persistente en disco |
| UI | Rich (tablas, paneles, prompts) |
| Retry | Tenacity (3 intentos, backoff exponencial) |
| Cost tracking | LangChain `BaseCallbackHandler` → `cost_log.jsonl` |
| Timeout | `ThreadPoolExecutor` — 300 s por llamada a agente |

---

## Inicio rápido

```bash
cd ai-dev-framework

# 1. Copiar y rellenar la API key
cp .env.example .env          # editar FIREWORKS_API_KEY=fw_...

# 2. Instalar dependencias
.venv/bin/pip install -r requirements.txt

# 3. Poner la documentación del proyecto a construir
cp mis_docs.md inputs/project_docs/
# (opcional) instrucciones extra para el analista
echo "Prioriza async y type hints" > inputs/extra_prompt.txt

# 4. Arrancar
./run.sh          # activa el venv y lanza main.py
# — o bien —
python main.py
```

---

## Estructura del proyecto

```
ai-dev-framework/
├── .env                         # FIREWORKS_API_KEY
├── .venv/                       # Entorno virtual Python
├── run.sh                       # Punto de entrada alternativo (activa venv)
├── main.py                      # CLI: selector de sesiones + bucle HITL
├── config.py                    # LLMs singleton + backends + rutas
├── requirements.txt
│
├── inputs/
│   ├── project_docs/            # Documentación del proyecto a construir
│   └── extra_prompt.txt         # Instrucciones adicionales al analista
│
├── sessions/
│   ├── sessions.db              # Estado LangGraph persistente (SQLite)
│   └── index.json               # Índice de proyectos con metadatos
│
├── workspace/
│   └── <nombre_proyecto>/
│       ├── project/             # Código generado
│       ├── snapshots/           # Copias de seguridad por fase
│       ├── .agent_memory/       # Memoria de decisiones y correcciones
│       ├── .rag/                # Índices FAISS (docs, código, memoria)
│       ├── analysis.md          # Análisis arquitectónico (analista)
│       ├── plan.md              # Plan de fases (planificador)
│       ├── project_state.md     # Estado actual del proyecto (observador)
│       ├── impact_map.md        # Mapa de impacto de cambios (propagador)
│       ├── phase_N_log.md       # Log de implementación por fase
│       ├── phase_N_review.md    # Informe QA por fase
│       ├── audit.log            # Log estructurado de nodos (timestamp|nodo|msg)
│       └── cost_log.jsonl       # Tokens consumidos por llamada LLM
│
├── agents/
│   ├── analyst.py               # Extrae arquitectura → analysis.md
│   ├── planner.py               # Genera plan de fases → plan.md
│   ├── developer.py             # Implementa código (shell + filesystem)
│   ├── reviewer.py              # QA por fase → phase_N_review.md
│   ├── observer.py              # Estado del proyecto → project_state.md
│   ├── propagator.py            # Análisis de impacto → impact_map.md
│   └── chat_agent.py            # Asistente libre (consultas y cambios)
│
├── graph/
│   ├── state.py                 # DevFrameworkState (TypedDict)
│   └── workflow.py              # Grafo LangGraph: 13 nodos + 3 routers
│
└── tools/
    ├── doc_loader.py            # Carga inputs/project_docs/ → str
    ├── rag_store.py             # FAISS: build / load / retrieve (con retry)
    ├── snapshot.py              # SnapshotManager: take / restore / list
    ├── guarded_backend.py       # FilesystemBackend con bloqueo de rutas
    └── cost_tracker.py          # CostTrackerCallback → cost_log.jsonl
```

---

## Los 7 agentes

| # | Agente | Backend | LLM | Escribe en disco |
|---|---|---|---|---|
| 1 | `analyst` | FilesystemBackend | main | `analysis.md`, `.agent_memory/context.md` |
| 2 | `planner` | FilesystemBackend | main | `plan.md` |
| 3 | `developer` | LocalShellBackend | **coder** (QWen3-235B) | `project/**`, `phase_N_log.md` |
| 4 | `reviewer` | FilesystemBackend | main | `phase_N_review.md`, `.agent_memory/corrections.md` |
| 5 | `observer` | LocalShellBackend | main | `project_state.md` |
| 6 | `propagator` | LocalShellBackend | main | `impact_map.md` |
| 7 | `chat_agent` | LocalShellBackend | main | cualquier archivo del proyecto |

Todos se construyen con `create_deep_agent(llm, system_prompt, backend)`. Los LLMs son singletons (`_main_llm`, `_coder_llm`) inicializados una sola vez en `config.py` con el `CostTrackerCallback` integrado.

El `developer` usa el LLM coder (QWen3-235B, 16K tokens, T=0.05) — el modelo más potente y determinista, reservado para implementación de código.

---

## Grafo LangGraph — 13 nodos

```
START
  └─► load_docs ──► analyse_docs ──► generate_plan ──► hitl_review_plan
                                                               │
                         ┌────────────────────────────────────┤
                         │  approve → observe_project          │
                         │  change  → apply_plan_changes ─────►│
                         │  observe → observe_project          │
                         │  propagate → propagate_changes      │
                         │  chat    → chat_action              │
                         └─────────────────────────────────────┘
                                │
                         observe_project
                                │
                         execute_phase ◄─── propagate_changes
                                │                    ▲
                         review_phase         (fix/chat from phase HITL)
                                │
                         hitl_phase_done
                                │
              ┌─────────────────┼──────────────────────────┐
              │  fix/propagate  │  chat                    │  continue / finalize
              ▼                 ▼                          ▼
      propagate_changes   chat_action ──► hitl    advance_phase ──► observe_project
                                                       │                  │
                                              (última fase)           (loop)
                                                       │
                                           project_done_hitl ──► END
```

**3 puntos HITL** (pausa y reanuda con `interrupt()` / `Command(resume=...)`):

| # | Nodo | Tipo | Muestra al usuario |
|---|---|---|---|
| 1 | `hitl_review_plan` | `review_plan` | El plan completo + opciones |
| 2 | `hitl_phase_done` | `phase_done` | Log + revisión QA + snapshot + opciones |
| 3 | `project_done_hitl` | `project_done` | Loop infinito de mantenimiento post-proyecto |

---

## Flujo detallado de ejecución

### Fase 0 — Carga e indexado

`node_load_docs` lee todos los archivos de `inputs/project_docs/`, construye el índice FAISS de documentación (persistente en `.rag/docs_index/`) y prepara el estado inicial.

### Fase 1 — Análisis

`node_analyse_docs` ejecuta el `analyst_agent` (FilesystemBackend, LLM main). Lee la documentación vía RAG y escribe:
- `analysis.md` — arquitectura, stack, entidades, APIs, restricciones
- `.agent_memory/context.md` — resumen comprimido (≤ 300 palabras)

El campo `project_summary` del estado se trunca a 500 chars; los agentes leen siempre desde disco.

### Fase 2 — Planificación

`node_generate_plan` ejecuta el `planner_agent`. Lee `analysis.md` y genera `plan.md` estructurado con secciones `## Fase N: <título>` y listas de tareas con `-`. El parser `parse_phases()` extrae el array de `ProjectPhase` que gobierna el loop de ejecución.

### HITL 1 — Revisión del plan

`node_hitl_review_plan` muestra el plan completo al usuario y suspende. Acciones posibles:
- `aprobar` → continúa la ejecución
- `<texto>` → el planner reescribe el plan según las instrucciones y vuelve a mostrar
- Comandos de gestión (`snapshot`, `bloquear`, `ver plan`, etc.)

### Fase 3 — Loop de fases

Por cada fase del plan, el grafo ejecuta en orden:

**`observe_project`** → el `observer_agent` recorre `project/`, lee archivos y escribe `project_state.md` con el estado actual real del código.

**`execute_phase`** → el `developer_agent` (QWen3-235B, 16K tokens):
1. Lee `plan.md`, `analysis.md`, `project_state.md` para contexto completo
2. Consulta `.agent_memory/decisions.md` y `.agent_memory/corrections.md`
3. Recibe 3 capas de contexto RAG: código existente + decisiones técnicas + errores previos
4. Implementa todos los archivos de la fase (nunca placeholders)
5. Escribe `phase_N_log.md` con cada archivo creado/modificado
6. Actualiza `.agent_memory/decisions.md`
7. Toma snapshot automático `pre_fase_N` antes de empezar

**`review_phase`** → el `reviewer_agent` analiza el código producido contra los criterios de la fase y escribe `phase_N_review.md`. Las correcciones van a `.agent_memory/corrections.md` para informar fases futuras.

### HITL 2 — Revisión de fase

`node_hitl_phase_done` muestra log + revisión QA + referencia al snapshot y suspende. Acciones:
- `continuar` → avanza a la siguiente fase
- `<instrucción libre>` → `chat_action` ejecuta la instrucción con el `chat_agent` y vuelve al HITL
- `ver impacto <desc>` → `propagate_changes` analiza impacto y vuelve al HITL
- `finalizar` → termina el grafo inmediatamente

### HITL 3 — Modo mantenimiento (post-proyecto)

Cuando se completa la última fase y el usuario escribe `continuar`, en lugar de terminar el grafo entra en `node_project_done_hitl` — un loop infinito de HITL.

**Cualquier petición libre** dispara un mini-pipeline de 2 pasos:

```
> añade autenticación JWT al módulo de usuarios

  Paso 1 — Propagator:
    Analiza qué archivos se ven afectados (api/routes.py, models/user.py,
    middleware/, tests/...) y escribe impact_map.md

  Paso 2 — Developer (QWen3-235B, 16K tokens):
    Lee impact_map.md + RAG del código existente
    Implementa los cambios en todos los archivos afectados
    Reconstruye índices FAISS (code_index, memory_index)
```

Este mismo pipeline aplica para cualquier tipo de modificación:
- Añadir features nuevas (`añade sistema de notificaciones por email`)
- Eliminar funcionalidades (`elimina el módulo de pagos con Stripe`)
- Refactorizar módulos (`refactoriza el módulo auth para usar JWT en lugar de sesiones`)
- Corregir bugs (`el endpoint /users devuelve 500 cuando el email ya existe, corrígelo`)
- Cambiar comportamientos (`modifica el rate limiter para que use ventana deslizante`)

El ciclo sigue hasta que el usuario escribe `finalizar`.

---

## Estado — `DevFrameworkState`

```python
class DevFrameworkState(TypedDict):
    messages:            Annotated[list, add_messages]  # acumulativo
    raw_docs:            str          # primeros 500 chars (full en FAISS)
    extra_prompt:        str
    project_summary:     str          # primeros 500 chars de analysis.md
    phases:              List[ProjectPhase]
    total_phases:        int
    current_phase_index: int
    hitl_action:         Optional[str]
    hitl_user_prompt:    Optional[str]
    workspace_path:      str
    phase_output_log:    str          # último resultado o mensaje de error
    locked_paths:        List[str]
    last_snapshot:       Optional[str]
    project_name:        str
    thread_id:           str
```

`raw_docs` y `project_summary` se truncan a 500 caracteres en el estado para mantener los checkpoints SQLite compactos. Los agentes leen siempre desde disco (vía RAG o path directo).

---

## Comandos HITL universales

Disponibles en cualquier pausa (HITL 1, HITL 2 y modo mantenimiento):

```
aprobar / ok / (enter)         → continúa con el plan aprobado
continuar / c                  → avanza a la siguiente fase
finalizar                      → termina el grafo
snapshot                       → toma snapshot manual del proyecto
restaurar                      → menú interactivo de restauración
bloquear project/src/auth.py   → protege un archivo contra escritura
desbloquear <ruta>             → elimina la protección
ver proyecto                   → genera project_state.md actualizado
ver plan                       → imprime plan.md en consola
abrir <ruta>                   → imprime el archivo en consola
ver impacto <descripción>      → genera impact_map.md con propagator
<texto libre>                  → instrucción al agente correspondiente
```

En **modo mantenimiento** (post-proyecto), el texto libre dispara el mini-pipeline propagator → developer.

En **revisión de fase**, el texto libre va al `chat_agent` y vuelve al HITL de fase.

En **revisión de plan**, el texto libre va al `planner_agent` y vuelve a mostrar el plan.

---

## RAG — 3 índices por proyecto

Cada proyecto mantiene 3 índices FAISS persistentes en `workspace/<p>/.rag/`:

| Índice | Fuente | Uso |
|---|---|---|
| `docs_index` | `inputs/project_docs/` | Analista — extrae arquitectura |
| `code_index` | `workspace/<p>/project/` | Developer, chat — contexto del código generado |
| `memory_index` | `workspace/<p>/.agent_memory/` | Developer, reviewer — decisiones y correcciones previas |

Los índices se reconstruyen automáticamente tras cada ejecución del developer o chat. Embeddings: `sentence-transformers/all-MiniLM-L6-v2`, chunking 800 chars con overlap 150.

---

## Robustez implementada

| Mejora | Dónde |
|---|---|
| Singleton LLMs — instanciados una sola vez | `config.py` |
| Retry 3 intentos con backoff exponencial | `tools/rag_store.py` |
| FAISS persistente en disco por proyecto | `workspace/<p>/.rag/` |
| `try/except` en todos los nodos del grafo | `graph/workflow.py` |
| Logging estructurado `timestamp\|nodo\|msg` | `workspace/<p>/audit.log` |
| Truncado de campos grandes en estado | `node_load_docs`, `node_analyse_docs` |
| Timeout 300 s en `agent.invoke()` | `_invoke_with_timeout()` en `workflow.py` |
| Cost tracker de tokens por llamada | `tools/cost_tracker.py` + `config.py` |
| File handles con `with open()` en todas partes | `main.py`, `guarded_backend.py` |
| Bounds check antes de acceder a `phases[idx]` | `node_execute_phase`, `node_review_phase`, `node_hitl_phase_done` |
| Snapshot automático antes de cada fase | `node_execute_phase` |

---

## Variables de entorno (`.env`)

```env
FIREWORKS_API_KEY=fw_...        # requerida
```

Si la variable no está definida, `config.FIREWORKS_API_KEY` será cadena vacía (sin `KeyError`). Las llamadas a la API fallarán al ejecutar, no al importar.

---

## Flujo completo de una sesión

```
./run.sh
  │
  ├─ Muestra tabla de proyectos guardados
  ├─ "n" → nombre → nuevo UUID + workspace
  │
  ├─ graph.stream(initial_state)
  │     load_docs → analyse_docs → generate_plan
  │     → INTERRUPT (hitl_review_plan)
  │
  ├─ Panel HITL 1: "📋 PLAN DE DESARROLLO..."
  ├─ Usuario: "aprobar"
  │
  ├─ graph.stream(Command(resume="aprobar"))
  │     observe_project → execute_phase (snapshot auto pre_fase_1)
  │     → review_phase → INTERRUPT (hitl_phase_done)
  │
  ├─ Panel HITL 2: "✅ FASE 1: Backend API — COMPLETADA"
  ├─ Usuario: "añade validación de inputs en todos los endpoints"
  │     → chat_agent edita los archivos
  │     → vuelve a hitl_phase_done
  │
  ├─ Usuario: "continuar"
  │     advance_phase → observe_project → execute_phase fase 2 ...
  │     [repite por cada fase]
  │
  ├─ (última fase completada)
  ├─ Usuario: "continuar"
  │     → project_done_hitl (modo mantenimiento)
  │
  ├─ Panel HITL 3: "💬 PROYECTO COMPLETADO — MODO MANTENIMIENTO"
  ├─ Usuario: "añade autenticación JWT al módulo de usuarios"
  │     → propagator analiza impacto → impact_map.md
  │     → developer implementa todos los archivos afectados
  │
  ├─ Usuario: "refactoriza el módulo de pagos para usar async"
  │     → propagator → developer
  │
  ├─ Usuario: "ver proyecto"
  │     → observer actualiza project_state.md
  │
  ├─ Usuario: "finalizar"
  │     → END
  │
  └─ [Ctrl+C en cualquier momento]
       Estado guardado en sessions/sessions.db
       Al reiniciar: selecciona el proyecto → reanuda exactamente aquí
```

---

## Persistencia de sesiones

El estado completo del grafo se persiste en `sessions/sessions.db` (SQLite) tras cada nodo. `sessions/index.json` guarda metadatos de cada proyecto (nombre, fase actual, workspace, última sesión).

Al reiniciar, la tabla de proyectos muestra todos los proyectos guardados. Seleccionando uno, el grafo reanuda exactamente en el punto de interrupción donde quedó — incluso dentro del modo mantenimiento.

---

## Desarrollo y extensión

**Añadir un agente nuevo:**
1. Crear `agents/mi_agente.py` con `create_mi_agente(workspace_dir)`.
2. Añadir un nodo `node_mi_agente` en `graph/workflow.py`.
3. Conectar con `g.add_edge(...)` o `g.add_conditional_edges(...)`.
4. Llamar `_audit_log` al inicio/fin y wrappear `invoke` con `_invoke_with_timeout`.

**Cambiar los modelos LLM:**
Editar las cadenas de modelo en `config.py` (`get_main_llm` / `get_coder_llm`). Los singletons garantizan que el cambio aplica a todos los agentes automáticamente.

**Ver costes:**
```bash
cat workspace/<proyecto>/cost_log.jsonl | python -c "
import sys, json
total = sum(json.loads(l).get('total_tokens',0) for l in sys.stdin)
print(f'Total tokens: {total:,}')
"
```

**Ver audit log:**
```bash
tail -f workspace/<proyecto>/audit.log
```
