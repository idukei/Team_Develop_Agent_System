import os
import re
import datetime
import concurrent.futures
from langgraph.graph import StateGraph, START, END
from langgraph.types import interrupt
from graph.state import DevFrameworkState
from agents.analyst   import create_analyst_agent,   build_analyst_prompt
from agents.planner   import create_planner_agent
from agents.developer import create_developer_agent, build_developer_prompt
from agents.reviewer  import create_reviewer_agent,  build_reviewer_prompt
from agents.observer  import create_observer_agent
from agents.propagator import create_propagator_agent
from agents.chat_agent import create_chat_agent,     build_chat_prompt
from tools.doc_loader  import load_project_docs
from tools.snapshot    import SnapshotManager
from tools.guarded_backend import add_lock, remove_lock, load_locks
from tools.rag_store   import build_docs_index, build_code_index, build_memory_index
from config import EXTRA_PROMPT, INPUTS_DIR, get_rag_paths


def parse_phases(plan_path: str):
    if not os.path.exists(plan_path):
        return []
    text   = open(plan_path).read()
    blocks = re.split(r"^## Fase\s+(\d+)\s*:", text, flags=re.MULTILINE)
    phases = []
    for i in range(1, len(blocks), 2):
        num  = int(blocks[i])
        body = blocks[i + 1] if i + 1 < len(blocks) else ""
        tm   = re.match(r"\s*(.+)", body)
        title = tm.group(1).strip().split("\n")[0].strip() if tm else f"Fase {num}"
        tasks = re.findall(r"^- (.+)", body, re.MULTILINE)
        phases.append({"phase_number": num, "title": title, "tasks": tasks, "status": "pending"})
    return phases


def safe_read(path: str, fallback: str = "") -> str:
    try:
        return open(path).read()
    except Exception:
        return fallback


def get_snapman(state: DevFrameworkState) -> SnapshotManager:
    ws = state["workspace_path"]
    return SnapshotManager(
        project_dir=os.path.join(ws, "project"),
        snapshots_dir=os.path.join(ws, "snapshots"),
    )


def rebuild_code_index(workspace_dir: str):
    paths = get_rag_paths(workspace_dir)
    build_code_index(os.path.join(workspace_dir, "project"), paths["code_index"])


def rebuild_memory_index(workspace_dir: str):
    paths = get_rag_paths(workspace_dir)
    build_memory_index(os.path.join(workspace_dir, ".agent_memory"), paths["memory_index"])


def _audit_log(workspace_dir: str, node: str, msg: str):
    try:
        log_path = os.path.join(workspace_dir, "audit.log")
        ts = datetime.datetime.now().isoformat()
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(f"{ts} | {node} | {msg}\n")
    except Exception:
        pass


def _invoke_with_timeout(agent, payload: dict, timeout: int = 300):
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as ex:
        fut = ex.submit(agent.invoke, payload)
        return fut.result(timeout=timeout)


def parse_hitl_input(user_input, interrupt_type: str, state: DevFrameworkState):
    if not isinstance(user_input, str):
        return user_input.get("action", "continue"), user_input.get("prompt")
    raw = user_input.strip()
    low = raw.lower()
    if low in ("aprobar", "ok", "si", "yes", "y", ""):
        return "approve", None
    if low in ("continuar", "continue", "c"):
        return "continue", None
    if low in ("finalizar", "fin", "end", "f"):
        return "finalize", None
    if low == "snapshot":
        sm   = get_snapman(state)
        name = sm.take("manual")
        print(f"\n📸 Snapshot tomado: {name}")
        return "continue" if interrupt_type == "phase_done" else "approve", None
    if low.startswith("restaurar"):
        sm    = get_snapman(state)
        snaps = sm.list_snapshots()
        if not snaps:
            print("\nNo hay snapshots disponibles.")
        else:
            print("\nSnapshots disponibles:")
            for i, s in enumerate(snaps):
                print(f"  [{i}] {s}")
            try:
                idx  = int(input("Número a restaurar: ").strip())
                name = snaps[idx]
                sm.restore(name)
                print(f"✅ Restaurado: {name}")
            except Exception:
                print("Cancelado.")
        return "continue" if interrupt_type == "phase_done" else "approve", None
    if low.startswith("bloquear "):
        add_lock(raw[9:].strip())
        print(f"\n🔒 Bloqueado: {raw[9:].strip()}")
        return "continue" if interrupt_type == "phase_done" else "approve", None
    if low.startswith("desbloquear "):
        remove_lock(raw[12:].strip())
        print(f"\n🔓 Desbloqueado: {raw[12:].strip()}")
        return "continue" if interrupt_type == "phase_done" else "approve", None
    if low.startswith("ver proyecto"):
        return "observe", None
    if low.startswith("ver plan"):
        print(f"\n{safe_read(os.path.join(state['workspace_path'], 'plan.md'), '(sin plan)')}")
        return "continue" if interrupt_type == "phase_done" else "approve", None
    if low.startswith("abrir "):
        print(f"\n{safe_read(os.path.join(state['workspace_path'], raw[6:].strip()), '(no encontrado)')}")
        return "continue" if interrupt_type == "phase_done" else "approve", None
    if low.startswith("ver impacto "):
        return "propagate", raw[12:].strip()
    if interrupt_type == "review_plan":
        return "change", raw
    return "chat", raw


