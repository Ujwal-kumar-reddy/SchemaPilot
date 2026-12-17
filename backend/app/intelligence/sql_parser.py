from dataclasses import dataclass
import logging

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError, TokenError
from sqlglot.tokens import TokenType

from .schema import SchemaDocument, Source, note

# SQLGlot's fallback warning contains raw input. Each fallback is reported
# to the snapshot owner with a source reference by the extraction layer.
logging.getLogger("sqlglot").setLevel(logging.ERROR)
MAX_STATEMENTS = 1000


@dataclass(frozen=True, slots=True)
class ParsedStatement:
    tree: exp.Expr
    source: Source


def parse_sql(text: str, origin: Source, document: SchemaDocument, budget: list[int]):
    try:
        tokens = sqlglot.tokenize(text, read="postgres")
    except (TokenError, RecursionError):
        note(document, origin, "tokenize_error", "The SQL file could not be tokenized. Check for an unterminated value or comment.", "error")
        return

    first = None
    previous_type = None
    bad_separator = None
    number = 0
    last_start, last_line = 0, 1
    for token in [*tokens, None]:
        if token is not None and token.token_type != TokenType.SEMICOLON:
            if first is None:
                first = token
            if (
                previous_type == TokenType.COMMA and token.token_type in {TokenType.COMMA, TokenType.R_PAREN, TokenType.R_BRACKET}
                or token.token_type == TokenType.COMMA and previous_type in {TokenType.L_PAREN, TokenType.L_BRACKET}
            ):
                bad_separator = bad_separator or token
            previous_type = token.token_type
            continue
        if first is None:
            continue
        number += 1
        last_line += text.count("\n", last_start, first.start)
        last_start = first.start
        source = origin.model_copy(update={"statement": number, "line": last_line})
        if budget[0] == MAX_STATEMENTS:
            raise StatementLimit
        budget[0] += 1
        statement = text[first.start:token.start if token is not None else len(text)]
        first = None
        previous_type = None
        if bad_separator is not None:
            note(document, source, "parse_error", f"Unexpected separator on file line {bad_separator.line}, column {bad_separator.col}.", "error")
            bad_separator = None
            continue
        try:
            tree = sqlglot.parse_one(statement, read="postgres")
        except ParseError as exc:
            error = exc.errors[0] if exc.errors else {}
            line = error.get("line", 1)
            column = error.get("col")
            position = f" near file line {source.line + line - 1}" + (f", column {column}" if column else "")
            description = str(error.get("description", "Invalid PostgreSQL statement"))[:160]
            note(document, source, "parse_error", f"{description} ({position.strip()}).", "error")
        except (TokenError, RecursionError, ValueError):
            note(document, source, "parse_error", "This PostgreSQL statement could not be parsed.", "error")
        else:
            yield ParsedStatement(tree, source)


class StatementLimit(Exception):
    pass
