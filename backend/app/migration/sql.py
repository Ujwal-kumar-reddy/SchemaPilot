"""Closed PostgreSQL DDL grammar. Untrusted statement text is never executed."""
from dataclasses import dataclass
import re

MAX_BYTES = 64 * 1024
MAX_STATEMENTS = 80
IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_$]{0,62}\Z")
NUMBER = re.compile(r"-?\d{1,20}(?:\.\d{1,12})?\Z")
LEX = re.compile(
    r"\s+|--[^\r\n]*|/\*(?:[^*]|\*(?!/))*\*/|"
    r"""(?:"(?:[^"]|"")*"|'(?:[^']|'')*')|"""
    r"[A-Za-z_][A-Za-z0-9_$]*|-?\d+(?:\.\d+)?|::|>=|<=|<>|!=|[;().,=<>]"
)
TYPES = {
    "INT": "integer", "INTEGER": "integer", "INT4": "integer", "SMALLINT": "smallint", "INT2": "smallint",
    "BIGINT": "bigint", "INT8": "bigint", "TEXT": "text", "VARCHAR": "character varying", "CHARACTER": "character",
    "CHAR": "character", "BOOL": "boolean", "BOOLEAN": "boolean", "NUMERIC": "numeric", "DECIMAL": "numeric",
    "REAL": "real", "DOUBLE": "double precision", "FLOAT8": "double precision", "FLOAT4": "real",
    "UUID": "uuid", "DATE": "date", "JSON": "json", "JSONB": "jsonb", "BYTEA": "bytea",
    "TIMESTAMP": "timestamp without time zone", "TIMESTAMPTZ": "timestamp with time zone",
    "TIME": "time without time zone", "TIMETZ": "time with time zone",
}
ACTIONS = ("NO ACTION", "RESTRICT", "CASCADE", "SET NULL", "SET DEFAULT")


class Unsupported(ValueError):
    def __init__(self, message, statement=None):
        self.statement = statement
        super().__init__(message)


@dataclass(frozen=True)
class Operation:
    sql: str
    kind: str
    object_name: str


def quote(value):
    if not IDENT.fullmatch(value):
        raise Unsupported("Use PostgreSQL identifiers of at most 63 ASCII letters, digits, underscores or dollar signs.")
    return '"' + value + '"'


def qualified(table):
    return '"public".' + quote(table)


def lex(source):
    if len(source.encode()) > MAX_BYTES or "\0" in source:
        raise Unsupported("The SQL exceeds the byte budget or contains a NUL character.")
    output = []
    end = 0
    for match in LEX.finditer(source):
        if match.start() != end:
            raise Unsupported("The SQL contains tokens outside the supported DDL subset.")
        end = match.end()
        token = match[0]
        if token.startswith("/*") and "/*" in token[2:]:
            raise Unsupported("Nested comments are outside the supported SQL subset.")
        if not token.isspace() and not token.startswith(("--", "/*")):
            output.append(token)
    if end != len(source) or len(output) > 12_000:
        raise Unsupported("The SQL contains unsupported tokens or exceeds the token budget.")
    return output


