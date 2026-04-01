import os
import logging
from langchain_community.vectorstores import FAISS
from langchain_community.document_loaders import DirectoryLoader, TextLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_core.documents import Document
from tenacity import retry, stop_after_attempt, wait_exponential

_embeddings = None

def get_embeddings() -> HuggingFaceEmbeddings:
    global _embeddings
    if _embeddings is None:
        _embeddings = HuggingFaceEmbeddings(
            model_name="sentence-transformers/all-MiniLM-L6-v2",
            model_kwargs={"device": "cpu"},
            encode_kwargs={"normalize_embeddings": True},
        )
    return _embeddings

@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=1, max=10), reraise=True)
def _faiss_from_documents(docs, embeddings):
    return FAISS.from_documents(docs, embeddings)


@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=1, max=10), reraise=True)
def _similarity_search(vs, query: str, k: int):
    return vs.similarity_search(query, k=k)


def _split_text(text: str, source: str, chunk_size: int, overlap: int) -> list[Document]:
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=overlap,
        add_start_index=True,
    )
    docs = splitter.create_documents([text], metadatas=[{"source": source}])
    return docs

def build_docs_index(inputs_dir: str, index_path: str) -> FAISS:
    supported = {".md", ".txt", ".yaml", ".yml", ".json", ".toml", ".rst", ".py"}
    all_docs = []
    if os.path.isdir(inputs_dir):
        for root, _, files in os.walk(inputs_dir):
            for fname in sorted(files):
                if os.path.splitext(fname)[1].lower() not in supported:
                    continue
                fpath = os.path.join(root, fname)
                rel   = os.path.relpath(fpath, inputs_dir)
                try:
                    content = open(fpath, encoding="utf-8", errors="replace").read()
                    all_docs.extend(_split_text(content, rel, chunk_size=1000, overlap=200))
                except Exception:
                    pass
    if not all_docs:
        logging.warning("build_docs_index: no documents found in '%s', using placeholder.", inputs_dir)
        all_docs = [Document(page_content="(vacío)", metadata={"source": "empty"})]
    vs = _faiss_from_documents(all_docs, get_embeddings())
    os.makedirs(index_path, exist_ok=True)
    vs.save_local(index_path)
    return vs

def build_code_index(project_dir: str, index_path: str) -> FAISS:
    supported = {".py", ".js", ".ts", ".go", ".java", ".rs", ".cpp",
                 ".c", ".h", ".rb", ".php", ".cs", ".swift", ".kt",
                 ".yaml", ".yml", ".toml", ".json", ".env", ".sh", ".md"}
    all_docs = []
    if os.path.isdir(project_dir):
        for root, _, files in os.walk(project_dir):
            for fname in sorted(files):
                if os.path.splitext(fname)[1].lower() not in supported:
                    continue
                fpath = os.path.join(root, fname)
                rel   = os.path.relpath(fpath, project_dir)
                try:
                    content = open(fpath, encoding="utf-8", errors="replace").read()
                    all_docs.extend(_split_text(content, rel, chunk_size=800, overlap=150))
                except Exception:
                    pass
    if not all_docs:
        all_docs = [Document(page_content="(proyecto vacío)", metadata={"source": "empty"})]
    vs = _faiss_from_documents(all_docs, get_embeddings())
    os.makedirs(index_path, exist_ok=True)
    vs.save_local(index_path)
    return vs

def build_memory_index(memory_dir: str, index_path: str) -> FAISS:
    all_docs = []
    if os.path.isdir(memory_dir):
        for fname in os.listdir(memory_dir):
            if not fname.endswith(".md"):
                continue
            fpath = os.path.join(memory_dir, fname)
            try:
                content = open(fpath, encoding="utf-8", errors="replace").read()
                all_docs.extend(_split_text(content, fname, chunk_size=600, overlap=100))
            except Exception:
                pass
    if not all_docs:
        all_docs = [Document(page_content="(sin memoria)", metadata={"source": "empty"})]
    vs = _faiss_from_documents(all_docs, get_embeddings())
    os.makedirs(index_path, exist_ok=True)
    vs.save_local(index_path)
    return vs

def load_index(index_path: str) -> FAISS | None:
    if not os.path.exists(os.path.join(index_path, "index.faiss")):
        return None
    return FAISS.load_local(index_path, get_embeddings(), allow_dangerous_deserialization=True)

def retrieve(index_path: str, query: str, k: int = 5) -> str:
    vs = load_index(index_path)
    if vs is None:
        return "(índice no disponible)"
    results = _similarity_search(vs, query, k)
    return "\n\n".join(
        f"[{doc.metadata.get('source', '?')}]\n{doc.page_content}"
        for doc in results
    )
