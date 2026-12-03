"""Per-parser MatchSpec front ends.

Each subpackage contains one parser implementation, its grammar, and any
generated or semantic-action modules. Importing this package does not import
any subpackage, so optional parser libraries such as ``lark``, ``tatsu``, and
``pegen`` are only required when their parser is used.
"""
