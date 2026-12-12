import re
from typing import Tuple

import sqlglot
from sqlglot import exp


# Strict regex guard rejecting any write, DDL, procedural execution, or exfiltration keywords
FORBIDDEN_SQL_KEYWORDS_RE = re.compile(
    r"\b("
    r"INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|EXEC|EXECUTE|MERGE|CREATE|"
    r"REPLACE|GRANT|REVOKE|CALL|COPY|COMMIT|ROLLBACK|SAVEPOINT|LOCK|"
    r"UNLOCK|ATTACH|DETACH|VACUUM|PRAGMA|BULK|OPENROWSET|OPENDATASOURCE|"
    r"INTO\s+OUTFILE|INTO\s+DUMPFILE|LOAD_FILE|XP_\w+|SP_\w+"
    r")\b",
    re.IGNORECASE,
)

# Strip SQL comments before inspection so attackers can't hide keywords
_LINE_COMMENT_RE = re.compile(r"--[^\n]*")
_BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)


class ReadOnlySQLViolation(ValueError):
    """Raised when a SQL query violates the strictly READ-ONLY policy."""


def validate_read_only_sql(query: str, dialect: str = "postgres") -> Tuple[bool, str]:
    """
    Strictly enforce READ-ONLY SQL execution using both regex keyword guards
    and sqlglot AST verification.
    Only a single SELECT (or WITH ... SELECT) statement is permitted.
    """
    if not query or not query.strip():
        raise ReadOnlySQLViolation("SQL query cannot be empty.")

    stripped = _BLOCK_COMMENT_RE.sub(" ", query)
    stripped = _LINE_COMMENT_RE.sub(" ", stripped).strip()
    stripped_no_trailing_semi = stripped.rstrip(";").strip()

    # Reject stacked multi-statements
    if ";" in stripped_no_trailing_semi:
        raise ReadOnlySQLViolation("Stacked / multi-statement SQL queries are forbidden.")

    # Regex keyword guard
    match = FORBIDDEN_SQL_KEYWORDS_RE.search(stripped_no_trailing_semi)
    if match:
        raise ReadOnlySQLViolation(
            f"Forbidden SQL operation detected: '{match.group(1).upper()}'. Only READ-ONLY SELECT queries are allowed."
        )

    # AST guard via sqlglot
    dialect_map = {
        "mssql": "tsql",
        "sqlserver": "tsql",
        "postgres": "postgres",
        "postgresql": "postgres",
        "mysql": "mysql",
        "mariadb": "mysql",
        "oracle": "oracle",
        "sqlite": "sqlite",
        "odbc": "tsql",
    }
    sg_dialect = dialect_map.get((dialect or "postgres").lower(), "postgres")

    try:
        parsed_statements = sqlglot.parse(stripped_no_trailing_semi, read=sg_dialect)
    except Exception as exc:
        raise ReadOnlySQLViolation(f"SQL syntax could not be verified as read-only: {exc}")

    if len(parsed_statements) != 1 or parsed_statements[0] is None:
        raise ReadOnlySQLViolation("Exactly one SELECT statement must be provided.")

    root = parsed_statements[0]
    allowed_roots = (exp.Select, exp.Union)
    if not isinstance(root, allowed_roots):
        raise ReadOnlySQLViolation(
            f"Only SELECT queries are permitted; got '{type(root).__name__}'."
        )

    # Walk entire AST to guarantee no nested DML/DDL expressions (e.g. writable CTEs)
    forbidden_nodes = (
        exp.Insert,
        exp.Update,
        exp.Delete,
        exp.Drop,
        exp.Alter,
        exp.Create,
        exp.Merge,
        exp.Command,
        exp.Grant,
        exp.Revoke,
        exp.Into,
    )
    for node in root.walk():
        if isinstance(node, forbidden_nodes):
            raise ReadOnlySQLViolation(
                f"Forbidden SQL AST node detected: '{type(node).__name__}'."
            )

    return True, stripped_no_trailing_semi


def quote_safe_identifier(identifier: str) -> str:
    """Validate and sanitize a SQL table/view/schema identifier to prevent SQL injection."""
    clean = identifier.strip()
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_\.\[\]\"`]*", clean):
        raise ReadOnlySQLViolation(f"Invalid SQL identifier: '{identifier}'")
    return clean
