import os
from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from deepagents.backends import LocalShellBackend, FilesystemBackend

load_dotenv()

FIREWORKS_API_KEY  = os.environ.get("FIREWORKS_API_KEY", "")
FIREWORKS_BASE_URL = "https://api.fireworks.ai/inference/v1"

_main_llm  = None
_coder_llm = None


def get_main_llm():
    global _main_llm
    if _main_llm is None:
        from tools.cost_tracker import get_cost_tracker
        _main_llm = ChatOpenAI(
            model="accounts/fireworks/models/llama4-maverick-instruct-basic",
            base_url=FIREWORKS_BASE_URL,
            api_key=FIREWORKS_API_KEY,
            temperature=0.2,
            max_tokens=8192,
            callbacks=[get_cost_tracker()],
        )
    return _main_llm


def get_coder_llm():
    global _coder_llm
    if _coder_llm is None:
        from tools.cost_tracker import get_cost_tracker
        _coder_llm = ChatOpenAI(
            model="accounts/fireworks/models/qwen3-235b-a22b",
            base_url=FIREWORKS_BASE_URL,
            api_key=FIREWORKS_API_KEY,
            temperature=0.05,
            max_tokens=16384,
            callbacks=[get_cost_tracker()],
        )
    return _coder_llm

def get_shell_backend(workspace_dir: str) -> LocalShellBackend:
    return LocalShellBackend(
        root_dir=workspace_dir,
        env={
            "PATH": "/usr/local/bin:/usr/bin:/bin",
            "HOME": os.environ.get("HOME", "/root"),
        },
        inherit_env=True,
        timeout=300,
        max_output_bytes=200_000,
    )

def get_fs_backend(workspace_dir: str) -> FilesystemBackend:
    return FilesystemBackend(root_dir=workspace_dir, virtual_mode=False)

def get_rag_paths(workspace_dir: str) -> dict:
    rag_base = os.path.join(workspace_dir, ".rag")
    return {
        "docs_index":   os.path.join(rag_base, "docs_index"),
        "code_index":   os.path.join(rag_base, "code_index"),
        "memory_index": os.path.join(rag_base, "memory_index"),
    }

INPUTS_DIR   = os.path.abspath("./inputs/project_docs")
EXTRA_PROMPT = os.path.abspath("./inputs/extra_prompt.txt")
SESSIONS_DIR = os.path.abspath("./sessions")