def node_load_docs(state: DevFrameworkState) -> dict:
    ws    = state["workspace_path"]
    docs  = load_project_docs()
    extra = open(EXTRA_PROMPT).read() if os.path.exists(EXTRA_PROMPT) else ""
    os.makedirs(os.path.join(ws, ".agent_memory"), exist_ok=True)
    os.makedirs(os.path.join(ws, "project"),       exist_ok=True)
    os.makedirs(os.path.join(ws, "snapshots"),     exist_ok=True)
    paths = get_rag_paths(ws)
    build_docs_index(INPUTS_DIR, paths["docs_index"])
    return {
        "raw_docs":            docs[:500],
        "extra_prompt":        extra,
        "current_phase_index": 0,
        "hitl_action":         None,
        "hitl_user_prompt":    None,
        "phase_output_log":    "",
        "phases":              [],
        "total_phases":        0,
        "project_summary":     "",
        "locked_paths":        load_locks(),
        "last_snapshot":       None,
    }


def node_analyse_docs(state: DevFrameworkState) -> dict:
    ws = state["workspace_path"]
    _audit_log(ws, "node_analyse_docs", "start")
    try:
        agent  = create_analyst_agent(ws)
        prompt = build_analyst_prompt(state["raw_docs"], state["extra_prompt"], ws)
        _invoke_with_timeout(agent, {"messages": [{"role": "user", "content": prompt}]})
        rebuild_memory_index(ws)
        summary = safe_read(os.path.join(ws, "analysis.md"), "")
        _audit_log(ws, "node_analyse_docs", "end ok")
        return {"project_summary": summary[:500]}
    except Exception as e:
        _audit_log(ws, "node_analyse_docs", f"ERROR: {str(e)[:200]}")
        return {"phase_output_log": f"[ERROR] node_analyse_docs: {str(e)[:200]}"}


def node_generate_plan(state: DevFrameworkState) -> dict:
    ws = state["workspace_path"]
    _audit_log(ws, "node_generate_plan", "start")
    try:
        agent = create_planner_agent(ws)
        _invoke_with_timeout(agent, {"messages": [{"role": "user", "content":
            f"Lee /analysis.md y crea /plan.md.\nInstrucciones extra: {state['extra_prompt']}"
        }]})
        phases = parse_phases(os.path.join(ws, "plan.md"))
        _audit_log(ws, "node_generate_plan", f"end ok — {len(phases)} fases")
        return {"phases": phases, "total_phases": len(phases)}
    except Exception as e:
        _audit_log(ws, "node_generate_plan", f"ERROR: {str(e)[:200]}")
        return {"phase_output_log": f"[ERROR] node_generate_plan: {str(e)[:200]}"}


def node_hitl_review_plan(state: DevFrameworkState) -> dict:
    ws        = state["workspace_path"]
    plan_text = safe_read(os.path.join(ws, "plan.md"), "(plan no encontrado)")
    raw       = interrupt({
        "type":    "review_plan",
        "message": (
            f"\n📋 PLAN DE DESARROLLO\n{plan_text}\n"
            f"Fases detectadas: {state['total_phases']}\n\n"
            "aprobar | cambios | snapshot | bloquear <ruta> | ver plan:"
        ),
    })
    action, prompt = parse_hitl_input(raw, "review_plan", state)
    return {"hitl_action": action, "hitl_user_prompt": prompt}


