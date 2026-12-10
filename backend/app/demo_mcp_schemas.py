"""Locally owned demo protocol contracts; remote schemas never grant authority."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.code_search import SearchRequest


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class VersionRequest(Strict):
    version: Literal["v1", "v2"]


class FileRequest(Strict):
    repository: Literal["consumer"]
    path: str = Field(min_length=1, max_length=500)
    start_line: int = Field(default=1, ge=1)
    end_line: int = Field(default=200, ge=1)

    @field_validator("path")
    @classmethod
    def safe_path(cls, value):
        return relative(value)


class DependenciesRequest(Strict):
    repository: Literal["consumer"]
    group: Literal["runtime", "dev"] = "runtime"


def relative(value: str) -> str:
    if (
        not value
        or "\\" in value
        or ":" in value
        or any(p in {"", ".", ".."} or p.endswith((".", " ")) for p in value.split("/"))
        or any(ord(c) < 32 or ord(c) == 127 or 0xD800 <= ord(c) <= 0xDFFF for c in value)
    ):
        raise ValueError("Invalid relative path")
    return value


class VersionData(Strict):
    version: Literal["v1", "v2"]
    api_version: Literal["1.0.0", "2.0.0"]
    source_ref: str
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class SpecificationData(VersionData):
    specification: dict[str, Any]


class ChangelogData(VersionData):
    heading: str
    content: str


class Hit(Strict):
    id: str = Field(pattern=r"^[0-9a-f]{64}$")
    repository: Literal["consumer"]
    path: str
    line: int = Field(ge=1)
    snippet: str = Field(max_length=1000)
    snippet_start_column: int = Field(ge=1)
    snippet_truncated: bool
    file_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class SearchData(Strict):
    repository: Literal["consumer"]
    query: str
    scope: str
    hits: list[Hit] = Field(max_length=100)
    truncated: bool
    searched_files: int = Field(ge=0, le=1000)
    skipped_entries: int = Field(ge=0, le=5000)


class FileLine(Strict):
    line: int = Field(ge=1)
    text: str


class FileData(Strict):
    repository: Literal["consumer"]
    path: str
    file_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    total_lines: int = Field(ge=0, le=262144)
    lines: list[FileLine] = Field(max_length=200)
    truncated: bool


class LockedDependency(Strict):
    name: str = Field(pattern=r"^[a-z0-9][a-z0-9.-]*$", max_length=200)
    version: str = Field(min_length=1, max_length=100)
    marker: str | None = Field(max_length=500)


class MetadataSource(Strict):
    path: str
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class DependenciesData(Strict):
    repository: Literal["consumer"]
    group: Literal["runtime", "dev"]
    declared: list[str] = Field(max_length=200)
    locked: list[LockedDependency] = Field(min_length=1, max_length=500)
    sources: list[MetadataSource] = Field(min_length=2, max_length=2)


OPERATIONS = {
    "provider": {
        "get_openapi_spec": (VersionRequest, SpecificationData),
        "get_api_version": (VersionRequest, VersionData),
        "get_changelog": (VersionRequest, ChangelogData),
    },
    "consumer": {
        "search_code": (SearchRequest, SearchData),
        "get_file": (FileRequest, FileData),
        "list_dependencies": (DependenciesRequest, DependenciesData),
    },
}
