from pydantic import BaseModel


class ImportRowResult(BaseModel):
    row: int  # spreadsheet row number, as Excel shows it
    member_no: str | None
    name: str | None
    errors: list[str]


class ImportResult(BaseModel):
    dry_run: bool
    samity_id: int
    total_rows: int
    valid_rows: int
    created: int
    rows: list[ImportRowResult]
