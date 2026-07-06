from pathlib import Path
from typing import Any

import pandas as pd

ALLOWED_EXTENSIONS = {".xlsx", ".xls", ".csv"}


class FileParserError(ValueError):
    def __init__(self, error_code: str, message: str):
        super().__init__(message)
        self.error_code = error_code


def validate_extension(filename: str) -> None:
    suffix = Path(filename).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise FileParserError(
            "INVALID_FILE",
            "지원하지 않는 파일 형식입니다. Excel 또는 CSV 파일을 사용해주세요.",
        )


def get_sheet_names(path: Path) -> list[str]:
    file_type = detect_file_type(path)
    if file_type == "csv":
        return []
    xls = pd.ExcelFile(path)
    return xls.sheet_names


def detect_file_type(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in {".xlsx", ".xls"}:
        return "xlsx" if suffix == ".xlsx" else "xls"
    if suffix == ".csv":
        return "csv"
    raise FileParserError("INVALID_FILE", "지원하지 않는 파일 형식입니다.")


def _read_csv(path: Path, **kwargs: Any) -> pd.DataFrame:
    try:
        return pd.read_csv(path, encoding="utf-8-sig", **kwargs)
    except UnicodeDecodeError:
        return pd.read_csv(path, encoding="cp949", **kwargs)


def load_dataframe(path: Path, header_row: int = 1, sheet_name: str | int = 0) -> pd.DataFrame:
    if header_row < 1:
        raise FileParserError("INVALID_HEADER_ROW", "헤더 행은 1 이상이어야 합니다.")
    validate_header_row(path, header_row=header_row, sheet_name=sheet_name)
    header_idx = header_row - 1
    file_type = detect_file_type(path)
    if file_type == "csv":
        return _read_csv(path, header=header_idx)
    return pd.read_excel(path, header=header_idx, sheet_name=sheet_name)


def validate_header_row(path: Path, header_row: int, sheet_name: str | int = 0) -> None:
    if header_row < 1:
        raise FileParserError("INVALID_HEADER_ROW", "헤더 행은 1 이상이어야 합니다.")
    file_type = detect_file_type(path)
    sheet = 0 if sheet_name == "0" else sheet_name
    try:
        if file_type == "csv":
            raw = _read_csv(path, header=None, nrows=header_row)
        else:
            raw = pd.read_excel(path, header=None, nrows=header_row, sheet_name=sheet)
    except Exception as exc:  # noqa: BLE001
        raise FileParserError("INVALID_FILE", f"파일을 읽을 수 없습니다: {exc}") from exc
    if raw.empty or len(raw) < header_row:
        raise FileParserError("INVALID_HEADER_ROW", "헤더 행은 파일의 데이터 행 범위 안에서 지정해야 합니다.")


def list_columns_and_count(path: Path, header_row: int = 1, sheet_name: str | int = 0) -> tuple[list[str], int]:
    df = load_dataframe(path, header_row=header_row, sheet_name=sheet_name)
    columns = [str(c) for c in df.columns.tolist()]
    return columns, int(len(df))


def preview_rows(
    path: Path,
    rows: int = 5,
    sheet_name: str | int | None = None,
    header_row: int = 1,
) -> dict[str, Any]:
    sheet_param = 0 if sheet_name is None else sheet_name
    parsed_df = load_dataframe(path, header_row=header_row, sheet_name=sheet_param).head(max(1, rows))
    data = parsed_df.fillna("").to_dict(orient="records")
    columns = [str(c) for c in parsed_df.columns.tolist()]

    try:
        file_type = detect_file_type(path)
        if file_type == "csv":
            raw_df = _read_csv(path, header=None, nrows=max(1, rows))
        else:
            raw_df = pd.read_excel(path, header=None, nrows=max(1, rows), sheet_name=sheet_param)
        raw_rows = raw_df.fillna("").values.tolist()
    except Exception as exc:  # noqa: BLE001
        raise FileParserError("INVALID_FILE", f"미리보기를 읽을 수 없습니다: {exc}") from exc

    return {"columns": columns, "rows": data, "raw_rows": raw_rows}


def parse_file_metadata(path: Path) -> dict[str, Any]:
    try:
        file_type = detect_file_type(path)
        sheet_names = get_sheet_names(path)
        active_sheet = sheet_names[0] if sheet_names else 0
        columns, row_count = list_columns_and_count(path, header_row=1, sheet_name=active_sheet)
        preview = preview_rows(path, rows=15, sheet_name=active_sheet, header_row=1)["raw_rows"]
        return {
            "file_type": file_type,
            "columns": columns,
            "row_count": row_count,
            "sheet_names": sheet_names,
            "active_sheet": str(active_sheet) if sheet_names else "",
            "raw_preview": preview,
        }
    except FileParserError:
        raise
    except Exception as exc:
        raise FileParserError("INVALID_FILE", f"파일을 읽지 못했습니다: {exc}") from exc
