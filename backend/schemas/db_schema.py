from pydantic import BaseModel, Field
from typing import List, Optional

class ColumnSchema(BaseModel):
    name: str = Field(..., description="Column name (snake_case).")
    type: str = Field(..., description="Database type (e.g., INTEGER, VARCHAR, TEXT, BOOLEAN, FLOAT, DATETIME).")
    primary_key: bool = Field(default=False, description="Is this the primary key?")
    nullable: bool = Field(default=True, description="Can this field be NULL?")
    default: Optional[str] = Field(None, description="Default value as string (e.g., '1', 'CURRENT_TIMESTAMP', 'NULL').")
    foreign_key: Optional[str] = Field(None, description="Linked table column (e.g., 'users.id').")

class IndexSchema(BaseModel):
    name: str = Field(..., description="Index name.")
    columns: List[str] = Field(..., description="List of columns included in the index.")
    unique: bool = Field(default=False, description="Is this index unique?")

class TableSchema(BaseModel):
    name: str = Field(..., description="Table name in database (plural snake_case, e.g., 'contacts').")
    columns: List[ColumnSchema] = Field(..., description="Columns list.")
    indexes: List[IndexSchema] = Field(default_factory=list, description="Table database indexes.")

class DBSchema(BaseModel):
    tables: List[TableSchema] = Field(..., description="Tables defined in the database schema.")