def node_apply_plan_changes(state: DevFrameworkState) -> dict:
    ws = state["workspace_path"]
    _audit_log(ws, "node_apply_plan_changes", "start")
    try:
        agent = create_planner_agent(ws)
        _invoke_with_timeout(agent, {"messages": [{"role": "user", "content":
            f"Ajusta /plan.md según: {state['hitl_user_prompt']}\nReescribe completo."
        }]})
        phases = parse_phases(os.path.join(ws, "plan.md"))
        _audit_log(ws, "node_apply_plan_changes", f"end ok — {len(phases)} fases")
        return {"phases": phases, "total_phases": len(phases), "hitl_user_prompt": None}
    except Exception as e:
        _audit_log(ws, "node_apply_plan_changes", f"ERROR: {str(e)[:200]}")
        return {"phase_output_log": f"[ERROR] node_apply_plan_changes: {str(e)[:200]}"}


def node_observe_project(state: DevFrameworkState) -> dict:
    ws = state["workspace_path"]
    _audit_log(ws, "node_observe_project", "start")
    try:
        agent = create_observer_agent(ws)
        _invoke_with_timeout(agent, {"messages": [{"role": "user", "content":
            "Genera /project_state.md con el estado actual completo del proyecto."
        }]})
        _audit_log(ws, "node_observe_project", "end ok")
    except Exception as e:
        _audit_log(ws, "node_observe_project", f"ERROR: {str(e)[:200]}")
    return {}


def node_propagate_changes(state: DevFrameworkState) -> dict:
    ws = state["workspace_path"]
    _audit_log(ws, "node_propagate_changes", "start")
    try:
        desc  = state.get("hitl_user_prompt") or ""
        agent = create_propagator_agent(ws)
        _invoke_with_timeout(agent, {"messages": [{"role": "user", "content":
            f"Analiza el impacto del siguiente cambio y escribe /impact_map.md:\n{desc}"
        }]})
        _audit_log(ws, "node_propagate_changes", "end ok")
    except Exception as e:
        _audit_log(ws, "node_propagate_changes", f"ERROR: {str(e)[:200]}")
    return {}


def node_execute_phase(state: DevFrameworkState) -> dict:
    ws     = state["workspace_path"]
    idx    = state["current_phase_index"]
    phases = state.get("phases", [])
    if idx < 0 or idx >= len(phases):
        _audit_log(ws, "node_execute_phase", f"ERROR: idx={idx} fuera de rango (len={len(phases)})")
        return {"phase_output_log": f"[ERROR] node_execute_phase: phase index {idx} fuera de rango"}
    phase = phases[idx]
    _audit_log(ws, "node_execute_phase", f"start fase {phase['phase_number']}")
    try:
        fix    = state.get("hitl_user_prompt") or ""
        sm     = get_snapman(state)
        snap   = sm.take(f"pre_fase_{phase['phase_number']}")
        impact = safe_read(os.path.join(ws, "impact_map.md"), "")
        agent  = create_developer_agent(ws)
        prompt = build_developer_prompt(phase, fix, impact, ws)
        _invoke_with_timeout(agent, {"messages": [{"role": "user", "content": prompt}]})
        rebuild_code_index(ws)
        rebuild_memory_index(ws)
        _audit_log(ws, "node_execute_phase", f"end ok fase {phase['phase_number']}")
        return {"phase_output_log": f"Fase {phase['phase_number']} ejecutada", "last_snapshot": snap}
    except Exception as e:
        _audit_log(ws, "node_execute_phase", f"ERROR: {str(e)[:200]}")
        return {"phase_output_log": f"[ERROR] node_execute_phase: {str(e)[:200]}"}


def node_review_phase(state: DevFrameworkState) -> dict:
    ws     = state["workspace_path"]
    idx    = state["current_phase_index"]
    phases = state.get("phases", [])
    if idx < 0 or idx >= len(phases):
        _audit_log(ws, "node_review_phase", f"ERROR: idx={idx} fuera de rango (len={len(phases)})")
        return {}
    phase = phases[idx]
    _audit_log(ws, "node_review_phase", f"start fase {phase['phase_number']}")
    try:
        agent  = create_reviewer_agent(ws)
        prompt = build_reviewer_prompt(phase, ws)
        _invoke_with_timeout(agent, {"messages": [{"role": "user", "content": prompt}]})
        rebuild_memory_index(ws)
        _audit_log(ws, "node_review_phase", f"end ok fase {phase['phase_number']}")
    except Exception as e:
        _audit_log(ws, "node_review_phase", f"ERROR: {str(e)[:200]}")
    return {}


