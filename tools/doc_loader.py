import os

SUPPORTED_EXT = {".md", ".txt", ".yaml", ".yml", ".json", ".toml", ".rst", ".py"}

def load_project_docs(inputs_dir: str = None) -> str:
    if inputs_dir is None:
        inputs_dir = os.path.abspath("./inputs/project_docs")
    if not os.path.isdir(inputs_dir):
        return "(Sin documentación cargada)"
    chunks = []
    for root, _, files in os.walk(inputs_dir):
        for fname in sorted(files):
            ext = os.path.splitext(fname)[1].lower()
            if ext not in SUPPORTED_EXT:
                continue
            fpath = os.path.join(root, fname)
            rel   = os.path.relpath(fpath, inputs_dir)
            try:
                with open(fpath, "r", encoding="utf-8", errors="replace") as f:
                    content = f.read()
                chunks.append(f"## FILE: {rel}\n\n{content}\n")
            except Exception as e:
                chunks.append(f"## FILE: {rel}\n\n[Error: {e}]\n")
    return "\n---\n".join(chunks) if chunks else "(Sin documentación cargada)"
