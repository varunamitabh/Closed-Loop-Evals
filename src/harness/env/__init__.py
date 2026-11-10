"""The environment: a seeded back-office world, the tools that act on it, and the tasks.

world.py         schema, seeded generator, consistency checks, hash   (built, Phase 1.1)
tool_schemas.py  the 12 tool definitions and an argument validator    (built, Phase 0)
tools.py         the tool implementations; every write is audited     (Phase 1.2)
server.py        the MCP server that exposes the tools                (Phase 1.2)
tasks/           one file per task template                           (Phase 1.3)
"""