class Parser:
    def __init__(self, tokens):
        self.tokens, self.pos = tokens, 0

    def peek(self):
        return self.tokens[self.pos] if self.pos < len(self.tokens) else ""

    def accept(self, token):
        if self.peek().upper() == token:
            self.pos += 1
            return True
        return False

    def take(self):
        value = self.peek()
        if not value:
            raise Unsupported("A statement ended before its definition was complete.")
        self.pos += 1
        return value

    def expect(self, token):
        if not self.accept(token):
            raise Unsupported(f"Expected {token} in the supported PostgreSQL subset.")

    def identifier(self):
        token = self.take()
        value = token[1:-1] if token.startswith('"') else token.lower()
        quote(value)
        if token.startswith("'"):
            raise Unsupported("Use an identifier in object and column positions.")
        return value

    def relation(self):
        first = self.identifier()
        if self.accept("."):
            if first != "public":
                raise Unsupported("Only the public application schema is supported.")
            return self.identifier()
        return first

    def literal(self):
        token = self.take()
        if token.upper() in {"TRUE", "FALSE", "NULL"}:
            return token.upper()
        if NUMBER.fullmatch(token):
            return token
        if token.startswith("'") and len(token) <= 1026 and not any(ord(c) < 32 or c == "\\" for c in token):
            return token
        raise Unsupported("Only bounded string, numeric, boolean and NULL literals are supported.")

    def dtype(self):
        head = self.take().upper()
        value = TYPES.get(head)
        if value is None:
            raise Unsupported("Use a supported built-in PostgreSQL type.")
        if head == "CHARACTER" and self.accept("VARYING"):
            value = "character varying"
        if head == "DOUBLE":
            self.expect("PRECISION")
        width = ""
        if self.accept("("):
            n = self.take()
            if not re.fullmatch(r"\d{1,5}", n) or int(n) > 10_000:
                raise Unsupported("A supported type modifier must be within bounds.")
            width = f"({int(n)})"
            if value == "numeric" and self.accept(","):
                scale = self.take()
                if not re.fullmatch(r"\d{1,4}", scale):
                    raise Unsupported("Numeric scale must be a bounded nonnegative integer.")
                width = f"({int(n)},{int(scale)})"
            if value not in {"numeric", "character", "character varying"} and head not in {"TIMESTAMP", "TIMESTAMPTZ", "TIME", "TIMETZ"}:
                raise Unsupported("This type does not support a modifier in the sandbox subset.")
            self.expect(")")
        if head in {"TIMESTAMP", "TIME"}:
            if self.accept("WITH"):
                self.expect("TIME")
                self.expect("ZONE")
                value = head.lower() + " with time zone"
            elif self.accept("WITHOUT"):
                self.expect("TIME")
                self.expect("ZONE")
        base, space, zone = value.partition(" ")
        if head in {"TIMESTAMP", "TIMESTAMPTZ", "TIME", "TIMETZ"}:
            return base + width + space + zone
        return value + width

    def columns(self):
        self.expect("(")
        fields = [quote(self.identifier())]
        while self.accept(","):
            fields.append(quote(self.identifier()))
        self.expect(")")
        return "(" + ", ".join(fields) + ")"

    def check(self, depth=0):
        if depth > 6:
            raise Unsupported("A CHECK expression exceeds the supported nesting limit.")
        parts = [self.check_term(depth)]
        while self.peek().upper() in {"AND", "OR"}:
            parts.extend((self.take().upper(), self.check_term(depth)))
        return " ".join(parts)

    def check_term(self, depth):
        if self.accept("("):
            value = self.check(depth + 1)
            self.expect(")")
            return f"({value})"
        negated = self.accept("NOT")
        field = quote(self.identifier())
        if self.accept("IS"):
            not_null = self.accept("NOT")
            self.expect("NULL")
            return f"{field} IS {'NOT ' if not_null != negated else ''}NULL"
        operator = self.take()
        if negated or operator not in {"=", "<>", "!=", "<", ">", "<=", ">="}:
            raise Unsupported("CHECK permits column-to-literal comparisons and IS NULL predicates only.")
        return f"{field} {'<>' if operator == '!=' else operator} {self.literal()}"

    def constraint(self):
        prefix = "CONSTRAINT " + quote(self.identifier()) + " " if self.accept("CONSTRAINT") else ""
        if self.accept("PRIMARY"):
            self.expect("KEY")
            return prefix + "PRIMARY KEY " + self.columns()
        if self.accept("UNIQUE"):
            return prefix + "UNIQUE " + self.columns()
        if self.accept("CHECK"):
            self.expect("(")
            condition = self.check()
            self.expect(")")
            return prefix + f"CHECK ({condition})"
        self.expect("FOREIGN")
        self.expect("KEY")
        fields = self.columns()
        self.expect("REFERENCES")
        target = qualified(self.relation())
        remote = self.columns() if self.peek() == "(" else ""
        options = {}
        while self.accept("ON"):
            event = self.take().upper()
            first = self.take().upper()
            action = first + (" " + self.take().upper() if first in {"SET", "NO"} else "")
            if event not in {"DELETE", "UPDATE"} or event in options or action not in ACTIONS:
                raise Unsupported("Use standard foreign key DELETE or UPDATE actions.")
            options[event] = action
        return prefix + f"FOREIGN KEY {fields} REFERENCES {target}{remote}" + "".join(
            f" ON {event} {action}" for event, action in sorted(options.items())
        )

    def column_definition(self, field):
        dtype = self.dtype()
        default, nullable = "", ""
        while self.peek().upper() in {"DEFAULT", "NOT", "NULL"}:
            if not default and self.accept("DEFAULT"):
                default = " DEFAULT " + self.literal()
            elif not nullable and self.accept("NOT"):
                self.expect("NULL")
                nullable = " NOT NULL"
            elif not nullable and self.accept("NULL"):
                nullable = " NULL"
            else:
                raise Unsupported("Repeated column modifiers are outside the supported subset.")
        return f"{quote(field)} {dtype}{default}{nullable}"

    def create(self):
        if self.accept("TABLE"):
            table = self.relation()
            self.expect("(")
            members = []
            while True:
                if self.peek().upper() in {"CONSTRAINT", "CHECK", "FOREIGN", "PRIMARY", "UNIQUE"}:
                    members.append(self.constraint())
                else:
                    members.append(self.column_definition(self.identifier()))
                if not self.accept(","):
                    break
            self.expect(")")
            return Operation(f"CREATE TABLE {qualified(table)} ({', '.join(members)})", "create_table", table)
        unique = self.accept("UNIQUE")
        self.expect("INDEX")
        index = self.identifier()
        self.expect("ON")
        table = self.relation()
        if self.accept("USING"):
            self.expect("BTREE")
        fields = self.columns()
        return Operation(f"CREATE {'UNIQUE ' if unique else ''}INDEX {quote(index)} ON {qualified(table)} {fields}",
                         "create_index", index)

    def alter(self):
        self.expect("TABLE")
        table = self.relation()
        prefix = f"ALTER TABLE {qualified(table)}"
        if self.accept("ADD"):
            if self.accept("COLUMN"):
                field = self.identifier()
                return Operation(f"{prefix} ADD COLUMN {self.column_definition(field)}", "add_column", f"{table}.{field}")
            return Operation(f"{prefix} ADD {self.constraint()}", "add_constraint", table)
        if self.accept("DROP"):
            kind = self.take().upper()
            if kind not in {"COLUMN", "CONSTRAINT"}:
                raise Unsupported("ALTER TABLE DROP supports COLUMN and CONSTRAINT only.")
            field = self.identifier()
            self.accept("RESTRICT")
            return Operation(f"{prefix} DROP {kind} {quote(field)} RESTRICT", f"drop_{kind.lower()}", f"{table}.{field}")
        self.expect("ALTER")
        self.expect("COLUMN")
        field = self.identifier()
        prefix += f" ALTER COLUMN {quote(field)}"
        if self.accept("TYPE"):
            dtype = self.dtype()
            suffix = ""
            if self.accept("USING"):
                if self.identifier() != field:
                    raise Unsupported("A USING cast may only reference the column being altered.")
                self.expect("::")
                if self.dtype() != dtype:
                    raise Unsupported("The USING cast must match the requested target type.")
                suffix = f" USING {quote(field)}::{dtype}"
            return Operation(f"{prefix} TYPE {dtype}{suffix}", "alter_type", f"{table}.{field}")
        action = self.take().upper()
        if action not in {"SET", "DROP"}:
            raise Unsupported("Use TYPE, SET or DROP for ALTER COLUMN.")
        if self.accept("DEFAULT"):
            suffix = "DEFAULT" + (" " + self.literal() if action == "SET" else "")
        else:
            self.expect("NOT")
            self.expect("NULL")
            suffix = "NOT NULL"
        return Operation(f"{prefix} {action} {suffix}", "alter_column", f"{table}.{field}")

    def statement(self):
        if self.accept("CREATE"):
            return self.create()
        if self.accept("ALTER"):
            return self.alter()
        if self.accept("DROP"):
            kind = self.take().upper()
            if kind not in {"TABLE", "INDEX"}:
                raise Unsupported("Only DROP TABLE or DROP INDEX is supported.")
            relation = self.relation()
            self.accept("RESTRICT")
            return Operation(f"DROP {kind} {qualified(relation)} RESTRICT", f"drop_{kind.lower()}", relation)
        raise Unsupported("Only allowlisted PostgreSQL table, column, constraint and index DDL is accepted.")


def compile_sql(source):
    parser = Parser(lex(source))
    result = []
    while parser.peek():
        if len(result) >= MAX_STATEMENTS:
            raise Unsupported("The script exceeds the 80-statement limit.")
        begin = parser.pos
        try:
            result.append(parser.statement())
            if parser.peek():
                parser.expect(";")
        except Unsupported as error:
            tail = parser.tokens[begin:]
            if ";" in tail:
                tail = tail[:tail.index(";")]
            raise Unsupported(str(error), " ".join(tail)[:500]) from None
    return result


def canonical_fragment(text, method):
    parser = Parser(lex(text))
    result = getattr(parser, method)()
    if parser.peek():
        raise Unsupported("The definition contains unsupported modifiers or trailing tokens.")
    return result