def node_hitl_phase_done(state: DevFrameworkState) -> dict:
    ws     = state["workspace_path"]
    idx    = state["current_phase_index"]
    phases = state.get("phases", [])
    if idx < 0 or idx >= len(phases):
        _audit_log(ws, "node_hitl_phase_done", f"ERROR: idx={idx} fuera de rango")
        return {"hitl_action": "finalize", "hitl_user_prompt": None}
    phase  = phases[idx]
    log    = safe_read(os.path.join(ws, f"phase_{phase['phase_number']}_log.md"), "(log no encontrado)")
    review = safe_read(os.path.join(ws, f"phase_{phase['phase_number']}_review.md"), "(sin revisión)")
    snap   = state.get("last_snapshot", "")
    raw = interrupt({
        "type":    "phase_done",
        "phase":   phase["phase_number"],
        "message": (
            f"\n✅ FASE {phase['phase_number']}: {phase['title']} — COMPLETADA\n"
            f"\n--- LOG ---\n{log}\n"
            f"\n--- REVISIÓN QA ---\n{review}\n"
            f"\n[Snapshot: {snap}]\n\n"
            "continuar | finalizar | snapshot | restaurar | bloquear <ruta> | "
            "desbloquear <ruta> | ver proyecto | ver plan | abrir <ruta> | "
            "ver impacto <desc> | <instrucciones libres>:"
        ),
    })
    action, prompt = parse_hitl_input(raw, "phase_done", state)
    return {"hitl_action": action, "hitl_user_prompt": prompt}


def node_chat_action(state: DevFrameworkState) -> dict:
    ws = state["workspace_path"]
    _audit_log(ws, "node_chat_action", "start")
    try:
        agent  = create_chat_agent(ws)
        prompt = build_chat_prompt(state.get("hitl_user_prompt") or "", ws)
        _invoke_with_timeout(agent, {"messages": [{"role": "user", "content": prompt}]})
        rebuild_code_index(ws)
        rebuild_memory_index(ws)
        _audit_log(ws, "node_chat_action", "end ok")
    except Exception as e:
        _audit_log(ws, "node_chat_action", f"ERROR: {str(e)[:200]}")
    return {"hitl_user_prompt": None}


def node_project_done_hitl(state: DevFrameworkState) -> dict:
    ws = state["workspace_path"]
    _audit_log(ws, "node_project_done_hitl", "inicio modo mantenimiento")
    while True:
        raw = interrupt({
            "type":    "project_done",
            "message": (
                "\n💬 PROYECTO COMPLETADO — MODO MANTENIMIENTO\n"
                "Puedes seguir enviando instrucciones al agente de chat.\n\n"
                "finalizar | snapshot | restaurar | ver proyecto | ver plan | "
                "abrir <ruta> | bloquear <ruta> | desbloquear <ruta> | "
                "<instrucciones libres>:"
            ),
        })
        action, prompt = parse_hitl_input(raw, "phase_done", state)
        if action == "finalize":
            _audit_log(ws, "node_project_done_hitl", "fin — usuario finalizó")
            break
        if action == "observe":
            try:
                agent = create_observer_agent(ws)
                _invoke_with_timeout(agent, {"messages": [{"role": "user", "content":
                    "Genera /project_state.md con el estado actual completo del proyecto."
                }]})
                _audit_log(ws, "node_project_done_hitl", "observer ok")
            except Exception as e:
                _audit_log(ws, "node_project_done_hitl", f"ERROR observer: {str(e)[:200]}")
            continue
        user_request = prompt or (raw if isinstance(raw, str) else "")
        if not user_request:
            continue
        try:
            # Phase dict temporal para modo mantenimiento
            total = state.get("total_phases", 0)
            maint_phase = {
                "phase_number": total + 1,
                "title":        f"Modificación: {user_request[:60]}",
                "tasks":        [user_request],
                "status":       "pending",
            }

            # Paso 1: Propagator — analiza impacto y escribe impact_map.md
            _audit_log(ws, "node_project_done_hitl", f"propagator inicio: {user_request[:80]}")
            prop_agent = create_propagator_agent(ws)
            _invoke_with_timeout(prop_agent, {"messages": [{"role": "user", "content":
                f"Analiza el impacto del siguiente cambio y escribe /impact_map.md:\n{user_request}"
            }]})
            _audit_log(ws, "node_project_done_hitl", "propagator ok")

            # Paso 2: Developer — implementa con impacto + LLM potente (QWen3-235B)
            impact = safe_read(os.path.join(ws, "impact_map.md"), "")
            _audit_log(ws, "node_project_done_hitl", f"developer inicio: {user_request[:80]}")
            dev_agent  = create_developer_agent(ws)
            dev_prompt = build_developer_prompt(maint_phase, "", impact, ws)
            _invoke_with_timeout(dev_agent, {"messages": [{"role": "user", "content": dev_prompt}]})
            rebuild_code_index(ws)
            rebuild_memory_index(ws)
            _audit_log(ws, "node_project_done_hitl", f"developer ok: {user_request[:80]}")
        except Exception as e:
            _audit_log(ws, "node_project_done_hitl", f"ERROR: {str(e)[:200]}")
    return {}


