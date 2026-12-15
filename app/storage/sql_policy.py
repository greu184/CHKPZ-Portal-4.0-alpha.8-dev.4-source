"""Small strict AST subset. No raw SQL is ever passed through to the server.

Only SELECT explicit columns FROM a single registered table [LIMIT integer].
Unknown functions, nested queries, aliases, expressions, comments and statements deny.
"""
import re
from dataclasses import dataclass

IDENT=r"[A-Za-z_][A-Za-z0-9_]{0,63}"
PATTERN=re.compile(rf"SELECT\s+(?P<cols>{IDENT}(?:\s*,\s*{IDENT})*)\s+FROM\s+(?P<table>{IDENT})(?:\s+LIMIT\s+(?P<limit>[0-9]{{1,4}}))?\s*;?\s*",re.I)

@dataclass(frozen=True)
class Select:
    columns:tuple[str,...]
    table:str
    limit:int
    def render(self,schema):
        if not re.fullmatch(IDENT,schema):
            raise ValueError("invalid scope")
        return "SELECT "+",".join("`"+c+"`" for c in self.columns)+" FROM `"+schema+"`.`"+self.table+"` LIMIT "+str(self.limit)


def parse(query):
    if len(query)>4096:
        raise ValueError("query too long")
    m=PATTERN.fullmatch(query.strip())
    if not m:
        raise ValueError("unsupported SQL")
    columns=tuple(c.strip() for c in m["cols"].split(","))
    if len(columns)>32:
        raise ValueError("too many columns")
    n=int(m["limit"] or "100")
    if not 1<=n<=200:
        raise ValueError("invalid row bound")
    return Select(columns,m["table"],n)
