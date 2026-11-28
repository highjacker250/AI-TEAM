#!/usr/bin/env python3
"""Test the task runner"""

import os
import sys
sys.path.insert(0, '/data/data/com.termux/files/home/AI-TEAM')

# Remove any leftover lock files
for f in ['/data/data/com.termux/files/home/AI-TEAM/.task_runner.lock',
          '/data/data/com.termux/files/home/AI-TEAM/.task_runner.pid']:
    try:
        os.unlink(f)
    except:
        pass

from task_runner import TaskRunner, acquire_runner_lock
from providers import get_agent_provider

# Test acquire_runner_lock
result = acquire_runner_lock()
print('acquire_runner_lock result:', result)

# Create runner
runner = TaskRunner()
runner.start()
print('Runner running:', runner.running)
print('Worker thread:', runner.worker_thread)
print('Worker alive:', runner.worker_thread.is_alive() if runner.worker_thread else 'None')

# Check queue
print('Queue size:', runner.task_queue.qsize())

# Try submitting a task
assignment = get_agent_provider('pixel')
print('Pixel assignment:', assignment)

# Submit task
success = runner.submit_task(6, 'General', 'pixel')
print('Submit task success:', success)
print('Queue size after submit:', runner.task_queue.qsize())

# Wait a bit
import time
time.sleep(5)

print('Queue size after wait:', runner.task_queue.qsize())
print('Current context:', runner.current_context)

# Stop runner
runner.stop()
print('Runner stopped')