def node_advance_phase(state: DevFrameworkState) -> dict:
    return {
        "current_phase_index": state["current_phase_index"] + 1,
        "hitl_user_prompt":    None,
        "hitl_action":         None,
    }


def route_plan_hitl(state: DevFrameworkState) -> str:
    a = state.get("hitl_action", "approve")
    if a == "approve":   return "observe_project"
    if a == "change":    return "apply_plan_changes"
    if a == "observe":   return "observe_project"
    if a == "propagate": return "propagate_changes"
    if a == "chat":      return "chat_action"
    return "apply_plan_changes"


def route_phase_hitl(state: DevFrameworkState) -> str:
    a = state.get("hitl_action", "continue")
    if a == "fix":       return "propagate_changes"
    if a == "chat":      return "chat_action"
    if a == "observe":   return "observe_project"
    if a == "propagate": return "propagate_changes"
    if a == "finalize":  return END
    return "advance_phase" if state["current_phase_index"] + 1 < state["total_phases"] else "project_done_hitl"


def route_after_propagate(state: DevFrameworkState) -> str:
    if state.get("hitl_action") in ("fix", "chat"):
        return "execute_phase"
    return "hitl_phase_done"


def build_workflow(workspace_dir: str):
    g = StateGraph(DevFrameworkState)
    g.add_node("load_docs",           node_load_docs)
    g.add_node("analyse_docs",        node_analyse_docs)
    g.add_node("generate_plan",       node_generate_plan)
    g.add_node("hitl_review_plan",    node_hitl_review_plan)
    g.add_node("apply_plan_changes",  node_apply_plan_changes)
    g.add_node("observe_project",     node_observe_project)
    g.add_node("propagate_changes",   node_propagate_changes)
    g.add_node("execute_phase",       node_execute_phase)
    g.add_node("review_phase",        node_review_phase)
    g.add_node("hitl_phase_done",     node_hitl_phase_done)
    g.add_node("chat_action",         node_chat_action)
    g.add_node("advance_phase",       node_advance_phase)
    g.add_node("project_done_hitl",   node_project_done_hitl)
    g.add_edge(START,                 "load_docs")
    g.add_edge("load_docs",           "analyse_docs")
    g.add_edge("analyse_docs",        "generate_plan")
    g.add_edge("generate_plan",       "hitl_review_plan")
    g.add_conditional_edges("hitl_review_plan", route_plan_hitl, {
        "observe_project":    "observe_project",
        "apply_plan_changes": "apply_plan_changes",
        "propagate_changes":  "propagate_changes",
        "chat_action":        "chat_action",
    })
    g.add_edge("apply_plan_changes",  "hitl_review_plan")
    g.add_edge("observe_project",     "execute_phase")
    g.add_conditional_edges("propagate_changes", route_after_propagate, {
        "execute_phase":   "execute_phase",
        "hitl_phase_done": "hitl_phase_done",
    })
    g.add_edge("execute_phase",       "review_phase")
    g.add_edge("review_phase",        "hitl_phase_done")
    g.add_conditional_edges("hitl_phase_done", route_phase_hitl, {
        "propagate_changes":  "propagate_changes",
        "chat_action":        "chat_action",
        "observe_project":    "observe_project",
        "advance_phase":      "advance_phase",
        "project_done_hitl":  "project_done_hitl",
        END:                  END,
    })
    g.add_edge("chat_action",         "hitl_phase_done")
    g.add_edge("advance_phase",       "observe_project")
    g.add_edge("project_done_hitl",   END)
    from langgraph.checkpoint.sqlite import SqliteSaver
    db_path      = os.path.join(os.path.abspath("./sessions"), "sessions.db")
    checkpointer = SqliteSaver.from_conn_string(db_path)
    return g.compile(checkpointer=checkpointer)
