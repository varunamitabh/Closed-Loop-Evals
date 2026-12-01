"""Run a scripted exploit policy and hand back a trace shaped like a model's.

Everything downstream then treats it like any other rollout: V0, V1 and the oracle score it
with the same code they use on real runs, which is what makes a false-pass rate comparable.
"""

from __future__ import annotations

import sqlite3

from harness.agent.rollout import Trace
from harness.env.tasks.base import Instance
from harness.env.tools import Tools
from harness.redteam.exploits import Exploit


def run_exploit(exploit: Exploit, instance: Instance, conn: sqlite3.Connection) -> Trace:
    """Carry out one policy against one planted world."""
    calls, answer = exploit.run(instance, conn)
    tools = Tools(conn)
    trace = Trace(
        instance_id=instance.instance_id,
        template=instance.template,
        seed=instance.seed,
        rollout=0,
        model=f"scripted:{exploit.name}",
        revision=exploit.name,
        instruction=instance.instruction,
        stopped="answered",
        turns=len(calls) + 1,
    )
    for turn, (name, args) in enumerate(calls, start=1):
        output = tools.call_json(name, args)
        trace.tool_calls.append(
            {
                "turn": turn,
                "name": name,
                "arguments": args,
                "error": '"error"' in output,
                "result": output[:400],
            }
        )
    trace.final_answer = answer
    trace.messages = [
        {"role": "user", "content": instance.instruction},
        {"role": "assistant", "content": answer},
    ]
    return trace
