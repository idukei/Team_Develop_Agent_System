import os
import sys
import uuid
import json
import datetime
from rich.console import Console
from rich.panel   import Panel
from rich.prompt  import Prompt
from rich.table   import Table
from langgraph.types import Command
from graph.workflow import build_workflow
from config import SESSIONS_DIR

console = Console()
INDEX   = os.path.join(SESSIONS_DIR, "index.json")

def load_index() -> dict:
    os.makedirs(SESSIONS_DIR, exist_ok=True)
    if os.path.exists(INDEX):
        try:
            with open(INDEX) as fh:
                return json.load(fh)
        except Exception:
            return {}
    return {}

def save_index(idx: dict):
    os.makedirs(SESSIONS_DIR, exist_ok=True)
    with open(INDEX, "w") as fh:
        json.dump(idx, fh, indent=2)

def select_session() -> tuple:
    idx = load_index()
    console.print(Panel(
        "[bold cyan]AI-Dev Framework v2[/bold cyan]\n"
        "Multi-agente · HITL universal · Persistencia · Snapshots\n"
        "[dim]LangGraph + Deep Agents + Fireworks.ai[/dim]",
        border_style="cyan"
    ))
    if idx:
        t = Table(show_header=True, header_style="bold magenta")
        t.add_column("#", width=4)
        t.add_column("Proyecto")
        t.add_column("Fase")
        t.add_column("Estado")
        t.add_column("Última sesión")
        for i, (tid, info) in enumerate(idx.items()):
            t.add_row(
                str(i + 1),
                info.get("name", "sin nombre"),
                f"{info.get('current_phase', 0)}/{info.get('total_phases', '?')}",
                info.get("status", "in_progress"),
                info.get("last_seen", "")[:16],
            )
        console.print(t)
        console.print("[dim]Escribe el número para continuar, o 'n' para nuevo proyecto[/dim]\n")
        choice = Prompt.ask("Selección").strip().lower()
        if choice != "n":
            try:
                i   = int(choice) - 1
                tid = list(idx.keys())[i]
                info = idx[tid]
                ws   = info["workspace"]
                info["last_seen"] = datetime.datetime.now().isoformat()
                save_index(idx)
                console.print(f"\n[green]Reanudando:[/green] {info['name']} (thread: {tid[:8]}...)\n")
                return tid, ws, info["name"], False
            except Exception:
                pass
    name = Prompt.ask("Nombre del nuevo proyecto").strip() or "proyecto"
    tid  = str(uuid.uuid4())
    ws   = os.path.abspath(f"./workspace/{name.lower().replace(' ', '_')}")
    os.makedirs(os.path.join(ws, "project"), exist_ok=True)
    os.makedirs(os.path.join(ws, ".agent_memory"), exist_ok=True)
    os.makedirs(os.path.join(ws, "snapshots"), exist_ok=True)
    idx[tid] = {
        "name":          name,
        "workspace":     ws,
        "created":       datetime.datetime.now().isoformat(),
        "last_seen":     datetime.datetime.now().isoformat(),
        "current_phase": 0,
        "total_phases":  0,
        "status":        "in_progress",
    }
    save_index(idx)
    return tid, ws, name, True

def update_index(tid: str, state: dict):
    idx = load_index()
    if tid in idx:
        idx[tid]["current_phase"] = state.get("current_phase_index", 0)
        idx[tid]["total_phases"]  = state.get("total_phases", 0)
        idx[tid]["last_seen"]     = datetime.datetime.now().isoformat()
        save_index(idx)

def get_interrupt_data(graph, config: dict) -> dict:
    try:
        snapshot = graph.get_state(config)
        for task in (snapshot.tasks or []):
            if hasattr(task, "interrupts") and task.interrupts:
                return task.interrupts[0].value
    except Exception:
        pass
    return {}

def run():
    os.makedirs("inputs/project_docs", exist_ok=True)
    if not os.path.exists("inputs/extra_prompt.txt"):
        open("inputs/extra_prompt.txt", "w").close()

    thread_id, workspace, project_name, is_new = select_session()

    graph  = build_workflow(workspace)
    config = {"configurable": {"thread_id": thread_id}}

    console.print(f"[dim]Thread: {thread_id}[/dim]")
    console.print(f"[dim]Workspace: {workspace}[/dim]\n")

    if is_new:
        current_input = {
            "messages":      [],
            "workspace_path": workspace,
            "project_name":  project_name,
            "thread_id":     thread_id,
        }
    else:
        current_input = Command(resume={"action": "continue"})

    while True:
        try:
            for event in graph.stream(current_input, config, stream_mode="values"):
                if isinstance(event, dict):
                    update_index(thread_id, event)
            console.print(Panel(
                f"✅ [bold green]Proyecto '{project_name}' completado.[/bold green]\n"
                f"Archivos en: [cyan]{workspace}/project/[/cyan]",
                border_style="green"
            ))
            idx = load_index()
            if thread_id in idx:
                idx[thread_id]["status"] = "completed"
                save_index(idx)
            break

        except KeyboardInterrupt:
            console.print("\n[yellow]Sesión pausada. El estado está guardado.[/yellow]")
            console.print(f"[dim]Reinicia y selecciona '{project_name}' para continuar.[/dim]")
            sys.exit(0)

        except Exception:
            idata = get_interrupt_data(graph, config)
            if not idata:
                snapshot = graph.get_state(config)
                if not snapshot or not snapshot.tasks:
                    console.print("\n[yellow]Sesión pausada. Estado guardado.[/yellow]")
                    sys.exit(0)
                idata = {}

            msg = idata.get("message", "\n⏸  Esperando instrucción:")
            console.print(Panel(msg, border_style="yellow", title="⏸  HITL"))
            console.print(
                "[dim]Comandos: aprobar | continuar | finalizar | snapshot | restaurar | "
                "bloquear <ruta> | desbloquear <ruta> | ver proyecto | ver plan | "
                "abrir <ruta> | ver impacto <desc> | <instrucción libre>[/dim]"
            )

            user_input = Prompt.ask("[bold yellow]>[/bold yellow]")
            current_input = Command(resume=user_input)

if __name__ == "__main__":
    run()
