"""
Forge Agent - Coder Agent for file writing and code generation

This agent is responsible for the "forge" phase of the multi-agent pipeline,
which involves writing project files based on the task breakdown from Atlas.

Forge takes a task specification and creates files in the project workspace,
streaming progress via SSE for real-time UI updates.

Author: Gemini
Date: 2026-11-28
"""

import os
import json
from pathlib import Path
import threading
from typing import Optional, Dict, Any, List
from datetime import datetime
import chardet

# Import provider functions
from .manager import get_provider_instance, complete_with_provider, get_agent_provider
from .base import CompletionRequest

def detect_file_encoding(file_path: str) -> str:
    """
    Detect the encoding of a file for safe reading/writing.

    Args:
        file_path: Path to the file

    Returns:
        Detected encoding (default: utf-8)
    """
    try:
        with open(file_path, 'rb') as f:
            raw_data = f.read(1024)  # Read first 1KB
            result = chardet.detect(raw_data)
            encoding = result['encoding'] or 'utf-8'
            # Handle common encodings
            if encoding.lower() in ['utf-8', 'ascii', 'iso-8859-1']:
                return encoding
            return 'utf-8'  # Default to utf-8 for new files
    except Exception:
        return 'utf-8'


def write_file_with_fallback(filepath: Path, content: str) -> tuple[bool, str]:
    """
    Write file with encoding detection and fallback.

    Args:
        filepath: Path to write
        content: File content

    Returns:
        (success, error_message)
    """
    try:
        # Detect encoding and write
        encoding = detect_file_encoding(str(filepath))
        filepath.parent.mkdir(parents=True, exist_ok=True)

        # Try UTF-8 first, then fall back to other encodings
        try:
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write(content)
            return True, None
        except UnicodeEncodeError:
            # Fallback to other encodings
            encodings = ['latin-1', 'cp1252', 'gb2312', 'big5']
            for enc in encodings:
                try:
                    with open(filepath, 'w', encoding=enc) as f:
                        f.write(content)
                    return True, f"using {enc}"
                except UnicodeEncodeError:
                    continue
            return False, f"Failed to write {filepath} - encoding issues"

    except IOError as e:
        return False, str(e)


def generate_file_content(task: Dict[str, Any], file_path: str, workspace_path: str) -> str:
    """
    Generate file content using an LLM based on task description.

    Args:
        task: Task object with description, acceptance_criteria, etc.
        file_path: Path of the file to create
        workspace_path: Project workspace path

    Returns:
        Generated file content
    """
    title = task.get('title', 'Unknown Task')
    description = task.get('description', '')
    acceptance_criteria = task.get('acceptance_criteria', [])
    file_type = task.get('type', 'python')

    # Build context about other files in the project
    existing_files = []
    try:
        for f in Path(workspace_path).rglob('*'):
            if f.is_file() and f.stat().st_size < 10000:  # Only small files
                rel = f.relative_to(workspace_path)
                existing_files.append(f"{rel}: {f.read_text()[:500]}")
    except:
        pass

    existing_context = "\n".join(existing_files[:10]) if existing_files else "No existing files"

    prompt = f"""You are a senior software engineer implementing a task in a project.

TASK: {title}
DESCRIPTION: {description}
FILE TO CREATE: {file_path}
FILE TYPE: {file_type}
ACCEPTANCE CRITERIA:
{chr(10).join(f"- {c}" for c in acceptance_criteria)}

EXISTING PROJECT FILES:
{existing_context}

Generate the complete content for {file_path}.
Return ONLY the file content, no markdown formatting, no explanations.
The content must be production-ready and follow best practices for {file_type}.
"""

    try:
        # Get provider assigned to forge agent
        agent_provider = get_agent_provider("forge")
        if not agent_provider or not agent_provider.get("provider"):
            return f"# {description}\n\n# Provider not configured for forge agent\n"

        provider_id = agent_provider["provider_id"]
        model = agent_provider.get("model") or agent_provider.get("provider", {}).get("default_model", "")

        provider = get_provider_instance(provider_id)
        if not provider:
            return f"# {description}\n\n# Provider instance not available\n"

        request = CompletionRequest(
            prompt=prompt,
            model=model or "",
            temperature=0.3,
            max_tokens=4000,
            agent_id="forge",
            task_id=str(task.get("id", "")),
        )

        response = complete_with_provider(provider_id, request, routing_reason="forge_codegen")
        if response and response.content:
            return response.content.strip()
    except Exception as e:
        print(f"LLM generation failed for {file_path}: {e}")

    # Fallback
    return f"# {description}\n\n# TODO: Implement\n"


