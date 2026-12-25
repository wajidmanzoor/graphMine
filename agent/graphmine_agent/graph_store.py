from __future__ import annotations

import hashlib
import io
import json
import math
import re
import shutil
from pathlib import Path
from typing import Any, BinaryIO

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

from .config import Settings
from .calculation_limits import minimum_limit
from .csv_ingestion import read_graph as read_csv_graph
from .database import Database
from .graph_context import semantic_context
from .identity import AccountError, current_principal
from .models import FileRole, GraphMetadata, StoredFile, new_id
from .native_ingestion import IngestionError


class UploadError(ValueError):
    pass


def _safe_name(name: str) -> str:
    base = Path(name).name
    safe = re.sub(r"[^A-Za-z0-9._-]+", "-", base).strip(".-")
    return safe[:180] or "upload"


class GraphStore:
    def __init__(self, settings: Settings, database: Database):
        self.settings = settings
        self.database = database
        schema = json.loads(settings.graph_schema_path.read_text(encoding="utf-8"))
        self.validator = Draft202012Validator(schema, format_checker=FormatChecker())

    def ingest(
        self,
        *,
        session_id: str,
        role: FileRole,
        filename: str,
        content: bytes,
        media_type: str | None = None,
        directed: bool = False,
        source_column: str | None = None,
        target_column: str | None = None,
        timestamp_unit: str | None = None,
        provenance: dict[str, Any] | None = None,
        unlimited: bool = False,
        input_kind: str | None = None,
    ) -> StoredFile:
        return self.ingest_stream(
            session_id=session_id,
            role=role,
            filename=filename,
            stream=io.BytesIO(content),
            media_type=media_type,
            directed=directed,
            source_column=source_column,
            target_column=target_column,
            timestamp_unit=timestamp_unit,
            provenance=provenance,
            unlimited=unlimited,
            input_kind=input_kind,
        )

    def ingest_stream(
        self,
        *,
        session_id: str,
        role: FileRole,
        filename: str,
        stream: BinaryIO,
        media_type: str | None = None,
        directed: bool = False,
        source_column: str | None = None,
        target_column: str | None = None,
        timestamp_unit: str | None = None,
        provenance: dict[str, Any] | None = None,
        unlimited: bool = False,
        input_kind: str | None = None,
    ) -> StoredFile:
        """Consume a caller-owned stream in bounded chunks; graphs remain in memory.

        Original bytes are copied and hashed before parsing. Rejected inputs
        leave no file record or staged source directory behind.
        """
        self.database.get_session(session_id)
        if input_kind is not None:
            if input_kind not in {"graph", "graph_collection", "hypergraph", "feature_vectors"}:
                raise UploadError("Unknown analytics input kind")
            if (input_kind == "graph" and role not in {FileRole.graph, FileRole.query_graph, FileRole.motif}
                    or input_kind != "graph" and role != FileRole.attachment):
                raise UploadError("The upload role does not match its input kind")
            provenance = {**(provenance or {}), "kind": input_kind}
        principal = current_principal.get()
        # Server-side graph query imports bypass per-file size caps. Account
        # storage allowances still apply; HTTP uploads cannot set this option.
        upload_limit = None if unlimited else self.settings.max_upload_bytes
        if principal:
            upload_limit = principal.accounts.upload_remaining(principal.user_id) if unlimited else minimum_limit(
                upload_limit,
                self.settings.account_upload_bytes,
                principal.accounts.upload_remaining(principal.user_id),
            )
            if upload_limit <= 0:
                raise AccountError(
                    "Your storage allowance is full. Delete conversations or files you no longer need, or contact the administrator.",
                    "storage_limit",
                )
        file_id = new_id("file")
        safe_name = _safe_name(filename)
        digest = hashlib.sha256()
        size = 0
        directory = (
            self.settings.data_root / "sessions" / session_id / "files" / file_id
        )
        canonical_path: Path | None = None
        try:
            directory.mkdir(parents=True, exist_ok=False)
            # A canonical upload named graph.json must not overwrite its original bytes.
            source_directory = directory / "source"
            source_directory.mkdir()
            source_path = source_directory / safe_name
            with source_path.open("xb") as destination:
                while chunk := stream.read(1024 * 1024 if upload_limit is None else min(1024 * 1024, upload_limit - size + 1)):
                    size += len(chunk)
                    if upload_limit is not None and size > upload_limit:
                        raise UploadError(
                            f"upload exceeds {upload_limit} byte file/storage allowance"
                        )
                    destination.write(chunk)
                    digest.update(chunk)
            if not size:
                raise UploadError("uploaded file is empty")
            canonical_graph: dict[str, Any] | None = None
            metadata: GraphMetadata | dict[str, Any] | None = None
            if role in {FileRole.graph, FileRole.query_graph, FileRole.motif}:
                canonical_graph = self._read_graph_path(
                    source_path,
                    directed=directed,
                    source_column=source_column,
                    target_column=target_column,
                )
                if timestamp_unit:
                    if timestamp_unit not in {"seconds", "milliseconds"}:
                        raise UploadError(
                            "Timestamp units must be seconds or milliseconds."
                        )
                    canonical_graph["graph"].setdefault("attributes", {})[
                        "timestamp_unit"
                    ] = timestamp_unit
                self._validate_graph(canonical_graph)
                metadata = self._metadata(file_id, canonical_graph)
            elif input_kind in {"graph_collection", "hypergraph", "feature_vectors"}:
                value = self._read_json_path(source_path)
                schema = json.loads((self.settings.repository_root / "problems" / f"{input_kind}_input.schema.json").read_text())
                registry = Registry().with_resource("graph_input.schema.json", Resource.from_contents(self.validator.schema))
                error = next(Draft202012Validator(schema, registry=registry).iter_errors(value), None)
                if error:
                    raise UploadError(f"Invalid {input_kind.replace('_', ' ')} input: {error.message}")
                if input_kind == "graph_collection":
                    for graph in value["graphs"]:
                        self._validate_graph(graph)
            elif role == FileRole.left_partition:
                value = self._read_json_path(source_path)
                if not isinstance(value, dict) or not isinstance(
                    value.get("left_partition"), list
                ):
                    raise UploadError(
                        'left-partition input must be {"left_partition": [...]}'
                    )
                metadata = {"item_count": len(value["left_partition"])}
            elif role == FileRole.updates:
                value = self._read_json_path(source_path)
                if not isinstance(value, dict) or not isinstance(
                    value.get("updates"), list
                ):
                    raise UploadError('updates input must be {"updates": [...]}')
                metadata = {"update_count": len(value["updates"])}
            if canonical_graph is not None:
                canonical_path = directory / "graph.json"
                with canonical_path.open("w", encoding="utf-8") as destination:
                    json.dump(
                        canonical_graph, destination, ensure_ascii=False, indent=2
                    )
                    destination.write("\n")
            record = StoredFile(
                id=file_id,
                session_id=session_id,
                role=role,
                original_name=filename,
                media_type=media_type,
                source_path=str(source_path),
                canonical_path=str(canonical_path) if canonical_path else None,
                sha256=digest.hexdigest(),
                size_bytes=size,
                provenance=provenance or {},
                metadata=metadata,
            )
            return self.database.add_file(record)
        except Exception:
            if directory.is_dir():
                shutil.rmtree(directory)
            raise

    @staticmethod
    def _read_json(content: bytes) -> Any:
        try:
            return json.loads(content.decode("utf-8"))
        except UnicodeDecodeError as error:
            raise UploadError("JSON input must be UTF-8") from error
        except json.JSONDecodeError as error:
            raise UploadError(f"invalid JSON: {error}") from error

    @staticmethod
    def _read_json_path(path: Path) -> Any:
        try:
            with path.open("r", encoding="utf-8") as stream:
                return json.load(stream)
        except UnicodeDecodeError as error:
            raise UploadError("JSON input must be UTF-8") from error
        except json.JSONDecodeError as error:
            raise UploadError(f"invalid JSON: {error}") from error

    def _read_graph_path(
        self,
        path: Path,
        *,
        directed: bool,
        source_column: str | None = None,
        target_column: str | None = None,
    ) -> dict[str, Any]:
        filename = path.name
        if filename.lower().endswith(".json"):
            value = self._read_json_path(path)
            if not isinstance(value, dict):
                raise UploadError("canonical graph JSON must be an object")
            return value
        try:
            return read_csv_graph(
                path,
                directed=directed,
                source_column=source_column,
                target_column=target_column,
            )
        except IngestionError as error:
            raise UploadError(str(error)) from error

    @staticmethod
    def _has_parallel_edges(edges: list[dict[str, Any]], directed: bool) -> bool:
        seen: set[tuple[str, str]] = set()
        for edge in edges:
            source, target = repr(edge["source"]), repr(edge["target"])
            key = (source, target) if directed or source <= target else (target, source)
            if key in seen:
                return True
            seen.add(key)
        return False

    def _validate_graph(self, graph: dict[str, Any]) -> None:
        errors = sorted(
            self.validator.iter_errors(graph), key=lambda item: list(item.path)
        )
        if errors:
            details = []
            for error in errors[:20]:
                location = ".".join(str(item) for item in error.absolute_path) or "$"
                details.append(f"{location}: {error.message}")
            raise UploadError("graph schema validation failed: " + "; ".join(details))

        vertices = [item["id"] for item in graph["vertices"]]
        serialized = [json.dumps(item, sort_keys=True) for item in vertices]
        if len(serialized) != len(set(serialized)):
            raise UploadError("vertex IDs must be unique")
        vertex_set = set(serialized)
        edge_ids: set[str] = set()
        endpoint_pairs: set[tuple[str, str]] = set()
        descriptor = graph["graph"]
        timestamp_kinds: set[type[Any]] = set()
        for edge in graph["edges"]:
            edge_id = json.dumps(edge["id"], sort_keys=True)
            if edge_id in edge_ids:
                raise UploadError("edge IDs must be unique")
            edge_ids.add(edge_id)
            source = json.dumps(edge["source"], sort_keys=True)
            target = json.dumps(edge["target"], sort_keys=True)
            if source not in vertex_set or target not in vertex_set:
                raise UploadError("every edge endpoint must name a declared vertex")
            if source == target and not descriptor["allows_self_loops"]:
                raise UploadError("self-loop present while allows_self_loops is false")
            pair = (
                (source, target)
                if descriptor["directed"] or source <= target
                else (target, source)
            )
            if pair in endpoint_pairs and not descriptor["allows_parallel_edges"]:
                raise UploadError(
                    "parallel edge present while allows_parallel_edges is false"
                )
            endpoint_pairs.add(pair)
            if "weight" in edge and not math.isfinite(float(edge["weight"])):
                raise UploadError("edge weights must be finite")
            if "timestamp" in edge:
                timestamp_kinds.add(type(edge["timestamp"]))
        if len(timestamp_kinds) > 1:
            raise UploadError("all timestamps must use one representation")

    @staticmethod
    def _metadata(file_id: str, graph: dict[str, Any]) -> GraphMetadata:
        vertices = graph["vertices"]
        edges = graph["edges"]
        index = {
            json.dumps(vertex["id"], sort_keys=True): position
            for position, vertex in enumerate(vertices)
        }
        degrees = [0] * len(vertices)
        for edge in edges:
            source = index[json.dumps(edge["source"], sort_keys=True)]
            target = index[json.dumps(edge["target"], sort_keys=True)]
            degrees[source] += 1
            if source != target:
                degrees[target] += 1
        vertex_count = len(vertices)
        edge_count = len(edges)
        directed = graph["graph"]["directed"]
        possible = (
            vertex_count * (vertex_count - 1)
            if directed
            else vertex_count * (vertex_count - 1) / 2
        )
        return GraphMetadata(
            graph_id=file_id,
            name=graph["graph"]["id"],
            directed=directed,
            allows_self_loops=graph["graph"]["allows_self_loops"],
            allows_parallel_edges=graph["graph"]["allows_parallel_edges"],
            vertex_count=vertex_count,
            edge_count=edge_count,
            density=0.0 if possible == 0 else edge_count / possible,
            minimum_degree=min(degrees, default=0),
            maximum_degree=max(degrees, default=0),
            average_degree=0.0 if not degrees else sum(degrees) / len(degrees),
            isolated_vertex_count=sum(degree == 0 for degree in degrees),
            has_weights=any("weight" in edge for edge in edges),
            has_timestamps=any("timestamp" in edge for edge in edges),
            semantic_context=semantic_context(graph),
        )

    def read_graph(self, file_id: str, session_id: str) -> dict[str, Any]:
        """Read the complete canonical graph, never a truncated UI preview."""
        return self._read_json(self.execution_path(file_id, session_id).read_bytes())

    def execution_path(self, file_id: str, session_id: str) -> Path:
        record = self.database.get_file(file_id)
        if record.session_id != session_id:
            raise UploadError("file does not belong to this session")
        value = record.canonical_path or record.source_path
        path = Path(value).resolve()
        allowed_root = (self.settings.data_root / "sessions" / session_id).resolve()
        if path != allowed_root and allowed_root not in path.parents:
            raise UploadError("stored file escapes its session workspace")
        if not path.is_file():
            raise UploadError(f"stored file is missing: {file_id}")
        return path

    def graph_preview(
        self,
        file_id: str,
        *,
        vertex_limit: int = 500,
        edge_limit: int = 2_000,
    ) -> dict[str, Any]:
        if not 1 <= vertex_limit <= 2_000 or not 1 <= edge_limit <= 10_000:
            raise UploadError("graph preview limits are outside the allowed range")
        record = self.database.get_file(file_id)
        if record.role not in {FileRole.graph, FileRole.query_graph, FileRole.motif}:
            raise UploadError("this file role does not contain a graph")
        from .query_results import GRAPH_PREVIEW_NODES, graph_preview, skipped_graph_preview

        metadata = record.metadata.model_dump() if isinstance(record.metadata, GraphMetadata) else record.metadata or {}
        if metadata.get("vertex_count", 0) > GRAPH_PREVIEW_NODES:
            # The full input stays on disk; opening a conversation must not read
            # and parse a large graph just to decide against drawing it.
            return skipped_graph_preview(metadata["vertex_count"], metadata["edge_count"],
                                         graph={"directed": metadata.get("directed", False)})
        path = self.execution_path(file_id, record.session_id)
        graph = self._read_json(path.read_bytes())
        self._validate_graph(graph)
        return graph_preview(graph, vertex_limit=vertex_limit, edge_limit=edge_limit)
