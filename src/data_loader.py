import csv
import io
import zipfile

import pandas as pd
from pandas.errors import EmptyDataError, ParserError


CSV_ENCODINGS = [
    "utf-8",
    "utf-8-sig",
    "cp1252",
    "latin-1"
]

CSV_DELIMITERS = [
    None,
    ";",
    ",",
    "\t",
    "|"
]


class DataLoadingError(Exception):
    pass


def validate_csv_header(uploaded_file, encoding, delimiter):
    uploaded_file.seek(0)
    raw = uploaded_file.read(65536)
    uploaded_file.seek(0)
    if isinstance(raw, bytes):
        text = raw.decode(encoding)
    else:
        text = str(raw)
    if not text.strip():
        return
    if delimiter is None:
        try:
            delimiter = csv.Sniffer().sniff(text[:8192], delimiters=";,\t|").delimiter
        except csv.Error:
            return
    header = next(csv.reader(io.StringIO(text), delimiter=delimiter), [])
    normalized = [value.strip().casefold() for value in header if value.strip()]
    if len(normalized) != len(set(normalized)):
        raise DataLoadingError(
            "This CSV has duplicate column names. Rename the repeated headers and upload the file again."
        )


def validate_excel_header(uploaded_file):
    from openpyxl import load_workbook

    uploaded_file.seek(0)
    workbook = load_workbook(uploaded_file, read_only=True, data_only=True)
    try:
        worksheet = workbook.active
        header = next(worksheet.iter_rows(values_only=True), ())
        normalized = [
            str(value).strip().casefold()
            for value in header
            if value is not None and str(value).strip()
        ]
        if len(normalized) != len(set(normalized)):
            raise DataLoadingError(
                "This Excel sheet has duplicate column names. Rename the repeated headers and upload the file again."
            )
    finally:
        workbook.close()
        uploaded_file.seek(0)


def read_csv_with_options(uploaded_file, encoding, delimiter):
    uploaded_file.seek(0)
    validate_csv_header(uploaded_file, encoding, delimiter)

    if delimiter is None:
        return pd.read_csv(
            uploaded_file,
            encoding=encoding,
            sep=None,
            engine="python"
        )

    return pd.read_csv(
        uploaded_file,
        encoding=encoding,
        sep=delimiter
    )


def load_csv_with_fallback(uploaded_file):
    last_error = None

    for encoding in CSV_ENCODINGS:
        for delimiter in CSV_DELIMITERS:

            try:
                return read_csv_with_options(
                    uploaded_file,
                    encoding,
                    delimiter
                )

            except (
                UnicodeDecodeError,
                EmptyDataError,
                ParserError,
                csv.Error,
                ValueError
            ) as error:
                last_error = error

    raise DataLoadingError(
        "Could not load this CSV file. Please check the file encoding, delimiter, or format."
    ) from last_error


def load_data(uploaded_file):
    uploaded_file.seek(0)
    filename = str(getattr(uploaded_file, "name", "")).lower()

    if filename.endswith(".csv"):
        df = load_csv_with_fallback(uploaded_file)
    elif filename.endswith(".xlsx"):
        try:
            validate_excel_header(uploaded_file)
            df = pd.read_excel(uploaded_file)
        except (
            ImportError,
            OSError,
            ValueError,
            zipfile.BadZipFile
        ) as error:
            raise DataLoadingError(
                "Could not load this Excel file. Please check that it is a valid "
                "workbook and is not corrupted."
            ) from error
    else:
        raise DataLoadingError(
            "Unsupported file type. Upload a CSV or Excel (.xlsx) file."
        )

    if df.empty or len(df.columns) == 0:
        raise DataLoadingError(
            "The file contains no data rows. Add a header and at least one data row, then upload it again."
        )
    if df.columns.duplicated().any():
        raise DataLoadingError(
            "This file has duplicate column names. Rename the repeated headers and upload it again."
        )
    return df
