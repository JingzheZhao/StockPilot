"""Agent evaluation for the read-only Muse MCP server.

An LLM agent answers fixed questions by calling the server's tools against
fixed snapshots, and each run is graded on tool choice, arguments and whether
the answer matches the data. See evals/agent/README.md.
"""
