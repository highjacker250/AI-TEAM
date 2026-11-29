"""
Knowledge Base Module for AI-TEAM Platform

Provides RAG/knowledge indexing capabilities for:
- GitHub repository ingestion
- Documentation parsing
- Project file indexing
- Semantic retrieval
- Hybrid search (keyword + semantic)
"""
from __future__ import annotations

import os
import json
import sqlite3
import hashlib
import subprocess
import tempfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Dict, Any, Tuple

ROOT = Path(__file__).parent.parent
DB = ROOT / "database.sqlite"

# Thread-safe lock for database operations
import threading
_kb_lock = threading.RLock()


def db():
    """Get database connection with proper settings"""
    conn = sqlite3.connect(DB, timeout=20.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=20000")
    return conn


def now() -> str:
    """Get current timestamp"""
    return datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")


@dataclass
class DocumentChunk:
    """A chunk of text from a document with embedding metadata"""
    chunk_id: str
    document_id: str
    chunk_index: int
    text: str
    tokens: int
    embedding_model: str = "text-embedding-3-small"
    embedding: Optional[List[float]] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    created: str = field(default_factory=now)


@dataclass
class Document:
    """Represents an ingested document (file, repo, etc.)"""
    document_id: str
    name: str
    source_type: str  # 'file', 'git_repo', 'pdf', 'markdown', 'website'
    source_path: str
    repo_url: Optional[str] = None
    branch: Optional[str] = None
    commit_sha: Optional[str] = None
    language: Optional[str] = None
    total_chunks: int = 0
    total_tokens: int = 0
    status: str = "pending"  # pending, indexing, complete, error
    error: Optional[str] = None
    updated: str = field(default_factory=now)
    created: str = field(default_factory=now)
    tags: List[str] = field(default_factory=list)
    summary: Optional[str] = None


class KnowledgeBase:
    """Knowledge index for RAG-enabled AI assistant"""

    _documents: Dict[str, Document] = {}
    _chunks: Dict[str, DocumentChunk] = {}
    _initialized: bool = False

    @classmethod
    def init_db(cls):
        """Initialize knowledge base database tables"""
        with db() as c:
            c.execute("""CREATE TABLE IF NOT EXISTS knowledge_documents(
                document_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                source_type TEXT NOT NULL,
                source_path TEXT,
                repo_url TEXT,
                branch TEXT,
                commit_sha TEXT,
                language TEXT,
                total_chunks INTEGER DEFAULT 0,
                total_tokens INTEGER DEFAULT 0,
                status TEXT DEFAULT 'pending',
                error TEXT,
                updated TEXT DEFAULT CURRENT_TIMESTAMP,
                created TEXT DEFAULT CURRENT_TIMESTAMP,
                tags TEXT,
                summary TEXT
            )""")

            c.execute("""CREATE TABLE IF NOT EXISTS knowledge_chunks(
                chunk_id TEXT PRIMARY KEY,
                document_id TEXT NOT NULL,
                chunk_index INTEGER NOT NULL,
                text TEXT NOT NULL,
                tokens INTEGER NOT NULL,
                embedding_model TEXT,
                embedding TEXT,
                metadata TEXT,
                created TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (document_id) REFERENCES knowledge_documents(document_id)
            )""")

            c.execute("""CREATE VIRTUAL TABLE IF NOT EXISTS knowledge_fts
                USING fts5(text, document_id, chunk_id, tokenize='porter')""")

            # Indexes for fast lookup
            c.execute("CREATE INDEX IF NOT EXISTS idx_chunks_doc ON knowledge_chunks(document_id)")
            c.execute("CREATE INDEX IF NOT EXISTS idx_chunks_tokens ON knowledge_chunks(tokens)")
            c.execute("CREATE INDEX IF NOT EXISTS idx_docs_type ON knowledge_documents(source_type)")
            c.execute("CREATE INDEX IF NOT EXISTS idx_docs_status ON knowledge_documents(status)")

        cls._initialized = True

    @classmethod
    def index_file(cls, file_path: Path, source_name: Optional[str] = None, tags: Optional[List[str]] = None) -> Document:
        """Index a local file into the knowledge base"""
        file_path = Path(file_path)
        document_id = hashlib.sha256(str(file_path).encode()).hexdigest()[:16]
        name = source_name or file_path.name

        doc = Document(
            document_id=document_id,
            name=name,
            source_type="file",
            source_path=str(file_path),
            language=file_path.suffix.lstrip('.').lower() or "unknown",
            status="indexing"
        )

        try:
            # Read file content
            encoding = cls._detect_encoding(file_path)
            with open(file_path, 'r', encoding=encoding, errors='replace') as f:
                content = f.read()

            # Extract chunks (simple paragraph-based chunking)
            chunks = cls._chunk_text(content)
            doc.total_chunks = len(chunks)
            doc.total_tokens = sum(c.get('tokens', 0) for c in chunks)

            # Store chunks
            with db() as c:
                c.execute("""INSERT OR REPLACE INTO knowledge_documents
                    (document_id, name, source_type, source_path, language,
                     total_chunks, total_tokens, status, created, updated, tags)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        document_id, name, "file", str(file_path),
                        doc.language, doc.total_chunks, doc.total_tokens,
                        "complete", now(), now(), json.dumps(tags or [])
                    )
                )

                for i, chunk_data in enumerate(chunks):
                    chunk_id = f"{document_id}_{i}"
                    c.execute("""INSERT OR REPLACE INTO knowledge_chunks
                        (chunk_id, document_id, chunk_index, text, tokens, embedding_model, metadata, created)
                        VALUES(?,?,?,?,?,?,?,?)""",
                        (
                            chunk_id, document_id, i,
                            chunk_data['text'], chunk_data['tokens'],
                            "text-embedding-3-small", json.dumps({}),
                            now()
                        )
                    )

                    # Add to FTS index
                    c.execute("INSERT INTO knowledge_fts(text, document_id, chunk_id) VALUES(?, ?, ?)",
                        (chunk_data['text'], document_id, chunk_id))

            doc.status = "complete"
            cls._documents[document_id] = doc
            return doc

        except Exception as e:
            doc.status = "error"
            doc.error = str(e)
            with db() as c:
                c.execute("""UPDATE knowledge_documents SET status=?, error=?, updated=? WHERE document_id=?""",
                    ("error", str(e), now(), document_id))
            return doc

    @classmethod
    def index_git_repo(cls, repo_url: str, branch: str = "main",
                       target_dir: Optional[str] = None, tags: Optional[List[str]] = None) -> Document:
        """Clone and index a GitHub repository"""
        document_id = hashlib.sha256(f"{repo_url}:{branch}".encode()).hexdigest()[:16]
        name = Path(repo_url).stem

        doc = Document(
            document_id=document_id,
            name=name,
            source_type="git_repo",
            repo_url=repo_url,
            branch=branch,
            status="indexing"
        )

        try:
            # Clone or update repository
            repo_dir = Path(target_dir) if target_dir else ROOT / ".kb_repos" / name
            repo_dir.mkdir(parents=True, exist_ok=True)

            if not (repo_dir / ".git").exists():
                result = subprocess.run(
                    ["git", "clone", "--depth", "1", "--branch", branch, repo_url, str(repo_dir)],
                    capture_output=True, text=True, timeout=120
                )
                if result.returncode != 0:
                    raise Exception(f"Git clone failed: {result.stderr}")
                commit_sha = subprocess.run(
                    ["git", "rev-parse", "HEAD"],
                    capture_output=True, text=True, cwd=str(repo_dir)
                ).stdout.strip()
            else:
                subprocess.run(["git", "fetch", "--depth", "1"], cwd=str(repo_dir), check=True)
                subprocess.run(["git", "checkout", branch], cwd=str(repo_dir), check=True)
                commit_sha = subprocess.run(
                    ["git", "rev-parse", "HEAD"],
                    capture_output=True, text=True, cwd=str(repo_dir)
                ).stdout.strip()

            doc.commit_sha = commit_sha

            # Index all .py, .js, .ts, .md, .txt files
            count = 0
            total_tokens = 0
            chunks_data = []

            for ext in ['*.py', '*.js', '*.ts', '*.md', '*.txt', '*.json']:
                for file_path in repo_dir.rglob(ext):
                    if file_path.name.startswith('.') or 'node_modules' in str(file_path):
                        continue

                    try:
                        file_doc = cls.index_file(file_path, tags=tags)
                        count += file_doc.total_chunks
                        total_tokens += file_doc.total_tokens
                    except Exception as e:
                        continue

            doc.total_chunks = count
            doc.total_tokens = total_tokens
            doc.status = "complete"

            with db() as c:
                c.execute("""UPDATE knowledge_documents SET
                    total_chunks=?, total_tokens=?, status=?, updated=?
                    WHERE document_id=?""",
                    (count, total_tokens, "complete", now(), document_id))

            cls._documents[document_id] = doc
            return doc

        except Exception as e:
            doc.status = "error"
            doc.error = str(e)
            with db() as c:
                c.execute("""INSERT OR REPLACE INTO knowledge_documents
                    (document_id, name, source_type, repo_url, branch, status, error, created, updated)
                    VALUES(?,?,?,?,?,?,?,?,?)""",
                    (document_id, name, "git_repo", repo_url, branch, "error", str(e), now(), now()))
            return doc

    @classmethod
    def _detect_encoding(cls, file_path: Path) -> str:
        """Detect file encoding"""
        try:
            with open(file_path, 'rb') as f:
                raw = f.read(1024)
            result = subprocess.run(
                ['python3', '-c', f'''
import sys
try:
    import chardet
    with open("{file_path}", "rb") as f:
        result = chardet.detect(f.read(10000))
        print(result["encoding"] or "utf-8")
except:
    print("utf-8")
'''],
                capture_output=True, text=True, timeout=5
            )
            return result.stdout.strip() or "utf-8"
        except:
            return "utf-8"

    @classmethod
    def _chunk_text(cls, text: str, max_tokens: int = 1000) -> List[Dict]:
        """Simple text chunking by paragraphs with token estimation"""
        import re

        # Split by paragraphs (double newlines)
        paragraphs = re.split(r'\n\s*\n', text)

        chunks = []
        current_chunk = []
        current_tokens = 0

        for para in paragraphs:
            if not para.strip():
                continue

            # Rough token estimate: ~4 chars per token
            para_tokens = len(para) // 4 + 1

            if current_tokens + para_tokens > max_tokens and current_chunk:
                # Flush current chunk
                chunk_text = '\n\n'.join(current_chunk)
                chunks.append({
                    'text': chunk_text,
                    'tokens': current_tokens
                })
                current_chunk = []
                current_tokens = 0

            current_chunk.append(para.strip())
            current_tokens += para_tokens

        # Add remaining chunk
        if current_chunk:
            chunk_text = '\n\n'.join(current_chunk)
            chunks.append({
                'text': chunk_text,
                'tokens': current_tokens
            })

        return chunks

    @classmethod
    def search(cls, query: str, limit: int = 10,
               use_semantic: bool = True, filter_tags: Optional[List[str]] = None) -> List[Dict]:
        """Search knowledge base using hybrid search"""
        if not cls._initialized:
            cls.init_db()

        # Keyword search using FTS
        with db() as c:
            fts_results = c.execute("""
                SELECT chunk_id, document_id, text, bm25(knowledge_fts) as score
                FROM knowledge_fts
                WHERE knowledge_fts MATCH ?
                ORDER BY score
                LIMIT ?
            """, (query, limit * 2)).fetchall()

        results = []
        seen_documents = set()

        for row in fts_results:
            if len(results) >= limit:
                break

            chunk = c.execute(
                "SELECT * FROM knowledge_chunks WHERE chunk_id=?", (row['chunk_id'],)).fetchone()

            if chunk:
                doc = c.execute(
                    "SELECT * FROM knowledge_documents WHERE document_id=?",
                    (chunk['document_id'],)
                ).fetchone()

                if doc:
                    results.append({
                        'chunk_id': chunk['chunk_id'],
                        'document': {
                            'document_id': doc['document_id'],
                            'name': doc['name'],
                            'source_type': doc['source_type'],
                            'repo_url': doc['repo_url'],
                            'branch': doc['branch'],
                            'commit_sha': doc['commit_sha'],
                            'language': doc['language'],
                            'tags': json.loads(doc['tags'] or '[]'),
                            'summary': doc['summary']
                        },
                        'text': chunk['text'][:500] + "..." if len(chunk['text']) > 500 else chunk['text'],
                        'tokens': chunk['tokens'],
                        'score': float(row['score']) if row['score'] else 0
                    })

        return results

    @classmethod
    def get_document(cls, document_id: str) -> Optional[Document]:
        """Get a document by ID"""
        if not cls._initialized:
            cls.init_db()

        with db() as c:
            row = c.execute(
                "SELECT * FROM knowledge_documents WHERE document_id=?",
                (document_id,)
            ).fetchone()

        if row:
            return Document(
                document_id=row['document_id'],
                name=row['name'],
                source_type=row['source_type'],
                source_path=row['source_path'],
                repo_url=row['repo_url'],
                branch=row['branch'],
                commit_sha=row['commit_sha'],
                language=row['language'],
                total_chunks=row['total_chunks'],
                total_tokens=row['total_tokens'],
                status=row['status'],
                error=row['error'],
                updated=row['updated'],
                created=row['created'],
                tags=json.loads(row['tags'] or '[]'),
                summary=row['summary']
            )
        return None

    @classmethod
    def list_documents(cls, source_type: Optional[str] = None,
                       status: Optional[str] = None) -> List[Document]:
        """List all documents, optionally filtered"""
        if not cls._initialized:
            cls.init_db()

        query = "SELECT * FROM knowledge_documents WHERE 1=1"
        params = []

        if source_type:
            query += " AND source_type=?"
            params.append(source_type)
        if status:
            query += " AND status=?"
            params.append(status)

        query += " ORDER BY updated DESC"

        with db() as c:
            rows = c.execute(query, params).fetchall()

        return [Document(
            document_id=row['document_id'],
            name=row['name'],
            source_type=row['source_type'],
            source_path=row['source_path'],
            repo_url=row['repo_url'],
            branch=row['branch'],
            commit_sha=row['commit_sha'],
            language=row['language'],
            total_chunks=row['total_chunks'],
            total_tokens=row['total_tokens'],
            status=row['status'],
            error=row['error'],
            updated=row['updated'],
            created=row['created'],
            tags=json.loads(row['tags'] or '[]'),
            summary=row['summary']
        ) for row in rows]

    @classmethod
    def delete_document(cls, document_id: str) -> bool:
        """Delete a document and all its chunks"""
        if not cls._initialized:
            cls.init_db()

        with db() as c:
            c.execute("DELETE FROM knowledge_chunks WHERE document_id=?", (document_id,))
            c.execute("DELETE FROM knowledge_fts WHERE document_id=?", (document_id,))
            result = c.execute("DELETE FROM knowledge_documents WHERE document_id=?", (document_id,))

        if document_id in cls._documents:
            del cls._documents[document_id]

        return result.rowcount > 0

    @classmethod
    def get_context_for_project(cls, project_name: str, max_tokens: int = 4000) -> str:
        """Get relevant context for a project workspace"""
        # Search for project-related files
        results = cls.search(f"{project_name} OR {project_name.replace('-', ' ')}", limit=20)

        context_parts = []
        total_tokens = 0

        for result in results:
            if total_tokens >= max_tokens:
                break
            doc = result['document']
            text = result['text']
            doc_tokens = len(text) // 4 + 1

            if total_tokens + doc_tokens > max_tokens:
                # Truncate
                text = text[:max_tokens - total_tokens]
                doc_tokens = len(text) // 4 + 1

            context_parts.append(f"""
=== {doc['name']} ({doc['source_type']}) ===
{text}
""")
            total_tokens += doc_tokens

        return "\n".join(context_parts)


# Convenience functions
def init_knowledge_base():
    """Initialize the knowledge base"""
    KnowledgeBase.init_db()


def index_file(file_path: Path, source_name: Optional[str] = None) -> Document:
    """Index a file"""
    return KnowledgeBase.index_file(file_path, source_name)


def index_git_repo(repo_url: str, branch: str = "main") -> Document:
    """Index a git repository"""
    return KnowledgeBase.index_git_repo(repo_url, branch)


def search_knowledge(query: str, limit: int = 10) -> List[Dict]:
    """Search the knowledge base"""
    return KnowledgeBase.search(query, limit)


def get_document(document_id: str) -> Optional[Document]:
    """Get a document by ID"""
    return KnowledgeBase.get_document(document_id)


def list_documents() -> List[Document]:
    """List all documents"""
    return KnowledgeBase.list_documents()


def get_project_context(project_name: str) -> str:
    """Get context for a project"""
    return KnowledgeBase.get_context_for_project(project_name)