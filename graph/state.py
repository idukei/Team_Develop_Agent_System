from typing import TypedDict, List, Optional, Annotated
from langgraph.graph.message import add_messages

class ProjectPhase(TypedDict):
    phase_number: int
    title: str
    tasks: List[str]
    status: str

class DevFrameworkState(TypedDict):
    messages:            Annotated[list, add_messages]
    raw_docs:            str
    extra_prompt:        str
    project_summary:     str
    phases:              List[ProjectPhase]
    total_phases:        int
    current_phase_index: int
    hitl_action:         Optional[str]
    hitl_user_prompt:    Optional[str]
    workspace_path:      str
    phase_output_log:    str
    locked_paths:        List[str]
    last_snapshot:       Optional[str]
    project_name:        str
    thread_id:           str
