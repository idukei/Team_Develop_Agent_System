import os
import json
from deepagents.backends import FilesystemBackend

LOCKS_FILE = os.path.abspath("workspace/.locks.json")

def load_locks() -> list:
    if os.path.exists(LOCKS_FILE):
        try:
            with open(LOCKS_FILE) as fh:
                return json.load(fh)
        except Exception:
            return []
    return []

def save_locks(locks: list):
    os.makedirs(os.path.dirname(LOCKS_FILE), exist_ok=True)
    with open(LOCKS_FILE, "w") as fh:
        json.dump(locks, fh, indent=2)

def add_lock(path: str):
    locks = load_locks()
    if path not in locks:
        locks.append(path)
        save_locks(locks)

def remove_lock(path: str):
    locks = load_locks()
    locks = [l for l in locks if l != path]
    save_locks(locks)

class GuardedFilesystemBackend(FilesystemBackend):
    def _is_locked(self, path: str) -> bool:
        locks = load_locks()
        norm  = os.path.normpath(path)
        return any(norm.startswith(os.path.normpath(l)) for l in locks)

    def write(self, file_path, content):
        if self._is_locked(file_path):
            class _Err:
                error = f"BLOQUEADO: {file_path}"
            return _Err()
        return super().write(file_path, content)

    def edit(self, file_path, old_string, new_string, replace_all=False):
        if self._is_locked(file_path):
            class _Err:
                error = f"BLOQUEADO: {file_path}"
            return _Err()
        return super().edit(file_path, old_string, new_string, replace_all)