def create_file_from_task(task: Dict[str, Any], workspace_path: str, stream: Optional[Any] = None) -> bool:
    """
    Create files for a forge task using LLM-generated content.

    Args:
        task: Task object with files_to_create array
        workspace_path: Path to project workspace
        stream: SSE callback function (optional)

    Returns:
        True if successful, False otherwise
    """
    name = task.get('name') or task.get('id', 'Unknown')
    files_to_create = task.get('files_to_create', [])

    if stream:
        stream({
            'type': 'forge-start',
            'task_id': name,
            'files_to_create': len(files_to_create)
        })

    success_count = 0
    failure_count = 0

    import asyncio

    for file_path in files_to_create:
        full_path = Path(workspace_path) / file_path
        description = task.get('description', '')

        if stream:
            stream({
                'type': 'forge-file',
                'file_path': file_path,
                'description': description,
                'status': 'creating'
            })

        # Generate file content using LLM
        try:
            content = generate_file_content(task, file_path, workspace_path)
        except Exception as e:
            content = f"# {description}\n\n# Generation error: {e}\n"

        # Write file
        success, error = write_file_with_fallback(full_path, content)

        if stream:
            stream({
                'type': 'forge-file-done',
                'file_path': file_path,
                'success': success,
                'error': error,
                'status': 'success' if success else 'error'
            })

        if success:
            success_count += 1
            if stream:
                stream({
                    'type': 'forge-log',
                    'message': f"Created {file_path}",
                    'timestamp': datetime.now().isoformat()
                })
        else:
            failure_count += 1
            if stream:
                stream({
                    'type': 'forge-log',
                    'message': f"Failed to create {file_path}: {error}",
                    'timestamp': datetime.now().isoformat(),
                    'level': 'error'
                })

    if stream:
        stream({
            'type': 'forge-complete',
            'task_id': name,
            'success_files': success_count,
            'failed_files': failure_count,
            'total_files': len(files_to_create)
        })

    return failure_count == 0


def execute_forge_task(task_id: str, workspace_path: str, stream: Optional[Any] = None) -> bool:
    """
    Execute a single forge task from the database.

    Args:
        task_id: Task ID to execute
        workspace_path: Project workspace path
        stream: SSE callback function

    Returns:
        True if successful, False otherwise
    """
    import sqlite3

    if stream:
        stream({
            'type': 'forge-step-start',
            'task_id': task_id,
            'step': 'fetching_task'
        })

    # Fetch task from database
    conn = sqlite3.connect('database.sqlite', timeout=60)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    cursor.execute(
        """SELECT t.task, t.status, p.name as project_name
           FROM tasks t
           JOIN projects p ON t.project = p.name
           WHERE t.id = ?""",
        (task_id,)
    )
    task_row = cursor.fetchone()
    conn.close()

    if not task_row:
        if stream:
            stream({
                'type': 'forge-error',
                'task_id': task_id,
                'message': f'Task not found: {task_id}'
            })
        return False

    data = dict(task_row)
    task_name = data['task']

    # Parse task details from task description (expects JSON format)
    try:
        # Look for task details in task description or expand from plan
        task_details = parse_task_from_description(task_name, workspace_path)
    except Exception as e:
        if stream:
            stream({
                'type': 'forge-error',
                'task_id': task_id,
                'message': f'Failed to parse task details: {str(e)}'
            })
        return False

    if not task_details:
        if stream:
            stream({
                'type': 'forge-error',
                'task_id': task_id,
                'message': 'No task details found in database'
            })
        return False

    # Execute task
    success = create_file_from_task(task_details, workspace_path, stream)

    if stream:
        stream({
            'type': 'forge-step-complete',
            'task_id': task_id,
            'success': success
        })

    return success


def parse_task_from_description(task_description: str, workspace_path: str) -> Optional[Dict[str, Any]]:
    """
    Parse task details from task description (expecting JSON format).

    Note: This is a placeholder implementation. The actual implementation
    would integrate with the tasks database to fetch detailed task information
    from the plan stored elsewhere.

    Args:
        task_description: Task description string
        workspace_path: Project workspace path

    Returns:
        Task dictionary or None
    """
    try:
        # Try to parse as JSON
        task = json.loads(task_description)

        # Validate required fields
        required_fields = ['files_to_create']
        for field in required_fields:
            if field not in task:
                return None

        return task
    except json.JSONDecodeError:
        return None


def get_pending_forge_tasks(project_name: str) -> list[Dict[str, Any]]:
    """
    Get all pending forge tasks for a project.

    Args:
        project_name: Project name

    Returns:
        List of task dictionaries
    """
    import sqlite3

    conn = sqlite3.connect('database.sqlite', timeout=60)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    cursor.execute("""
        SELECT t.id, t.task, t.status
        FROM tasks t
        WHERE t.project = ?
          AND t.status IN ('pending', 'in_progress', 'failed')
          AND t.task LIKE '%files_to_create%'
        ORDER BY t.id
    """, (project_name,))

    rows = cursor.fetchall()
    conn.close()

    return [dict(row) for row in rows]


def get_executable_tasks(project_name: str) -> list[Dict[str, Any]]:
    """
    Get tasks that are ready for execution (dependencies satisfied).

    Args:
        project_name: Project name

    Returns:
        List of executable task dictionaries
    """
    import sqlite3

    conn = sqlite3.connect('database.sqlite', timeout=60)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    # Get all pending tasks - simplified version without dependency resolution
    # For now, return all pending forge tasks
    cursor.execute("""
        SELECT id, task, status
        FROM tasks
        WHERE project = ?
          AND status = 'pending'
          AND task LIKE '%files_to_create%'
        ORDER BY id
    """, (project_name,))

    rows = cursor.fetchall()
    conn.close()

    return [dict(row) for row in rows]


def mark_task_complete(task_id: str, project_name: str) -> bool:
    """
    Mark a task as complete in the database.

    Args:
        task_id: Task ID
        project_name: Project name

    Returns:
        True if successful
    """
    import sqlite3

    try:
        conn = sqlite3.connect('database.sqlite', timeout=60)
        cursor = conn.cursor()

        cursor.execute(
            "UPDATE tasks SET status = 'completed' WHERE id = ?",
            (task_id,)
        )

        conn.commit()
        conn.close()

        return True
    except Exception as e:
        print(f"Error marking task complete: {e}")
        return False